"""Clinic-admin control-plane API for GFI Model Gateway policies and PHI-free usage."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.api.v1.deps import verify_active_clinic_admin
from app.core.database import get_db, set_postgres_tenant_context
from app.core.model_gateway.ledger import load_tenant_policy
from app.core.model_gateway.providers import validate_provider_base_url
from app.core.model_gateway.types import ProviderUnavailableError
from app.models.model_gateway import LLMUsageLedger, TenantModelPolicy
from app.models.models import User
from app.services.audit_log import record_audit_event

router = APIRouter(prefix="/api/v1/ai-gateway", tags=["AI Model Gateway"])
ProviderLiteral = Literal["gemini", "openai_compatible"]


class FallbackRouteSchema(BaseModel):
    provider: ProviderLiteral
    model: str = Field(min_length=1, max_length=120)
    base_url: str | None = Field(default=None, max_length=500)

    @field_validator("model")
    @classmethod
    def _strip_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("model must not be empty")
        return cleaned

    @field_validator("base_url")
    @classmethod
    def _validate_base_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        try:
            return validate_provider_base_url(value.strip())
        except ProviderUnavailableError as exc:
            raise ValueError(str(exc)) from exc


class TenantModelPolicyUpdate(BaseModel):
    primary_provider: ProviderLiteral = "gemini"
    primary_model: str = Field(default="gemini-2.5-flash", min_length=1, max_length=120)
    embedding_provider: ProviderLiteral = "gemini"
    embedding_model: str = Field(default="gemini-embedding-001", min_length=1, max_length=120)
    fallback_routes: list[FallbackRouteSchema] = Field(default_factory=list, max_length=5)
    allow_external_egress: bool = True
    zero_data_retention_required: bool = True
    timeout_seconds: int = Field(default=20, ge=1, le=120)
    max_retries: int = Field(default=1, ge=0, le=5)
    daily_budget_usd_micros: int = Field(default=25_000_000, ge=0, le=100_000_000_000)
    monthly_budget_usd_micros: int = Field(default=250_000_000, ge=0, le=1_000_000_000_000)
    daily_token_limit: int = Field(default=2_000_000, ge=0, le=1_000_000_000)

    @field_validator("primary_model", "embedding_model")
    @classmethod
    def _strip_models(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("model name must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _check_budget_consistency(self):
        if self.monthly_budget_usd_micros > 0 and self.daily_budget_usd_micros > self.monthly_budget_usd_micros:
            raise ValueError("daily_budget_usd_micros cannot exceed monthly_budget_usd_micros")
        return self


class TenantModelPolicyResponse(BaseModel):
    clinic_id: int
    is_custom: bool
    primary_provider: str
    primary_model: str
    embedding_provider: str
    embedding_model: str
    fallback_routes: list[FallbackRouteSchema]
    allow_external_egress: bool
    zero_data_retention_required: bool
    timeout_seconds: int
    max_retries: int
    daily_budget_usd_micros: int
    monthly_budget_usd_micros: int
    daily_token_limit: int


class UsageLedgerEntryResponse(BaseModel):
    id: int
    request_id: str
    feature_name: str
    operation_type: str
    provider: str
    model: str
    fallback_used: bool
    attempt_count: int
    status: str
    error_code: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd_micros: int
    latency_ms: int
    created_at: datetime


class UsageBucketResponse(BaseModel):
    key: str
    requests: int
    total_tokens: int
    cost_usd_micros: int


class GatewayUsageSummaryResponse(BaseModel):
    clinic_id: int
    window_days: int
    total_requests: int
    success_requests: int
    failed_requests: int
    blocked_requests: int
    fallback_requests: int
    total_tokens: int
    total_cost_usd_micros: int
    by_feature: list[UsageBucketResponse]
    by_provider: list[UsageBucketResponse]
    recent_entries: list[UsageLedgerEntryResponse]


@router.get("/policy", response_model=TenantModelPolicyResponse)
def get_clinic_model_policy(current_user: User = Depends(verify_active_clinic_admin), db: Session = Depends(get_db)):
    set_postgres_tenant_context(db, current_user.clinic_id)
    row = db.query(TenantModelPolicy).filter(TenantModelPolicy.clinic_id == current_user.clinic_id).first()
    p = load_tenant_policy(db, current_user.clinic_id)
    return TenantModelPolicyResponse(
        clinic_id=p.clinic_id, is_custom=row is not None,
        primary_provider=p.primary_provider, primary_model=p.primary_model,
        embedding_provider=p.embedding_provider, embedding_model=p.embedding_model,
        fallback_routes=[FallbackRouteSchema(provider=r.provider, model=r.model, base_url=r.base_url) for r in p.fallback_routes],
        allow_external_egress=p.allow_external_egress, zero_data_retention_required=p.zero_data_retention_required,
        timeout_seconds=p.timeout_seconds, max_retries=p.max_retries,
        daily_budget_usd_micros=p.daily_budget_usd_micros, monthly_budget_usd_micros=p.monthly_budget_usd_micros,
        daily_token_limit=p.daily_token_limit,
    )


@router.put("/policy", response_model=TenantModelPolicyResponse)
def upsert_clinic_model_policy(payload: TenantModelPolicyUpdate, current_user: User = Depends(verify_active_clinic_admin), db: Session = Depends(get_db)):
    set_postgres_tenant_context(db, current_user.clinic_id)
    row = db.query(TenantModelPolicy).filter(TenantModelPolicy.clinic_id == current_user.clinic_id).first()
    fallbacks = [r.model_dump(exclude_none=True) for r in payload.fallback_routes]
    fields = dict(
        primary_provider=payload.primary_provider, primary_model=payload.primary_model,
        embedding_provider=payload.embedding_provider, embedding_model=payload.embedding_model,
        fallback_routes_json=fallbacks, allow_external_egress=payload.allow_external_egress,
        zero_data_retention_required=payload.zero_data_retention_required,
        timeout_seconds=payload.timeout_seconds, max_retries=payload.max_retries,
        daily_budget_usd_micros=payload.daily_budget_usd_micros,
        monthly_budget_usd_micros=payload.monthly_budget_usd_micros,
        daily_token_limit=payload.daily_token_limit, updated_by_user_id=current_user.id,
    )
    if row is None:
        row = TenantModelPolicy(clinic_id=current_user.clinic_id, **fields)
        db.add(row)
    else:
        for k, v in fields.items():
            setattr(row, k, v)
    db.flush()
    record_audit_event(
        db, actor_id=current_user.id, clinic_id=current_user.clinic_id,
        action="ai_gateway.policy.updated", entity_type="tenant_model_policy", entity_id=str(row.id),
        metadata={"primary_provider": row.primary_provider, "primary_model": row.primary_model, "fallback_count": len(fallbacks)},
    )
    db.commit()
    db.refresh(row)
    return TenantModelPolicyResponse(
        clinic_id=row.clinic_id, is_custom=True, primary_provider=row.primary_provider, primary_model=row.primary_model,
        embedding_provider=row.embedding_provider, embedding_model=row.embedding_model,
        fallback_routes=payload.fallback_routes, allow_external_egress=bool(row.allow_external_egress),
        zero_data_retention_required=bool(row.zero_data_retention_required), timeout_seconds=int(row.timeout_seconds),
        max_retries=int(row.max_retries), daily_budget_usd_micros=int(row.daily_budget_usd_micros),
        monthly_budget_usd_micros=int(row.monthly_budget_usd_micros), daily_token_limit=int(row.daily_token_limit),
    )


@router.get("/usage", response_model=GatewayUsageSummaryResponse)
def get_clinic_model_usage(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(verify_active_clinic_admin),
    db: Session = Depends(get_db),
):
    set_postgres_tenant_context(db, current_user.clinic_id)
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    rows = db.query(LLMUsageLedger).filter(LLMUsageLedger.clinic_id == current_user.clinic_id, LLMUsageLedger.created_at >= cutoff).order_by(LLMUsageLedger.created_at.desc(), LLMUsageLedger.id.desc()).all()
    f_acc: dict[str, list[int]] = {}
    p_acc: dict[str, list[int]] = {}
    for r in rows:
        for acc, key in ((f_acc, r.feature_name), (p_acc, r.provider)):
            b = acc.setdefault(key, [0, 0, 0])
            b[0] += 1; b[1] += int(r.total_tokens); b[2] += int(r.cost_usd_micros)
    return GatewayUsageSummaryResponse(
        clinic_id=current_user.clinic_id, window_days=days, total_requests=len(rows),
        success_requests=sum(1 for r in rows if r.status == "success"),
        failed_requests=sum(1 for r in rows if r.status in {"failed", "circuit_open"}),
        blocked_requests=sum(1 for r in rows if r.status in {"blocked_budget", "blocked_egress"}),
        fallback_requests=sum(1 for r in rows if r.fallback_used),
        total_tokens=sum(int(r.total_tokens) for r in rows),
        total_cost_usd_micros=sum(int(r.cost_usd_micros) for r in rows),
        by_feature=[UsageBucketResponse(key=k, requests=v[0], total_tokens=v[1], cost_usd_micros=v[2]) for k, v in sorted(f_acc.items(), key=lambda x: (-x[1][2], x[0]))],
        by_provider=[UsageBucketResponse(key=k, requests=v[0], total_tokens=v[1], cost_usd_micros=v[2]) for k, v in sorted(p_acc.items(), key=lambda x: (-x[1][2], x[0]))],
        recent_entries=[UsageLedgerEntryResponse(id=r.id, request_id=r.request_id, feature_name=r.feature_name, operation_type=r.operation_type, provider=r.provider, model=r.model, fallback_used=bool(r.fallback_used), attempt_count=int(r.attempt_count), status=r.status, error_code=r.error_code, prompt_tokens=int(r.prompt_tokens), completion_tokens=int(r.completion_tokens), total_tokens=int(r.total_tokens), cost_usd_micros=int(r.cost_usd_micros), latency_ms=int(r.latency_ms), created_at=r.created_at) for r in rows[:limit]],
    )
