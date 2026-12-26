"""Clinic-scoped M3/M4 governance models: agents, approvals, runs, verifications."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _json_col():
    return JSON().with_variant(JSONB(), "postgresql")


class AgentDefinition(Base):
    """Registered governed agent capability & autonomy ceiling per clinic."""

    __tablename__ = "agent_definitions"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    agent_key = Column(String(80), nullable=False)
    display_name = Column(String(160), nullable=False)
    autonomy_tier = Column(String(8), nullable=False, default="L2")
    allowed_tools_json = Column(_json_col(), nullable=False, default=list)
    requires_approval_actions_json = Column(_json_col(), nullable=False, default=list)
    enabled = Column(Boolean, nullable=False, default=True, index=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    __table_args__ = (
        UniqueConstraint("clinic_id", "agent_key", name="uq_agent_def_clinic_key"),
        CheckConstraint(
            "autonomy_tier IN ('L0', 'L1', 'L2', 'L3', 'L4')",
            name="ck_agent_definitions_tier",
        ),
    )


class ApprovalRequest(Base):
    """Human-in-the-loop approval record with separation of duties and expiry."""

    __tablename__ = "approval_requests"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    action_type = Column(String(80), nullable=False, index=True)
    risk_level = Column(String(16), nullable=False, default="high")
    target_entity_type = Column(String(48), nullable=False)
    target_entity_id = Column(String(120), nullable=False)
    idempotency_key = Column(String(120), nullable=False)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(24), nullable=False, default="pending", index=True)
    rationale = Column(Text, nullable=True)
    decision_note = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)

    __table_args__ = (
        UniqueConstraint("clinic_id", "idempotency_key", name="uq_approval_clinic_idem"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="ck_approval_requests_status",
        ),
        CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_approval_requests_risk",
        ),
    )


class WorkflowRun(Base):
    """Durable, idempotent governed workflow execution ledger."""

    __tablename__ = "workflow_runs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    workflow_key = Column(String(80), nullable=False, index=True)
    idempotency_key = Column(String(120), nullable=False)
    approval_request_id = Column(
        Integer,
        ForeignKey("approval_requests.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(
        String(24),
        nullable=False,
        default="queued",
        index=True,
    )
    autonomy_tier = Column(String(8), nullable=False, default="L3")
    input_json = Column(_json_col(), nullable=False, default=dict)
    output_json = Column(_json_col(), nullable=False, default=dict)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)

    __table_args__ = (
        UniqueConstraint("clinic_id", "idempotency_key", name="uq_workflow_runs_clinic_idem"),
        CheckConstraint(
            "status IN ('queued', 'awaiting_approval', 'running', 'succeeded', 'failed', 'rejected')",
            name="ck_workflow_runs_status",
        ),
        Index("ix_workflow_runs_clinic_created", "clinic_id", "created_at"),
    )


class ActionVerification(Base):
    """Post-action read-back verification evidence against source/internal state."""

    __tablename__ = "action_verifications"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    workflow_run_id = Column(
        Integer,
        ForeignKey("workflow_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    connection_id = Column(
        Integer,
        ForeignKey("connector_connections.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    entity_type = Column(String(48), nullable=False)
    external_id = Column(String(160), nullable=False)
    expected_status = Column(String(48), nullable=False)
    observed_status = Column(String(48), nullable=True)
    verified = Column(Boolean, nullable=False, default=False, index=True)
    details_json = Column(_json_col(), nullable=False, default=dict)
    checked_at = Column(DateTime, nullable=False, default=_utc_now)
