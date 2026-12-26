'''Policy lookup, budget checks, and PHI-free ledger persistence for GFI Model Gateway.'''

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_embedding_model
from app.core.database import set_postgres_tenant_context
from app.core.model_gateway.types import (
    BudgetExceededError,
    ProviderRoute,
    TenantPolicyConfig,
)
from app.models.model_gateway import LLMUsageLedger, TenantModelPolicy

logger = logging.getLogger(__name__)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def default_policy_for_clinic(clinic_id: int) -> TenantPolicyConfig:
    primary_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    fallback_routes: list[ProviderRoute] = []
    fallback_provider = os.getenv("LLM_FALLBACK_PROVIDER", "").strip()
    fallback_model = os.getenv("LLM_FALLBACK_MODEL", "").strip()
    if fallback_provider and fallback_model:
        fallback_routes.append(
            ProviderRoute(
                provider=fallback_provider,
                model=fallback_model,
                base_url=os.getenv("OPENAI_API_BASE") if fallback_provider == "openai_compatible" else None,
            )
        )
    return TenantPolicyConfig(
        clinic_id=clinic_id,
        primary_provider="gemini",
        primary_model=primary_model,
        embedding_provider="gemini",
        embedding_model=get_embedding_model(),
        fallback_routes=tuple(fallback_routes),
    )


def load_tenant_policy(db: Session | None, clinic_id: int) -> TenantPolicyConfig:
    if db is None:
        return default_policy_for_clinic(clinic_id)
    set_postgres_tenant_context(db, clinic_id)
    row = (
        db.query(TenantModelPolicy)
        .filter(TenantModelPolicy.clinic_id == clinic_id)
        .first()
    )
    if row is None:
        return default_policy_for_clinic(clinic_id)

    fallbacks: list[ProviderRoute] = []
    for item in row.fallback_routes_json or []:
        if isinstance(item, dict) and item.get("provider") and item.get("model"):
            fallbacks.append(
                ProviderRoute(
                    provider=str(item["provider"]).strip(),
                    model=str(item["model"]).strip(),
                    base_url=str(item["base_url"]).strip() if item.get("base_url") else None,
                )
            )
    return TenantPolicyConfig(
        clinic_id=clinic_id,
        primary_provider=row.primary_provider,
        primary_model=row.primary_model,
        embedding_provider=row.embedding_provider,
        embedding_model=row.embedding_model,
        fallback_routes=tuple(fallbacks),
        allow_external_egress=bool(row.allow_external_egress),
        zero_data_retention_required=bool(row.zero_data_retention_required),
        timeout_seconds=int(row.timeout_seconds),
        max_retries=int(row.max_retries),
        daily_budget_usd_micros=int(row.daily_budget_usd_micros),
        monthly_budget_usd_micros=int(row.monthly_budget_usd_micros),
        daily_token_limit=int(row.daily_token_limit),
    )


def check_tenant_budget(db: Session | None, policy: TenantPolicyConfig) -> None:
    if db is None:
        return
    set_postgres_tenant_context(db, policy.clinic_id)
    now = _utc_now_naive()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = day_start.replace(day=1)

    daily_cost, daily_tokens = (
        db.query(
            func.coalesce(func.sum(LLMUsageLedger.cost_usd_micros), 0),
            func.coalesce(func.sum(LLMUsageLedger.total_tokens), 0),
        )
        .filter(
            LLMUsageLedger.clinic_id == policy.clinic_id,
            LLMUsageLedger.status == "success",
            LLMUsageLedger.created_at >= day_start,
        )
        .one()
    )
    if policy.daily_budget_usd_micros > 0 and int(daily_cost) >= policy.daily_budget_usd_micros:
        raise BudgetExceededError("Clinic daily AI budget limit has been reached")
    if policy.daily_token_limit > 0 and int(daily_tokens) >= policy.daily_token_limit:
        raise BudgetExceededError("Clinic daily AI token limit has been reached")

    monthly_cost = (
        db.query(func.coalesce(func.sum(LLMUsageLedger.cost_usd_micros), 0))
        .filter(
            LLMUsageLedger.clinic_id == policy.clinic_id,
            LLMUsageLedger.status == "success",
            LLMUsageLedger.created_at >= month_start,
        )
        .scalar()
    )
    if policy.monthly_budget_usd_micros > 0 and int(monthly_cost or 0) >= policy.monthly_budget_usd_micros:
        raise BudgetExceededError("Clinic monthly AI budget limit has been reached")


def record_usage_ledger(
    db: Session | None,
    *,
    clinic_id: int,
    request_id: str,
    feature_name: str,
    operation_type: str,
    provider: str,
    model: str,
    fallback_used: bool,
    attempt_count: int,
    status: str,
    error_code: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    cost_usd_micros: int = 0,
    latency_ms: int = 0,
    commit: bool = False,
) -> None:
    if db is None:
        return
    try:
        set_postgres_tenant_context(db, clinic_id)
        entry = LLMUsageLedger(
            clinic_id=clinic_id,
            request_id=request_id[:64],
            feature_name=feature_name[:80],
            operation_type=operation_type,
            provider=provider[:40],
            model=model[:120],
            fallback_used=fallback_used,
            attempt_count=max(0, int(attempt_count)),
            status=status,
            error_code=error_code[:80] if error_code else None,
            prompt_tokens=max(0, int(prompt_tokens)),
            completion_tokens=max(0, int(completion_tokens)),
            total_tokens=max(0, int(total_tokens)),
            cost_usd_micros=max(0, int(cost_usd_micros)),
            latency_ms=max(0, int(latency_ms)),
        )
        db.add(entry)
        if commit:
            db.commit()
        else:
            db.flush()
    except SQLAlchemyError as exc:
        logger.warning(
            "Failed to record llm_usage_ledger entry (exception_type=%s)",
            type(exc).__name__,
        )
