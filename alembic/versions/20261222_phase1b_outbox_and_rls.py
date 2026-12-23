"""Add transactional outbox table and PostgreSQL Row-Level Security policies.

Revision ID: 20261222_phase1b_outbox_and_rls
Revises: 20260201_add_audit_logs
Create Date: 2026-12-22

IMPORTANT (Supabase / PostgreSQL RLS enforcement):
Supabase's default ``postgres`` role typically carries ``BYPASSRLS``.
For live production tenant isolation, run migrations with the owner/migration role
and connect FastAPI using a dedicated non-owner, ``NOBYPASSRLS`` application role.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261222_phase1b_outbox_and_rls"
down_revision: Union[str, None] = "20260201_add_audit_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tenant-scoped tables keyed by Integer column `clinic_id` (22 tables: 20 NOT NULL + 2 nullable).
TENANT_CLINIC_ID_TABLES: tuple[str, ...] = (
    "users",
    "revoked_tokens",
    "refresh_sessions",
    "patients",
    "appointments",
    "treatment_plans",
    "telephony_calls",
    "security_audit_logs",
    "audit_logs",
    "ecah_audit_logs",
    "claims_audit_logs",
    "license_review_audit_logs",
    "branch_nodes",
    "branch_sync_audit_logs",
    "inventory_items",
    "agent_execution_trace_logs",
    "idempotency_records",
    "insurance_claims",
    "recall_campaigns",
    "purchase_orders",
    "clinical_audits",
    "outbox_events",
)

# Global platform tables intentionally excluded from clinic_id RLS (SUPER_ADMIN only):
# - tenant_enterprises (no clinic_id column; global DSO registry)
# - enterprise_contracts (scoped to tenant_enterprises.id; global SUPER_ADMIN registry)

RLS_EXPRESSION = "NULLIF(current_setting('app.current_clinic_id', true), '')::integer"


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=120), nullable=False),
        sa.Column("aggregate_type", sa.String(length=80), nullable=False),
        sa.Column("aggregate_id", sa.String(length=120), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column(
            "payload",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('pending', 'processing', 'published', 'failed', 'dead_letter')",
            name="ck_outbox_events_status",
        ),
    )
    op.create_index("ix_outbox_events_id", "outbox_events", ["id"], unique=False)
    op.create_index("ix_outbox_events_clinic_id", "outbox_events", ["clinic_id"], unique=False)
    op.create_index("ix_outbox_events_event_id", "outbox_events", ["event_id"], unique=True)
    op.create_index("ix_outbox_events_aggregate_type", "outbox_events", ["aggregate_type"], unique=False)
    op.create_index("ix_outbox_events_event_type", "outbox_events", ["event_type"], unique=False)
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"], unique=False)
    op.create_index("ix_outbox_events_next_attempt_at", "outbox_events", ["next_attempt_at"], unique=False)
    op.create_index("ix_outbox_events_created_at", "outbox_events", ["created_at"], unique=False)
    op.create_index(
        "ix_outbox_events_status_next_attempt_at",
        "outbox_events",
        ["status", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_outbox_events_clinic_id_created_at",
        "outbox_events",
        ["clinic_id", "created_at"],
        unique=False,
    )

    if op.get_bind().dialect.name == "postgresql":
        # Tenant root table uses primary key `id` rather than `clinic_id`.
        op.execute("ALTER TABLE clinics ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE clinics FORCE ROW LEVEL SECURITY")
        op.execute("DROP POLICY IF EXISTS clinic_isolation_clinics ON clinics")
        op.execute(
            f"CREATE POLICY clinic_isolation_clinics ON clinics "
            f"USING (id = {RLS_EXPRESSION}) "
            f"WITH CHECK (id = {RLS_EXPRESSION})"
        )

        for table_name in TENANT_CLINIC_ID_TABLES:
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(
                f"CREATE POLICY {policy_name} ON {table_name} "
                f"USING (clinic_id = {RLS_EXPRESSION}) "
                f"WITH CHECK (clinic_id = {RLS_EXPRESSION})"
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table_name in reversed(TENANT_CLINIC_ID_TABLES):
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

        op.execute("DROP POLICY IF EXISTS clinic_isolation_clinics ON clinics")
        op.execute("ALTER TABLE clinics NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE clinics DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_outbox_events_clinic_id_created_at", table_name="outbox_events")
    op.drop_index("ix_outbox_events_status_next_attempt_at", table_name="outbox_events")
    op.drop_index("ix_outbox_events_created_at", table_name="outbox_events")
    op.drop_index("ix_outbox_events_next_attempt_at", table_name="outbox_events")
    op.drop_index("ix_outbox_events_status", table_name="outbox_events")
    op.drop_index("ix_outbox_events_event_type", table_name="outbox_events")
    op.drop_index("ix_outbox_events_aggregate_type", table_name="outbox_events")
    op.drop_index("ix_outbox_events_event_id", table_name="outbox_events")
    op.drop_index("ix_outbox_events_clinic_id", table_name="outbox_events")
    op.drop_index("ix_outbox_events_id", table_name="outbox_events")
    op.drop_table("outbox_events")
