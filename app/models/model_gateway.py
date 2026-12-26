'''Multi-tenant Model Gateway policy and immutable PHI-free usage ledger models.'''

from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


JSONBCompat = JSON().with_variant(JSONB(), "postgresql")


class TenantModelPolicy(Base):
    '''Per-clinic LLM routing, fallback, egress, and budget guardrails.'''

    __tablename__ = "tenant_model_policies"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, unique=True, index=True)
    primary_provider = Column(String(40), nullable=False, default="gemini")
    primary_model = Column(String(120), nullable=False, default="gemini-2.5-flash")
    embedding_provider = Column(String(40), nullable=False, default="gemini")
    embedding_model = Column(String(120), nullable=False, default="gemini-embedding-001")
    fallback_routes_json = Column(JSONBCompat, nullable=False, default=list)
    allow_external_egress = Column(Boolean, nullable=False, default=True)
    zero_data_retention_required = Column(Boolean, nullable=False, default=True)
    timeout_seconds = Column(Integer, nullable=False, default=20)
    max_retries = Column(Integer, nullable=False, default=1)
    daily_budget_usd_micros = Column(BigInteger, nullable=False, default=25_000_000)
    monthly_budget_usd_micros = Column(BigInteger, nullable=False, default=250_000_000)
    daily_token_limit = Column(BigInteger, nullable=False, default=2_000_000)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    __table_args__ = (
        CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 120",
            name="ck_tenant_model_policies_timeout_range",
        ),
        CheckConstraint(
            "max_retries >= 0 AND max_retries <= 5",
            name="ck_tenant_model_policies_retries_range",
        ),
        CheckConstraint(
            "daily_budget_usd_micros >= 0 AND monthly_budget_usd_micros >= 0 AND daily_token_limit >= 0",
            name="ck_tenant_model_policies_budgets_non_negative",
        ),
    )


class LLMUsageLedger(Base):
    '''Append-only, PHI-free token, cost (micro-USD), latency, and fallback telemetry.'''

    __tablename__ = "llm_usage_ledger"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    request_id = Column(String(64), nullable=False, index=True)
    feature_name = Column(String(80), nullable=False, index=True)
    operation_type = Column(String(32), nullable=False, default="completion")
    provider = Column(String(40), nullable=False, index=True)
    model = Column(String(120), nullable=False)
    fallback_used = Column(Boolean, nullable=False, default=False)
    attempt_count = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, index=True)
    error_code = Column(String(80), nullable=True)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    cost_usd_micros = Column(BigInteger, nullable=False, default=0)
    latency_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'failed', 'blocked_budget', 'blocked_egress', 'circuit_open')",
            name="ck_llm_usage_ledger_status",
        ),
        CheckConstraint(
            "operation_type IN ('completion', 'json_completion', 'embedding')",
            name="ck_llm_usage_ledger_operation_type",
        ),
        CheckConstraint(
            "prompt_tokens >= 0 AND completion_tokens >= 0 AND total_tokens >= 0 "
            "AND cost_usd_micros >= 0 AND latency_ms >= 0 AND attempt_count >= 0",
            name="ck_llm_usage_ledger_non_negative",
        ),
        Index("ix_llm_usage_ledger_clinic_created", "clinic_id", "created_at"),
        Index("ix_llm_usage_ledger_clinic_feature_created", "clinic_id", "feature_name", "created_at"),
        UniqueConstraint("clinic_id", "request_id", name="uq_llm_usage_ledger_clinic_request"),
    )
