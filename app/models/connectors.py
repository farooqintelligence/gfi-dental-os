"""Clinic-scoped Connector Gateway models (M2: connections, provenance, sync jobs)."""

from datetime import datetime, timezone

from sqlalchemy import (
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


class ConnectorConnection(Base):
    """Registered external system connection for a single clinic tenant."""

    __tablename__ = "connector_connections"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    provider = Column(String(64), nullable=False, index=True)
    display_name = Column(String(160), nullable=False)
    # Secret reference only (e.g., vault://... or env://...); never store raw credentials.
    auth_ref = Column(String(255), nullable=False)
    source_clinic_id = Column(String(120), nullable=False)
    system_of_record_policy = Column(
        String(32),
        nullable=False,
        default="external_authoritative",
    )
    conflict_policy = Column(
        String(32),
        nullable=False,
        default="manual_review",
    )
    capabilities_json = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    config_json = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    status = Column(String(24), nullable=False, default="active", index=True)
    last_tested_at = Column(DateTime, nullable=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "provider",
            "source_clinic_id",
            name="uq_connector_conn_clinic_provider_source",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'error', 'revoked')",
            name="ck_connector_connections_status",
        ),
        CheckConstraint(
            "conflict_policy IN ('manual_review', 'source_wins', 'local_wins')",
            name="ck_connector_connections_conflict_policy",
        ),
        CheckConstraint(
            "system_of_record_policy IN ('external_authoritative', 'gfi_authoritative', 'shared_subledger')",
            name="ck_connector_connections_sor_policy",
        ),
    )


class ExternalRecord(Base):
    """Canonical provenance and reconciliation ledger linking external IDs to internal rows."""

    __tablename__ = "external_records"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    connection_id = Column(
        Integer,
        ForeignKey("connector_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_system = Column(String(64), nullable=False)
    entity_type = Column(String(32), nullable=False, index=True)
    internal_id = Column(Integer, nullable=False, index=True)
    external_id = Column(String(160), nullable=False)
    source_clinic_id = Column(String(120), nullable=False)
    source_version = Column(String(64), nullable=False)
    mapping_version = Column(String(32), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    reconciliation_status = Column(
        String(24),
        nullable=False,
        default="reconciled",
        index=True,
    )
    # Non-PHI conflict metadata (changed field names and UTC timestamps only).
    conflict_details_json = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=True,
    )
    last_synced_at = Column(DateTime, nullable=False, default=_utc_now)
    created_at = Column(DateTime, nullable=False, default=_utc_now)
    updated_at = Column(DateTime, nullable=False, default=_utc_now, onupdate=_utc_now)

    __table_args__ = (
        UniqueConstraint(
            "clinic_id",
            "connection_id",
            "entity_type",
            "external_id",
            name="uq_external_records_source_key",
        ),
        CheckConstraint(
            "reconciliation_status IN ('reconciled', 'conflict', 'error')",
            name="ck_external_records_reconciliation_status",
        ),
        Index(
            "ix_external_records_clinic_entity_internal",
            "clinic_id",
            "entity_type",
            "internal_id",
        ),
    )


class ConnectorSyncJob(Base):
    """Idempotent execution ledger for connector synchronization runs and visible failures."""

    __tablename__ = "connector_sync_jobs"

    id = Column(Integer, primary_key=True, index=True)
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=False, index=True)
    connection_id = Column(
        Integer,
        ForeignKey("connector_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_key = Column(String(120), nullable=False)
    entity_types_json = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )
    status = Column(String(24), nullable=False, default="queued", index=True)
    records_fetched = Column(Integer, nullable=False, default=0)
    records_created = Column(Integer, nullable=False, default=0)
    records_updated = Column(Integer, nullable=False, default=0)
    records_unchanged = Column(Integer, nullable=False, default=0)
    conflict_count = Column(Integer, nullable=False, default=0)
    error_count = Column(Integer, nullable=False, default=0)
    error_code = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)
    summary_json = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utc_now, index=True)

    __table_args__ = (
        UniqueConstraint("clinic_id", "job_key", name="uq_connector_sync_jobs_clinic_key"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial_conflict', 'failed')",
            name="ck_connector_sync_jobs_status",
        ),
        Index(
            "ix_connector_sync_jobs_conn_created",
            "connection_id",
            "created_at",
        ),
    )
