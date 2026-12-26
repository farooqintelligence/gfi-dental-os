'''Add tenant_model_policies and llm_usage_ledger tables with forced PostgreSQL RLS.

Revision ID: 20261224_phase1_model_gateway
Revises: 20261224_phase0b_rls_helpers
Create Date: 2026-12-24
'''

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261224_phase1_model_gateway"
down_revision: Union[str, None] = "20261224_phase0b_rls_helpers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RLS_EXPRESSION = "NULLIF(current_setting('app.current_clinic_id', true), '')::integer"
GATEWAY_TABLES: tuple[str, ...] = ("tenant_model_policies", "llm_usage_ledger")


def _jsonb_compat():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tenant_model_policies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("primary_provider", sa.String(length=40), nullable=False),
        sa.Column("primary_model", sa.String(length=120), nullable=False),
        sa.Column("embedding_provider", sa.String(length=40), nullable=False),
        sa.Column("embedding_model", sa.String(length=120), nullable=False),
        sa.Column("fallback_routes_json", _jsonb_compat(), nullable=False),
        sa.Column("allow_external_egress", sa.Boolean(), nullable=False),
        sa.Column("zero_data_retention_required", sa.Boolean(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("daily_budget_usd_micros", sa.BigInteger(), nullable=False),
        sa.Column("monthly_budget_usd_micros", sa.BigInteger(), nullable=False),
        sa.Column("daily_token_limit", sa.BigInteger(), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", name="uq_tenant_model_policies_clinic_id"),
        sa.CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 120",
            name="ck_tenant_model_policies_timeout_range",
        ),
        sa.CheckConstraint(
            "max_retries >= 0 AND max_retries <= 5",
            name="ck_tenant_model_policies_retries_range",
        ),
        sa.CheckConstraint(
            "daily_budget_usd_micros >= 0 AND monthly_budget_usd_micros >= 0 AND daily_token_limit >= 0",
            name="ck_tenant_model_policies_budgets_non_negative",
        ),
    )
    op.create_index("ix_tenant_model_policies_id", "tenant_model_policies", ["id"], unique=False)
    op.create_index("ix_tenant_model_policies_clinic_id", "tenant_model_policies", ["clinic_id"], unique=True)

    op.create_table(
        "llm_usage_ledger",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("feature_name", sa.String(length=80), nullable=False),
        sa.Column("operation_type", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("fallback_used", sa.Boolean(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False),
        sa.Column("completion_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd_micros", sa.BigInteger(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "request_id", name="uq_llm_usage_ledger_clinic_request"),
        sa.CheckConstraint(
            "status IN ('success', 'failed', 'blocked_budget', 'blocked_egress', 'circuit_open')",
            name="ck_llm_usage_ledger_status",
        ),
        sa.CheckConstraint(
            "operation_type IN ('completion', 'json_completion', 'embedding')",
            name="ck_llm_usage_ledger_operation_type",
        ),
        sa.CheckConstraint(
            "prompt_tokens >= 0 AND completion_tokens >= 0 AND total_tokens >= 0 "
            "AND cost_usd_micros >= 0 AND latency_ms >= 0 AND attempt_count >= 0",
            name="ck_llm_usage_ledger_non_negative",
        ),
    )
    op.create_index("ix_llm_usage_ledger_id", "llm_usage_ledger", ["id"], unique=False)
    op.create_index("ix_llm_usage_ledger_clinic_id", "llm_usage_ledger", ["clinic_id"], unique=False)
    op.create_index("ix_llm_usage_ledger_request_id", "llm_usage_ledger", ["request_id"], unique=False)
    op.create_index("ix_llm_usage_ledger_feature_name", "llm_usage_ledger", ["feature_name"], unique=False)
    op.create_index("ix_llm_usage_ledger_provider", "llm_usage_ledger", ["provider"], unique=False)
    op.create_index("ix_llm_usage_ledger_status", "llm_usage_ledger", ["status"], unique=False)
    op.create_index("ix_llm_usage_ledger_created_at", "llm_usage_ledger", ["created_at"], unique=False)
    op.create_index(
        "ix_llm_usage_ledger_clinic_created",
        "llm_usage_ledger",
        ["clinic_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_llm_usage_ledger_clinic_feature_created",
        "llm_usage_ledger",
        ["clinic_id", "feature_name", "created_at"],
        unique=False,
    )

    if op.get_bind().dialect.name == "postgresql":
        for table_name in GATEWAY_TABLES:
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(
                f"CREATE POLICY {policy_name} ON {table_name} "
                f"USING (clinic_id = {RLS_EXPRESSION}) "
                f"WITH CHECK (clinic_id = {RLS_EXPRESSION})"
            )
            op.execute(
                f'''
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gfi_app_runtime') THEN
                        EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table_name} TO gfi_app_runtime';
                        EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE public.{table_name}_id_seq TO gfi_app_runtime';
                    END IF;
                END
                $$
                '''
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table_name in reversed(GATEWAY_TABLES):
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
            op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_llm_usage_ledger_clinic_feature_created", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_clinic_created", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_created_at", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_status", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_provider", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_feature_name", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_request_id", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_clinic_id", table_name="llm_usage_ledger")
    op.drop_index("ix_llm_usage_ledger_id", table_name="llm_usage_ledger")
    op.drop_table("llm_usage_ledger")

    op.drop_index("ix_tenant_model_policies_clinic_id", table_name="tenant_model_policies")
    op.drop_index("ix_tenant_model_policies_id", table_name="tenant_model_policies")
    op.drop_table("tenant_model_policies")
