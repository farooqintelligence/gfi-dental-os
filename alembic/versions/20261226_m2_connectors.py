"""Add M2 Connector Gateway tables with clinic-scoped PostgreSQL RLS.

Revision ID: 20261226_m2_connectors
Revises: 20261226_phase0c_ent_rls
Create Date: 2026-12-26
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261226_m2_connectors"
down_revision: Union[str, None] = "20261226_phase0c_ent_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

M2_TABLES: tuple[str, ...] = (
    "connector_connections",
    "external_records",
    "connector_sync_jobs",
)


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "connector_connections",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("auth_ref", sa.String(length=255), nullable=False),
        sa.Column("source_clinic_id", sa.String(length=120), nullable=False),
        sa.Column(
            "system_of_record_policy",
            sa.String(length=32),
            nullable=False,
            server_default="external_authoritative",
        ),
        sa.Column(
            "conflict_policy",
            sa.String(length=32),
            nullable=False,
            server_default="manual_review",
        ),
        sa.Column("capabilities_json", _json_type(), nullable=False),
        sa.Column("config_json", _json_type(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("last_tested_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "clinic_id",
            "provider",
            "source_clinic_id",
            name="uq_connector_conn_clinic_provider_source",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'error', 'revoked')",
            name="ck_connector_connections_status",
        ),
        sa.CheckConstraint(
            "conflict_policy IN ('manual_review', 'source_wins', 'local_wins')",
            name="ck_connector_connections_conflict_policy",
        ),
        sa.CheckConstraint(
            "system_of_record_policy IN ('external_authoritative', 'gfi_authoritative', 'shared_subledger')",
            name="ck_connector_connections_sor_policy",
        ),
    )
    op.create_index("ix_connector_connections_clinic_id", "connector_connections", ["clinic_id"])
    op.create_index("ix_connector_connections_provider", "connector_connections", ["provider"])
    op.create_index("ix_connector_connections_status", "connector_connections", ["status"])

    op.create_table(
        "external_records",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connector_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_system", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("internal_id", sa.Integer(), nullable=False),
        sa.Column("external_id", sa.String(length=160), nullable=False),
        sa.Column("source_clinic_id", sa.String(length=120), nullable=False),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        sa.Column("mapping_version", sa.String(length=32), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "reconciliation_status",
            sa.String(length=24),
            nullable=False,
            server_default="reconciled",
        ),
        sa.Column("conflict_details_json", _json_type(), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint(
            "clinic_id",
            "connection_id",
            "entity_type",
            "external_id",
            name="uq_external_records_source_key",
        ),
        sa.CheckConstraint(
            "reconciliation_status IN ('reconciled', 'conflict', 'error')",
            name="ck_external_records_reconciliation_status",
        ),
    )
    op.create_index("ix_external_records_clinic_id", "external_records", ["clinic_id"])
    op.create_index("ix_external_records_connection_id", "external_records", ["connection_id"])
    op.create_index("ix_external_records_entity_type", "external_records", ["entity_type"])
    op.create_index("ix_external_records_internal_id", "external_records", ["internal_id"])
    op.create_index(
        "ix_external_records_reconciliation_status",
        "external_records",
        ["reconciliation_status"],
    )
    op.create_index(
        "ix_external_records_clinic_entity_internal",
        "external_records",
        ["clinic_id", "entity_type", "internal_id"],
    )

    op.create_table(
        "connector_sync_jobs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column(
            "connection_id",
            sa.Integer(),
            sa.ForeignKey("connector_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("job_key", sa.String(length=120), nullable=False),
        sa.Column("entity_types_json", _json_type(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("records_fetched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("records_unchanged", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("conflict_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("summary_json", _json_type(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("clinic_id", "job_key", name="uq_connector_sync_jobs_clinic_key"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial_conflict', 'failed')",
            name="ck_connector_sync_jobs_status",
        ),
    )
    op.create_index("ix_connector_sync_jobs_clinic_id", "connector_sync_jobs", ["clinic_id"])
    op.create_index("ix_connector_sync_jobs_connection_id", "connector_sync_jobs", ["connection_id"])
    op.create_index("ix_connector_sync_jobs_status", "connector_sync_jobs", ["status"])
    op.create_index("ix_connector_sync_jobs_created_at", "connector_sync_jobs", ["created_at"])
    op.create_index(
        "ix_connector_sync_jobs_conn_created",
        "connector_sync_jobs",
        ["connection_id", "created_at"],
    )

    if op.get_bind().dialect.name == "postgresql":
        for table_name in M2_TABLES:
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
        for table_name in reversed(M2_TABLES):
            policy_name = f"clinic_isolation_{table_name}"
            op.execute(f"DROP POLICY IF EXISTS {policy_name} ON public.{table_name}")
            op.execute(f"ALTER TABLE public.{table_name} NO FORCE ROW LEVEL SECURITY")

    op.drop_table("connector_sync_jobs")
    op.drop_table("external_records")
    op.drop_table("connector_connections")
