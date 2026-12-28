"""M3/M4 governance service: intelligence exceptions, approvals, workflows, verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.connectors.registry import get_connector
from app.models.connectors import ConnectorConnection, ExternalRecord
from app.models.governance import (
    ActionVerification,
    ApprovalRequest,
    WorkflowRun,
)
from app.models.models import Appointment
from app.services.audit_log import record_audit_event
from app.services.outbox import enqueue_outbox_event
from app.services.policy_engine import classify_action_risk, evaluate_policy


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def list_operational_exceptions(
    db: Session,
    *,
    clinic_id: int,
    stale_after_hours: int = 24,
) -> list[dict[str, Any]]:
    """Detect clinic-scoped exceptions from connector provenance and schedule state."""
    exceptions: list[dict[str, Any]] = []
    now = _utc_now()
    stale_cutoff = now - timedelta(hours=max(1, stale_after_hours))

    conflict_records = (
        db.query(ExternalRecord)
        .filter(
            ExternalRecord.clinic_id == clinic_id,
            ExternalRecord.reconciliation_status.in_(("conflict", "error")),
        )
        .order_by(ExternalRecord.id.asc())
        .all()
    )
    for rec in conflict_records:
        exceptions.append(
            {
                "exception_type": "connector_conflict",
                "severity": "high" if rec.reconciliation_status == "conflict" else "critical",
                "entity_type": rec.entity_type,
                "entity_id": str(rec.internal_id),
                "external_id": rec.external_id,
                "connection_id": rec.connection_id,
                "details": rec.conflict_details_json or {},
            }
        )

    cancelled_appts = (
        db.query(Appointment)
        .filter(
            Appointment.clinic_id == clinic_id,
            Appointment.status == "Cancelled",
        )
        .order_by(Appointment.id.asc())
        .all()
    )
    for appt in cancelled_appts:
        exceptions.append(
            {
                "exception_type": "open_chair_slot",
                "severity": "medium",
                "entity_type": "appointment",
                "entity_id": str(appt.id),
                "external_id": None,
                "connection_id": None,
                "details": {
                    "doctor_name": appt.doctor_name,
                    "appointment_time": appt.appointment_time.isoformat(),
                    "recovery_action": "recall.dispatch",
                },
            }
        )

    connections = (
        db.query(ConnectorConnection)
        .filter(ConnectorConnection.clinic_id == clinic_id)
        .order_by(ConnectorConnection.id.asc())
        .all()
    )
    for conn in connections:
        is_stale = conn.last_sync_at is None or conn.last_sync_at < stale_cutoff
        if conn.status == "error" or is_stale:
            exceptions.append(
                {
                    "exception_type": "connector_health_or_stale_sync",
                    "severity": "high" if conn.status == "error" else "medium",
                    "entity_type": "connector_connection",
                    "entity_id": str(conn.id),
                    "external_id": conn.source_clinic_id,
                    "connection_id": conn.id,
                    "details": {
                        "provider": conn.provider,
                        "status": conn.status,
                        "last_error": conn.last_error,
                        "last_sync_at": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
                    },
                }
            )

    return exceptions


def create_approval_request(
    db: Session,
    *,
    clinic_id: int,
    requested_by_user_id: int,
    action_type: str,
    target_entity_type: str,
    target_entity_id: str,
    idempotency_key: str,
    rationale: str | None = None,
    ttl_hours: int = 24,
) -> tuple[ApprovalRequest, bool]:
    existing = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.clinic_id == clinic_id,
            ApprovalRequest.idempotency_key == idempotency_key,
        )
        .first()
    )
    if existing is not None:
        return existing, True

    now = _utc_now()
    req = ApprovalRequest(
        clinic_id=clinic_id,
        action_type=action_type.strip().lower(),
        risk_level=classify_action_risk(action_type),
        target_entity_type=target_entity_type.strip(),
        target_entity_id=str(target_entity_id).strip(),
        idempotency_key=idempotency_key.strip(),
        requested_by_user_id=requested_by_user_id,
        status="pending",
        rationale=rationale,
        expires_at=now + timedelta(hours=max(1, ttl_hours)),
    )
    db.add(req)
    db.flush()
    record_audit_event(
        db,
        actor_id=requested_by_user_id,
        clinic_id=clinic_id,
        action="governance.approval.requested",
        entity_type="approval_request",
        entity_id=req.id,
        metadata={"action_type": req.action_type, "risk_level": req.risk_level},
    )
    db.commit()
    db.refresh(req)
    return req, False


def decide_approval_request(
    db: Session,
    *,
    clinic_id: int,
    approval: ApprovalRequest,
    decided_by_user_id: int,
    decision: str,
    decision_note: str | None = None,
) -> ApprovalRequest:
    """Resolve an approval request enforcing separation of duties and expiry."""
    now = _utc_now()
    if approval.status == "pending" and approval.expires_at <= now:
        approval.status = "expired"
        approval.decided_at = now
        db.commit()
        db.refresh(approval)
        raise ValueError("Approval request has expired")

    if approval.status != "pending":
        raise ValueError(f"Approval request is already {approval.status}")

    if approval.requested_by_user_id == decided_by_user_id:
        raise PermissionError("Separation of duties violated: requester cannot approve own request")

    approval.status = "approved" if decision == "approve" else "rejected"
    approval.decided_by_user_id = decided_by_user_id
    approval.decision_note = decision_note
    approval.decided_at = now

    record_audit_event(
        db,
        actor_id=decided_by_user_id,
        clinic_id=clinic_id,
        action=f"governance.approval.{approval.status}",
        entity_type="approval_request",
        entity_id=approval.id,
        metadata={"action_type": approval.action_type, "status": approval.status},
    )
    db.commit()
    db.refresh(approval)
    return approval


def start_workflow_run(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int,
    workflow_key: str,
    idempotency_key: str,
    autonomy_tier: str = "L3",
    approval_request_id: int | None = None,
    input_payload: dict[str, Any] | None = None,
    environment: str = "production",
    patient_consent_verified: bool = True,
    external_egress_allowed: bool = False,
    connector_healthy: bool = True,
    async_execution: bool = False,
) -> tuple[WorkflowRun, bool]:
    existing = (
        db.query(WorkflowRun)
        .filter(
            WorkflowRun.clinic_id == clinic_id,
            WorkflowRun.idempotency_key == idempotency_key,
        )
        .first()
    )
    if existing is not None:
        return existing, True

    policy = evaluate_policy(
        action_type=workflow_key,
        autonomy_tier=autonomy_tier,
        environment=environment,
        patient_consent_verified=patient_consent_verified,
        external_egress_allowed=external_egress_allowed,
        connector_healthy=connector_healthy,
    )

    now = _utc_now()
    run = WorkflowRun(
        clinic_id=clinic_id,
        workflow_key=workflow_key.strip().lower(),
        idempotency_key=idempotency_key.strip(),
        approval_request_id=approval_request_id,
        autonomy_tier=autonomy_tier.strip().upper(),
        input_json=input_payload or {},
        output_json={"policy": policy.to_dict()},
        status="queued",
        started_at=now,
    )
    db.add(run)
    db.flush()

    if not policy.allowed:
        run.status = "failed"
        run.error_code = "POLICY_DENIED"
        run.error_message = policy.reason
        run.finished_at = now
    elif policy.approval_required:
        approval: ApprovalRequest | None = None
        if approval_request_id is not None:
            approval = (
                db.query(ApprovalRequest)
                .filter(
                    ApprovalRequest.clinic_id == clinic_id,
                    ApprovalRequest.id == approval_request_id,
                )
                .first()
            )
        if approval is None or approval.status != "approved":
            run.status = "awaiting_approval"
            run.output_json = {
                "policy": policy.to_dict(),
                "approval_required": True,
                "approval_status": approval.status if approval else "missing",
            }
        elif async_execution:
            run.status = "queued"
            run.finished_at = None
            run.output_json = {
                "policy": policy.to_dict(),
                "approval_request_id": approval.id,
                "outcome": "queued_for_worker",
            }
        else:
            run.status = "succeeded"
            run.finished_at = now
            run.output_json = {
                "policy": policy.to_dict(),
                "approval_request_id": approval.id,
                "outcome": "executed_with_approval",
            }
    elif async_execution:
        run.status = "queued"
        run.finished_at = None
        run.output_json = {
            "policy": policy.to_dict(),
            "outcome": "queued_for_worker",
        }
    else:
        run.status = "succeeded"
        run.finished_at = now
        run.output_json = {
            "policy": policy.to_dict(),
            "outcome": "executed_bounded",
        }

    outbox_event_type = (
        "governance.workflow.execute"
        if run.status == "queued"
        else "governance.workflow.recorded"
    )
    enqueue_outbox_event(
        db,
        clinic_id=clinic_id,
        event_id=f"wf-run-{clinic_id}-{run.id}-{uuid.uuid4().hex[:8]}",
        event_type=outbox_event_type,
        aggregate_type="workflow_run",
        aggregate_id=run.id,
        payload={"workflow_key": run.workflow_key, "status": run.status},
    )
    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="governance.workflow.executed",
        entity_type="workflow_run",
        entity_id=run.id,
        metadata={"workflow_key": run.workflow_key, "status": run.status},
    )
    db.commit()
    db.refresh(run)
    return run, False


def verify_workflow_action(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int,
    workflow_run: WorkflowRun,
    connection_id: int | None,
    entity_type: str,
    external_id: str,
    expected_status: str,
) -> ActionVerification:
    """Read back external/source status to confirm real-world outcome after action."""
    observed_status: str | None = None
    details: dict[str, Any] = {}

    if connection_id is not None:
        conn = (
            db.query(ConnectorConnection)
            .filter(
                ConnectorConnection.clinic_id == clinic_id,
                ConnectorConnection.id == connection_id,
            )
            .first()
        )
        if conn is not None:
            connector = get_connector(conn.provider)
            snapshot = connector.read_appointment_status(
                auth_ref=conn.auth_ref,
                source_clinic_id=conn.source_clinic_id,
                external_id=external_id,
                config=conn.config_json or {},
            )
            if snapshot is not None:
                observed_status = str(snapshot.get("status") or "")
                details = snapshot
            else:
                details = {"reason": "external_record_not_found"}
        else:
            details = {"reason": "connection_not_found"}

    verified = observed_status == expected_status
    record = ActionVerification(
        clinic_id=clinic_id,
        workflow_run_id=workflow_run.id,
        connection_id=connection_id,
        entity_type=entity_type,
        external_id=external_id,
        expected_status=expected_status,
        observed_status=observed_status,
        verified=verified,
        details_json=details,
    )
    db.add(record)
    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="governance.action.verified",
        entity_type="action_verification",
        entity_id=workflow_run.id,
        metadata={"verified": verified, "expected": expected_status, "observed": observed_status},
    )
    db.commit()
    db.refresh(record)
    return record
