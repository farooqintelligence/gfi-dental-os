"""Clinic-scoped Connector Gateway API routes (M2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import verify_active_clinic_admin
from app.connectors.base import validate_auth_ref
from app.connectors.registry import get_connector, list_connector_manifests
from app.core.database import get_db
from app.models.connectors import (
    ConnectorConnection,
    ConnectorSyncJob,
    ExternalRecord,
)
from app.models.models import User
from app.services.audit_log import record_audit_event
from app.services.connector_sync import (
    SUPPORTED_SYNC_ENTITIES,
    run_connector_sync,
    test_connector_connection,
)

router = APIRouter(prefix="/api/v1", tags=["Connector Gateway"])


class ConnectionCreateRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=2, max_length=160)
    auth_ref: str = Field(min_length=6, max_length=255)
    source_clinic_id: str = Field(min_length=1, max_length=120)
    system_of_record_policy: Literal[
        "external_authoritative", "gfi_authoritative", "shared_subledger"
    ] = "external_authoritative"
    conflict_policy: Literal["manual_review", "source_wins", "local_wins"] = "manual_review"
    config: dict[str, Any] = Field(default_factory=dict)

    @field_validator("auth_ref")
    @classmethod
    def check_auth_ref(cls, value: str) -> str:
        return validate_auth_ref(value)


class ConnectionUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=160)
    status: Literal["active", "paused", "revoked"] | None = None
    system_of_record_policy: Literal[
        "external_authoritative", "gfi_authoritative", "shared_subledger"
    ] | None = None
    conflict_policy: Literal["manual_review", "source_wins", "local_wins"] | None = None
    config: dict[str, Any] | None = None


class ConnectionResponse(BaseModel):
    id: int
    clinic_id: int
    provider: str
    display_name: str
    auth_ref: str
    source_clinic_id: str
    system_of_record_policy: str
    conflict_policy: str
    capabilities: dict[str, Any]
    config: dict[str, Any]
    status: str
    last_tested_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class ExternalRecordResponse(BaseModel):
    id: int
    connection_id: int
    source_system: str
    entity_type: str
    internal_id: int
    external_id: str
    source_clinic_id: str
    source_version: str
    mapping_version: str
    reconciliation_status: str
    conflict_details: dict[str, Any] | None
    last_synced_at: datetime


class SyncJobCreateRequest(BaseModel):
    connection_id: int = Field(gt=0)
    entity_types: list[Literal["patient", "appointment"]] = Field(
        default_factory=lambda: list(SUPPORTED_SYNC_ENTITIES)
    )
    job_key: str | None = Field(default=None, min_length=3, max_length=120)


class SyncJobResponse(BaseModel):
    id: int
    clinic_id: int
    connection_id: int
    job_key: str
    entity_types: list[str]
    status: str
    records_fetched: int
    records_created: int
    records_updated: int
    records_unchanged: int
    conflict_count: int
    error_count: int
    error_code: str | None
    error_message: str | None
    summary: dict[str, Any]
    replayed: bool = False
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


def _serialize_connection(conn: ConnectorConnection) -> ConnectionResponse:
    return ConnectionResponse(
        id=conn.id,
        clinic_id=conn.clinic_id,
        provider=conn.provider,
        display_name=conn.display_name,
        auth_ref=conn.auth_ref,
        source_clinic_id=conn.source_clinic_id,
        system_of_record_policy=conn.system_of_record_policy,
        conflict_policy=conn.conflict_policy,
        capabilities=conn.capabilities_json or {},
        config=conn.config_json or {},
        status=conn.status,
        last_tested_at=conn.last_tested_at,
        last_sync_at=conn.last_sync_at,
        last_error=conn.last_error,
        created_at=conn.created_at,
        updated_at=conn.updated_at,
    )


def _serialize_job(job: ConnectorSyncJob, *, replayed: bool = False) -> SyncJobResponse:
    return SyncJobResponse(
        id=job.id,
        clinic_id=job.clinic_id,
        connection_id=job.connection_id,
        job_key=job.job_key,
        entity_types=list(job.entity_types_json or []),
        status=job.status,
        records_fetched=job.records_fetched,
        records_created=job.records_created,
        records_updated=job.records_updated,
        records_unchanged=job.records_unchanged,
        conflict_count=job.conflict_count,
        error_count=job.error_count,
        error_code=job.error_code,
        error_message=job.error_message,
        summary=job.summary_json or {},
        replayed=replayed,
        started_at=job.started_at,
        finished_at=job.finished_at,
        created_at=job.created_at,
    )


def _get_clinic_connection_or_404(
    db: Session, *, clinic_id: int, connection_id: int
) -> ConnectorConnection:
    conn = (
        db.query(ConnectorConnection)
        .filter(
            ConnectorConnection.clinic_id == clinic_id,
            ConnectorConnection.id == connection_id,
        )
        .first()
    )
    if conn is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Connector connection not found",
        )
    return conn

@router.get("/connectors")
def list_supported_connectors(
    current_user: User = Depends(verify_active_clinic_admin),
) -> dict[str, Any]:
    return {
        "clinic_id": current_user.clinic_id,
        "connectors": [m.to_dict() for m in list_connector_manifests()],
    }


@router.get("/connections", response_model=list[ConnectionResponse])
def list_connections(
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> list[ConnectionResponse]:
    rows = (
        db.query(ConnectorConnection)
        .filter(ConnectorConnection.clinic_id == current_user.clinic_id)
        .order_by(ConnectorConnection.id.desc())
        .all()
    )
    return [_serialize_connection(row) for row in rows]


@router.post("/connections", response_model=ConnectionResponse, status_code=status.HTTP_201_CREATED)
def create_connection(
    payload: ConnectionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> ConnectionResponse:
    try:
        connector = get_connector(payload.provider)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    manifest = connector.manifest()
    connection = ConnectorConnection(
        clinic_id=current_user.clinic_id,
        provider=manifest.provider,
        display_name=payload.display_name.strip(),
        auth_ref=payload.auth_ref,
        source_clinic_id=payload.source_clinic_id.strip(),
        system_of_record_policy=payload.system_of_record_policy,
        conflict_policy=payload.conflict_policy,
        capabilities_json=manifest.to_capabilities_dict(),
        config_json=payload.config,
        status="active",
    )
    db.add(connection)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A connection for this provider and source_clinic_id already exists.",
        ) from exc

    record_audit_event(
        db,
        actor_id=current_user.id,
        clinic_id=current_user.clinic_id,
        action="connector.connection.created",
        entity_type="connector_connection",
        entity_id=connection.id,
        metadata={
            "provider": connection.provider,
            "source_clinic_id": connection.source_clinic_id,
            "conflict_policy": connection.conflict_policy,
            "system_of_record_policy": connection.system_of_record_policy,
        },
    )
    db.commit()
    db.refresh(connection)
    return _serialize_connection(connection)


@router.patch("/connections/{connection_id}", response_model=ConnectionResponse)
def update_connection(
    connection_id: int,
    payload: ConnectionUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> ConnectionResponse:
    connection = _get_clinic_connection_or_404(
        db, clinic_id=current_user.clinic_id, connection_id=connection_id
    )
    if payload.display_name is not None:
        connection.display_name = payload.display_name.strip()
    if payload.status is not None:
        connection.status = payload.status
    if payload.system_of_record_policy is not None:
        connection.system_of_record_policy = payload.system_of_record_policy
    if payload.conflict_policy is not None:
        connection.conflict_policy = payload.conflict_policy
    if payload.config is not None:
        connection.config_json = payload.config

    record_audit_event(
        db,
        actor_id=current_user.id,
        clinic_id=current_user.clinic_id,
        action="connector.connection.updated",
        entity_type="connector_connection",
        entity_id=connection.id,
        metadata={
            "status": connection.status,
            "conflict_policy": connection.conflict_policy,
            "system_of_record_policy": connection.system_of_record_policy,
        },
    )
    db.commit()
    db.refresh(connection)
    return _serialize_connection(connection)


@router.post("/connections/{connection_id}/test")
def test_connection_endpoint(
    connection_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> dict[str, Any]:
    connection = _get_clinic_connection_or_404(
        db, clinic_id=current_user.clinic_id, connection_id=connection_id
    )
    result = test_connector_connection(
        db, clinic_id=current_user.clinic_id, actor_id=current_user.id, connection=connection
    )
    return {
        "connection_id": connection.id,
        "provider": connection.provider,
        "connection_status": connection.status,
        "test_result": result.to_dict(),
    }


@router.get("/connections/{connection_id}/records", response_model=list[ExternalRecordResponse])
def list_connection_external_records(
    connection_id: int,
    entity_type: Literal["patient", "appointment"] | None = Query(default=None),
    reconciliation_status: Literal["reconciled", "conflict", "error"] | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> list[ExternalRecordResponse]:
    _get_clinic_connection_or_404(db, clinic_id=current_user.clinic_id, connection_id=connection_id)
    query = db.query(ExternalRecord).filter(
        ExternalRecord.clinic_id == current_user.clinic_id,
        ExternalRecord.connection_id == connection_id,
    )
    if entity_type is not None:
        query = query.filter(ExternalRecord.entity_type == entity_type)
    if reconciliation_status is not None:
        query = query.filter(ExternalRecord.reconciliation_status == reconciliation_status)

    rows = query.order_by(ExternalRecord.id.asc()).all()
    return [
        ExternalRecordResponse(
            id=r.id,
            connection_id=r.connection_id,
            source_system=r.source_system,
            entity_type=r.entity_type,
            internal_id=r.internal_id,
            external_id=r.external_id,
            source_clinic_id=r.source_clinic_id,
            source_version=r.source_version,
            mapping_version=r.mapping_version,
            reconciliation_status=r.reconciliation_status,
            conflict_details=r.conflict_details_json,
            last_synced_at=r.last_synced_at,
        )
        for r in rows
    ]


@router.post("/sync/jobs", response_model=SyncJobResponse, status_code=status.HTTP_201_CREATED)
def trigger_sync_job(
    payload: SyncJobCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> SyncJobResponse:
    connection = _get_clinic_connection_or_404(
        db, clinic_id=current_user.clinic_id, connection_id=payload.connection_id
    )
    effective_key = (idempotency_key or payload.job_key or "").strip() or None
    job, replayed = run_connector_sync(
        db,
        clinic_id=current_user.clinic_id,
        actor_id=current_user.id,
        connection=connection,
        entity_types=list(payload.entity_types),
        job_key=effective_key,
    )
    return _serialize_job(job, replayed=replayed)


@router.get("/sync/jobs", response_model=list[SyncJobResponse])
def list_sync_jobs(
    connection_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> list[SyncJobResponse]:
    query = db.query(ConnectorSyncJob).filter(ConnectorSyncJob.clinic_id == current_user.clinic_id)
    if connection_id is not None:
        query = query.filter(ConnectorSyncJob.connection_id == connection_id)
    rows = query.order_by(ConnectorSyncJob.id.desc()).limit(limit).all()
    return [_serialize_job(row) for row in rows]


@router.get("/sync/jobs/{job_id}", response_model=SyncJobResponse)
def get_sync_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> SyncJobResponse:
    job = (
        db.query(ConnectorSyncJob)
        .filter(
            ConnectorSyncJob.clinic_id == current_user.clinic_id,
            ConnectorSyncJob.id == job_id,
        )
        .first()
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sync job not found")
    return _serialize_job(job)
