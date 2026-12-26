"""Clinic-scoped Connector Gateway synchronization and reconciliation service (M2)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.connectors.base import (
    CanonicalAppointment,
    CanonicalPatient,
    ConnectionTestResult,
    ConnectorError,
)
from app.connectors.registry import get_connector
from app.models.connectors import (
    ConnectorConnection,
    ConnectorSyncJob,
    ExternalRecord,
)
from app.models.models import Appointment, Patient
from app.services.audit_log import record_audit_event
from app.services.outbox import enqueue_outbox_event


SUPPORTED_SYNC_ENTITIES: tuple[str, ...] = ("patient", "appointment")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _canonical_sha256(fields: dict[str, Any]) -> str:
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _patient_canonical_fields(rec: CanonicalPatient) -> dict[str, Any]:
    return {
        "name": rec.name.strip(),
        "age": int(rec.age),
        "gender": rec.gender.strip(),
        "phone": rec.phone.strip(),
        "medical_history": rec.medical_history,
    }


def _patient_local_fields(row: Patient) -> dict[str, Any]:
    return {
        "name": (row.name or "").strip(),
        "age": int(row.age),
        "gender": (row.gender or "").strip(),
        "phone": (row.phone or "").strip(),
        "medical_history": row.medical_history,
    }


def _appointment_canonical_fields(rec: CanonicalAppointment) -> dict[str, Any]:
    return {
        "doctor_name": rec.doctor_name.strip(),
        "appointment_time": rec.appointment_time.replace(microsecond=0).isoformat(),
        "status": rec.status.strip(),
        "notes": rec.notes,
    }


def _appointment_local_fields(row: Appointment) -> dict[str, Any]:
    return {
        "doctor_name": (row.doctor_name or "").strip(),
        "appointment_time": row.appointment_time.replace(microsecond=0).isoformat(),
        "status": (row.status or "").strip(),
        "notes": row.notes,
    }


def _diff_field_names(local_fields: dict[str, Any], incoming_fields: dict[str, Any]) -> list[str]:
    return sorted(
        key for key in incoming_fields if local_fields.get(key) != incoming_fields.get(key)
    )


def test_connector_connection(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int | None,
    connection: ConnectorConnection,
) -> ConnectionTestResult:
    """Execute adapter health check and persist visible connection status."""
    connector = get_connector(connection.provider)
    result = connector.test_connection(
        auth_ref=connection.auth_ref,
        source_clinic_id=connection.source_clinic_id,
        config=connection.config_json or {},
    )
    now = _utc_now()
    connection.last_tested_at = now
    if result.ok:
        if connection.status != "revoked":
            connection.status = "active"
        connection.last_error = None
    else:
        if connection.status != "revoked":
            connection.status = "error"
        connection.last_error = f"{result.error_code or 'ERROR'}: {result.message}"

    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="connector.connection.tested",
        entity_type="connector_connection",
        entity_id=connection.id,
        metadata={
            "provider": connection.provider,
            "ok": result.ok,
            "error_code": result.error_code,
            "latency_ms": result.latency_ms,
        },
    )
    db.commit()
    db.refresh(connection)
    return result


def _reconcile_patient(
    db: Session,
    *,
    clinic_id: int,
    connection: ConnectorConnection,
    mapping_version: str,
    incoming: CanonicalPatient,
    now: datetime,
) -> tuple[str, ExternalRecord]:
    incoming_fields = _patient_canonical_fields(incoming)
    incoming_hash = _canonical_sha256(incoming_fields)

    ext_rec = (
        db.query(ExternalRecord)
        .filter(
            ExternalRecord.clinic_id == clinic_id,
            ExternalRecord.connection_id == connection.id,
            ExternalRecord.entity_type == "patient",
            ExternalRecord.external_id == incoming.external_id,
        )
        .first()
    )

    if ext_rec is None:
        existing_patient = (
            db.query(Patient)
            .filter(
                Patient.clinic_id == clinic_id,
                Patient.phone == incoming_fields["phone"],
            )
            .first()
        )
        if existing_patient is None:
            patient = Patient(
                clinic_id=clinic_id,
                name=incoming_fields["name"],
                age=incoming_fields["age"],
                gender=incoming_fields["gender"],
                phone=incoming_fields["phone"],
                medical_history=incoming_fields["medical_history"],
            )
            db.add(patient)
            db.flush()
            ext_rec = ExternalRecord(
                clinic_id=clinic_id,
                connection_id=connection.id,
                source_system=connection.provider,
                entity_type="patient",
                internal_id=patient.id,
                external_id=incoming.external_id,
                source_clinic_id=incoming.source_clinic_id,
                source_version=incoming.source_version,
                mapping_version=mapping_version,
                payload_sha256=incoming_hash,
                reconciliation_status="reconciled",
                conflict_details_json=None,
                last_synced_at=now,
            )
            db.add(ext_rec)
            db.flush()
            return "created", ext_rec

        # Existing local patient matched by clinic phone: respect conflict policy.
        local_fields = _patient_local_fields(existing_patient)
        changed_fields = _diff_field_names(local_fields, incoming_fields)
        if changed_fields and connection.conflict_policy == "manual_review":
            ext_rec = ExternalRecord(
                clinic_id=clinic_id,
                connection_id=connection.id,
                source_system=connection.provider,
                entity_type="patient",
                internal_id=existing_patient.id,
                external_id=incoming.external_id,
                source_clinic_id=incoming.source_clinic_id,
                source_version=incoming.source_version,
                mapping_version=mapping_version,
                payload_sha256=_canonical_sha256(local_fields),
                reconciliation_status="conflict",
                conflict_details_json={
                    "reason": "matched_existing_local_record",
                    "changed_fields": changed_fields,
                    "policy": connection.conflict_policy,
                    "detected_at": now.isoformat(),
                },
                last_synced_at=now,
            )
            db.add(ext_rec)
            db.flush()
            return "conflict", ext_rec

        if changed_fields and connection.conflict_policy == "source_wins":
            existing_patient.name = incoming_fields["name"]
            existing_patient.age = incoming_fields["age"]
            existing_patient.gender = incoming_fields["gender"]
            existing_patient.medical_history = incoming_fields["medical_history"]
            outcome = "updated"
            stored_hash = incoming_hash
        else:
            outcome = "unchanged"
            stored_hash = _canonical_sha256(local_fields)

        ext_rec = ExternalRecord(
            clinic_id=clinic_id,
            connection_id=connection.id,
            source_system=connection.provider,
            entity_type="patient",
            internal_id=existing_patient.id,
            external_id=incoming.external_id,
            source_clinic_id=incoming.source_clinic_id,
            source_version=incoming.source_version,
            mapping_version=mapping_version,
            payload_sha256=stored_hash,
            reconciliation_status="reconciled",
            conflict_details_json=None,
            last_synced_at=now,
        )
        db.add(ext_rec)
        db.flush()
        return outcome, ext_rec

    patient = (
        db.query(Patient)
        .filter(Patient.clinic_id == clinic_id, Patient.id == ext_rec.internal_id)
        .first()
    )
    if patient is None:
        ext_rec.reconciliation_status = "error"
        ext_rec.conflict_details_json = {
            "reason": "missing_internal_patient",
            "detected_at": now.isoformat(),
        }
        ext_rec.last_synced_at = now
        return "error", ext_rec

    local_fields = _patient_local_fields(patient)
    local_hash = _canonical_sha256(local_fields)
    local_drifted = local_hash != ext_rec.payload_sha256

    if incoming_hash == local_hash:
        ext_rec.source_version = incoming.source_version
        ext_rec.mapping_version = mapping_version
        ext_rec.payload_sha256 = incoming_hash
        ext_rec.reconciliation_status = "reconciled"
        ext_rec.conflict_details_json = None
        ext_rec.last_synced_at = now
        return "unchanged", ext_rec

    if local_drifted and connection.conflict_policy == "manual_review":
        ext_rec.reconciliation_status = "conflict"
        ext_rec.conflict_details_json = {
            "reason": "local_modification_detected",
            "changed_fields": _diff_field_names(local_fields, incoming_fields),
            "policy": connection.conflict_policy,
            "incoming_source_version": incoming.source_version,
            "detected_at": now.isoformat(),
        }
        ext_rec.last_synced_at = now
        return "conflict", ext_rec

    if local_drifted and connection.conflict_policy == "local_wins":
        ext_rec.source_version = incoming.source_version
        ext_rec.mapping_version = mapping_version
        ext_rec.payload_sha256 = local_hash
        ext_rec.reconciliation_status = "reconciled"
        ext_rec.conflict_details_json = None
        ext_rec.last_synced_at = now
        return "unchanged", ext_rec

    patient.name = incoming_fields["name"]
    patient.age = incoming_fields["age"]
    patient.gender = incoming_fields["gender"]
    patient.phone = incoming_fields["phone"]
    patient.medical_history = incoming_fields["medical_history"]
    ext_rec.source_version = incoming.source_version
    ext_rec.mapping_version = mapping_version
    ext_rec.payload_sha256 = incoming_hash
    ext_rec.reconciliation_status = "reconciled"
    ext_rec.conflict_details_json = None
    ext_rec.last_synced_at = now
    db.flush()
    return "updated", ext_rec


def _reconcile_appointment(
    db: Session,
    *,
    clinic_id: int,
    connection: ConnectorConnection,
    mapping_version: str,
    incoming: CanonicalAppointment,
    now: datetime,
) -> tuple[str, ExternalRecord | None]:
    patient_link = (
        db.query(ExternalRecord)
        .filter(
            ExternalRecord.clinic_id == clinic_id,
            ExternalRecord.connection_id == connection.id,
            ExternalRecord.entity_type == "patient",
            ExternalRecord.external_id == incoming.patient_external_id,
        )
        .first()
    )
    if patient_link is None:
        return "error", None

    incoming_fields = _appointment_canonical_fields(incoming)
    incoming_hash = _canonical_sha256(incoming_fields)

    ext_rec = (
        db.query(ExternalRecord)
        .filter(
            ExternalRecord.clinic_id == clinic_id,
            ExternalRecord.connection_id == connection.id,
            ExternalRecord.entity_type == "appointment",
            ExternalRecord.external_id == incoming.external_id,
        )
        .first()
    )

    if ext_rec is None:
        appt = Appointment(
            clinic_id=clinic_id,
            patient_id=patient_link.internal_id,
            doctor_name=incoming_fields["doctor_name"],
            appointment_time=incoming.appointment_time.replace(microsecond=0),
            status=incoming_fields["status"],
            notes=incoming_fields["notes"],
        )
        db.add(appt)
        db.flush()
        ext_rec = ExternalRecord(
            clinic_id=clinic_id,
            connection_id=connection.id,
            source_system=connection.provider,
            entity_type="appointment",
            internal_id=appt.id,
            external_id=incoming.external_id,
            source_clinic_id=incoming.source_clinic_id,
            source_version=incoming.source_version,
            mapping_version=mapping_version,
            payload_sha256=incoming_hash,
            reconciliation_status="reconciled",
            conflict_details_json=None,
            last_synced_at=now,
        )
        db.add(ext_rec)
        db.flush()
        return "created", ext_rec

    appt = (
        db.query(Appointment)
        .filter(Appointment.clinic_id == clinic_id, Appointment.id == ext_rec.internal_id)
        .first()
    )
    if appt is None:
        ext_rec.reconciliation_status = "error"
        ext_rec.conflict_details_json = {
            "reason": "missing_internal_appointment",
            "detected_at": now.isoformat(),
        }
        ext_rec.last_synced_at = now
        return "error", ext_rec

    local_fields = _appointment_local_fields(appt)
    local_hash = _canonical_sha256(local_fields)
    local_drifted = local_hash != ext_rec.payload_sha256

    if incoming_hash == local_hash:
        ext_rec.source_version = incoming.source_version
        ext_rec.mapping_version = mapping_version
        ext_rec.payload_sha256 = incoming_hash
        ext_rec.reconciliation_status = "reconciled"
        ext_rec.conflict_details_json = None
        ext_rec.last_synced_at = now
        return "unchanged", ext_rec

    if local_drifted and connection.conflict_policy == "manual_review":
        ext_rec.reconciliation_status = "conflict"
        ext_rec.conflict_details_json = {
            "reason": "local_modification_detected",
            "changed_fields": _diff_field_names(local_fields, incoming_fields),
            "policy": connection.conflict_policy,
            "incoming_source_version": incoming.source_version,
            "detected_at": now.isoformat(),
        }
        ext_rec.last_synced_at = now
        return "conflict", ext_rec

    if local_drifted and connection.conflict_policy == "local_wins":
        ext_rec.source_version = incoming.source_version
        ext_rec.mapping_version = mapping_version
        ext_rec.payload_sha256 = local_hash
        ext_rec.reconciliation_status = "reconciled"
        ext_rec.conflict_details_json = None
        ext_rec.last_synced_at = now
        return "unchanged", ext_rec

    appt.patient_id = patient_link.internal_id
    appt.doctor_name = incoming_fields["doctor_name"]
    appt.appointment_time = incoming.appointment_time.replace(microsecond=0)
    appt.status = incoming_fields["status"]
    appt.notes = incoming_fields["notes"]
    ext_rec.source_version = incoming.source_version
    ext_rec.mapping_version = mapping_version
    ext_rec.payload_sha256 = incoming_hash
    ext_rec.reconciliation_status = "reconciled"
    ext_rec.conflict_details_json = None
    ext_rec.last_synced_at = now
    db.flush()
    return "updated", ext_rec


def run_connector_sync(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int | None,
    connection: ConnectorConnection,
    entity_types: list[str] | None = None,
    job_key: str | None = None,
) -> tuple[ConnectorSyncJob, bool]:
    """Execute a repeatable, idempotent sync job with visible failure & conflict tracking.

    Returns ``(job, replayed)`` where ``replayed`` is ``True`` if an existing job
    matched ``job_key`` for this clinic.
    """
    normalized_key = (job_key or f"sync-{uuid.uuid4().hex}").strip()
    existing_job = (
        db.query(ConnectorSyncJob)
        .filter(
            ConnectorSyncJob.clinic_id == clinic_id,
            ConnectorSyncJob.job_key == normalized_key,
        )
        .first()
    )
    if existing_job is not None:
        return existing_job, True

    requested_entities = entity_types or list(SUPPORTED_SYNC_ENTITIES)
    ordered_entities = [e for e in SUPPORTED_SYNC_ENTITIES if e in requested_entities]
    if not ordered_entities:
        raise ValueError(f"entity_types must include at least one of {SUPPORTED_SYNC_ENTITIES}")

    now = _utc_now()
    job = ConnectorSyncJob(
        clinic_id=clinic_id,
        connection_id=connection.id,
        job_key=normalized_key,
        entity_types_json=ordered_entities,
        status="running",
        started_at=now,
        summary_json={},
    )
    db.add(job)
    db.flush()

    if connection.status in {"paused", "revoked"}:
        job.status = "failed"
        job.error_count = 1
        job.error_code = "CONNECTION_INACTIVE"
        job.error_message = f"Connection is {connection.status} and cannot synchronize."
        job.finished_at = _utc_now()
        job.summary_json = {"entities": ordered_entities, "retriable": False}
        record_audit_event(
            db,
            actor_id=actor_id,
            clinic_id=clinic_id,
            action="connector.sync.failed",
            entity_type="connector_sync_job",
            entity_id=job.id,
            metadata={"connection_id": connection.id, "error_code": job.error_code},
        )
        db.commit()
        db.refresh(job)
        return job, False

    connector = get_connector(connection.provider)
    manifest = connector.manifest()
    config = connection.config_json or {}

    counts = {
        "fetched": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "conflict": 0,
        "error": 0,
    }
    conflicts_meta: list[dict[str, Any]] = []
    errors_meta: list[dict[str, Any]] = []

    try:
        if "patient" in ordered_entities:
            patients = connector.fetch_patients(
                auth_ref=connection.auth_ref,
                source_clinic_id=connection.source_clinic_id,
                config=config,
            )
            counts["fetched"] += len(patients)
            for p in patients:
                outcome, ext_rec = _reconcile_patient(
                    db,
                    clinic_id=clinic_id,
                    connection=connection,
                    mapping_version=manifest.mapping_version,
                    incoming=p,
                    now=now,
                )
                counts[outcome] += 1
                if outcome == "conflict":
                    conflicts_meta.append(
                        {
                            "entity_type": "patient",
                            "external_id": p.external_id,
                            "internal_id": ext_rec.internal_id,
                            "details": ext_rec.conflict_details_json,
                        }
                    )

        if "appointment" in ordered_entities:
            appointments = connector.fetch_appointments(
                auth_ref=connection.auth_ref,
                source_clinic_id=connection.source_clinic_id,
                config=config,
            )
            counts["fetched"] += len(appointments)
            for appt in appointments:
                outcome, ext_rec = _reconcile_appointment(
                    db,
                    clinic_id=clinic_id,
                    connection=connection,
                    mapping_version=manifest.mapping_version,
                    incoming=appt,
                    now=now,
                )
                counts[outcome] += 1
                if outcome == "conflict" and ext_rec is not None:
                    conflicts_meta.append(
                        {
                            "entity_type": "appointment",
                            "external_id": appt.external_id,
                            "internal_id": ext_rec.internal_id,
                            "details": ext_rec.conflict_details_json,
                        }
                    )
                elif outcome == "error":
                    errors_meta.append(
                        {
                            "entity_type": "appointment",
                            "external_id": appt.external_id,
                            "reason": "unresolved_patient_external_id",
                        }
                    )
    except ConnectorError as exc:
        finished = _utc_now()
        job.status = "failed"
        job.records_fetched = counts["fetched"]
        job.records_created = counts["created"]
        job.records_updated = counts["updated"]
        job.records_unchanged = counts["unchanged"]
        job.conflict_count = counts["conflict"]
        job.error_count = counts["error"] + 1
        job.error_code = exc.error_code
        job.error_message = str(exc)
        job.summary_json = {
            "provider": connection.provider,
            "mapping_version": manifest.mapping_version,
            "retriable": exc.retriable,
        }
        job.finished_at = finished
        connection.status = "error"
        connection.last_error = f"{exc.error_code}: {exc}"

        enqueue_outbox_event(
            db,
            clinic_id=clinic_id,
            event_id=f"conn-sync-fail-{clinic_id}-{job.id}-{uuid.uuid4().hex[:8]}",
            event_type="connector.sync.failed",
            aggregate_type="connector_sync_job",
            aggregate_id=job.id,
            payload={
                "connection_id": connection.id,
                "provider": connection.provider,
                "error_code": exc.error_code,
                "retriable": exc.retriable,
            },
        )
        record_audit_event(
            db,
            actor_id=actor_id,
            clinic_id=clinic_id,
            action="connector.sync.failed",
            entity_type="connector_sync_job",
            entity_id=job.id,
            metadata={
                "connection_id": connection.id,
                "provider": connection.provider,
                "error_code": exc.error_code,
                "retriable": exc.retriable,
            },
        )
        db.commit()
        db.refresh(job)
        return job, False

    finished = _utc_now()
    job.records_fetched = counts["fetched"]
    job.records_created = counts["created"]
    job.records_updated = counts["updated"]
    job.records_unchanged = counts["unchanged"]
    job.conflict_count = counts["conflict"]
    job.error_count = counts["error"]
    job.status = (
        "partial_conflict"
        if (counts["conflict"] > 0 or counts["error"] > 0)
        else "succeeded"
    )
    job.summary_json = {
        "provider": connection.provider,
        "mapping_version": manifest.mapping_version,
        "conflicts": conflicts_meta,
        "errors": errors_meta,
    }
    job.finished_at = finished

    connection.last_sync_at = finished
    connection.status = "active"
    connection.last_error = None

    enqueue_outbox_event(
        db,
        clinic_id=clinic_id,
        event_id=f"conn-sync-done-{clinic_id}-{job.id}-{uuid.uuid4().hex[:8]}",
        event_type="connector.sync.completed",
        aggregate_type="connector_sync_job",
        aggregate_id=job.id,
        payload={
            "connection_id": connection.id,
            "provider": connection.provider,
            "status": job.status,
            "records_fetched": job.records_fetched,
            "records_created": job.records_created,
            "records_updated": job.records_updated,
            "conflict_count": job.conflict_count,
            "error_count": job.error_count,
        },
    )
    if counts["conflict"] > 0:
        enqueue_outbox_event(
            db,
            clinic_id=clinic_id,
            event_id=f"conn-conflict-{clinic_id}-{job.id}-{uuid.uuid4().hex[:8]}",
            event_type="connector.conflict.detected",
            aggregate_type="connector_sync_job",
            aggregate_id=job.id,
            payload={
                "connection_id": connection.id,
                "provider": connection.provider,
                "conflict_count": counts["conflict"],
            },
        )

    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="connector.sync.completed",
        entity_type="connector_sync_job",
        entity_id=job.id,
        metadata={
            "connection_id": connection.id,
            "provider": connection.provider,
            "status": job.status,
            "records_fetched": job.records_fetched,
            "records_created": job.records_created,
            "records_updated": job.records_updated,
            "conflict_count": job.conflict_count,
            "error_count": job.error_count,
        },
    )
    db.commit()
    db.refresh(job)
    return job, False
