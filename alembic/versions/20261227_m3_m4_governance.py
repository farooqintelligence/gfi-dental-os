"""Add M3/M4 governance tables with clinic-scoped PostgreSQL RLS.

Revision ID: 20261227_m3_m4_governance
Revises: 20261226_m2_connectors
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261227_m3_m4_governance"
down_revision: Union[str, None] = "20261226_m2_connectors"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GOV_TABLES: tuple[str, ...] = (
    "agent_definitions",
    "approval_requests",
    "workflow_runs",
    "action_verifications",
)


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "agent_definitions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("agent_key", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("autonomy_tier", sa.String(length=8), nullable=False, server_default="L2"),
        sa.Column("allowed_tools_json", _json_type(), nullable=False),
        sa.Column("requires_approval_actions_json", _json_type(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("clinic_id", "agent_key", name="uq_agent_def_clinic_key"),
        sa.CheckConstraint(
            "autonomy_tier IN ('L0', 'L1', 'L2', 'L3', 'L4')",
            name="ck_agent_definitions_tier",
        ),
    )
    op.create_index("ix_agent_definitions_clinic_id", "agent_definitions", ["clinic_id"])
    op.create_index("ix_agent_definitions_enabled", "agent_definitions", ["enabled"])

    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("action_type", sa.String(length=80), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False, server_default="high"),
        sa.Column("target_entity_type", sa.String(length=48), nullable=False),
        sa.Column("target_entity_id", sa.String(length=120), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False),
        sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("clinic_id", "idempotency_key", name="uq_approval_clinic_idem"),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired')",
            name="ck_approval_requests_status",
        ),
        sa.CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_approval_requests_risk",
        ),
    )
    op.create_index("ix_approval_requests_clinic_id", "approval_requests", ["clinic_id"])
    op.create_index("ix_approval_requests_action_type", "approval_requests", ["action_type"])
    op.create_index("ix_approval_requests_status", "approval_requests", ["status"])
    op.create_index("ix_approval_requests_expires_at", "approval_requests", ["expires_at"])
    op.create_index("ix_approval_requests_created_at", "approval_requests", ["created_at"])

    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("workflow_key", sa.String(length=80), nullable=False),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False),
        sa.Column(
            "approval_request_id",
            sa.Integer(),
            sa.ForeignKey("approval_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("autonomy_tier", sa.String(length=8), nullable=False, server_default="L3"),
        sa.Column("input_json", _json_type(), nullable=False),
        sa.Column("output_json", _json_type(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("clinic_id", "idempotency_key", name="uq_workflow_runs_clinic_idem"),
        sa.CheckConstraint(
            "status IN ('queued', 'awaiting_approval', 'running', 'succeeded', 'failed', 'rejected')",
            name="ck_workflow_runs_status",
        ),
    )
    op.create_index("ix_workflow_runs_clinic_id", "workflow_runs", ["clinic_id"])
    op.create_index("ix_workflow_runs_workflow_key", "workflow_runs", ["workflow_key"])
    op.create_index("ix_workflow_runs_approval_request_id", "workflow_runs", ["approval_request_id"])
    op.create_index("ix_workflow_runs_status", "workflow_runs", ["status"])
    op.create_index("ix_workflow_runs_created_at", "workflow_runs", ["created_at"])
    op.create_index("ix_workflow_runs_clinic_created", "workflow_runs", ["clinic_id", "created_at"])

    op.create_table(
        "action_verifications",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column(
            "workflow_run_id",
            sa.Integer(),
            sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connector_connections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("entity_type", sa.String(length=48), nullable=False),
        sa.Column("external_id", sa.String(length=160), nullable=False),
        sa.Column("expected_status", sa.String(length=48), nullable=False),
        sa.Column("observed_status", sa.String(length=48), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("details_json", _json_type(), nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_action_verifications_clinic_id", "action_verifications", ["clinic_id"])
    op.create_index("ix_action_verifications_workflow_run_id", "action_verifications", ["workflow_run_id"])
    op.create_index("ix_action_verifications_connection_id", "action_verifications", ["connection_id"])
    op.create_index("ix_action_verifications_verified", "action_verifications", ["verified"])

    if op.get_bind().dialect.name == "postgresql":
        for table_name in GOV_TABLES:
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON public.{table_name}")
            op.execute(
                f"""
                CREATE POLICY {policy_name}
                ON public.{table_name}
                FOR ALL
                USING (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
                WITH CHECK (clinic_id = NULLIF(current_setting('app.current_clinic_id', true), '')::integer)
                """
            )
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gfi_app_runtime') THEN
                        EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table_name} TO gfi_app_runtime';
                        EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.{table_name}_id_seq TO gfi_app_runtime';
                    END IF;
                END
                $$
                """
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table_name in reversed(GOV_TABLES):
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON public.{table_name}")
            op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")

    op.drop_table("action_verifications")
    op.drop_table("workflow_runs")
    op.drop_table("approval_requests")
    op.drop_table("agent_definitions")
