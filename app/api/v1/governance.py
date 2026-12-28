"""Clinic-scoped M3/M4 governance, policy, approval, and intelligence API routes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import verify_active_clinic_admin
from app.core.config import external_ai_egress_enabled, get_app_environment
from app.core.database import get_db
from app.models.connectors import ConnectorConnection
from app.models.governance import ApprovalRequest, WorkflowRun
from app.models.models import User
from app.services.governance import (
    create_approval_request,
    decide_approval_request,
    list_operational_exceptions,
    start_workflow_run,
    verify_workflow_action,
)
from app.services.policy_engine import evaluate_policy

from app.services.outbox_worker import (
    get_outbox_metrics,
    list_dead_letter_outbox_events,
    replay_all_dead_letter_outbox_events,
    replay_dead_letter_outbox_event,
)

router = APIRouter(prefix="/api/v1", tags=["Governance & Intelligence"])


class PolicyEvalRequest(BaseModel):
    action_type: str = Field(min_length=2, max_length=80)
    autonomy_tier: Literal["L0", "L1", "L2", "L3", "L4"] = "L2"
    patient_consent_verified: bool = True
    tenant_egress_allowed: bool = False
    requires_approval_actions: list[str] = Field(default_factory=list)


class ApprovalCreateRequest(BaseModel):
    action_type: str = Field(min_length=2, max_length=80)
    target_entity_type: str = Field(min_length=2, max_length=48)
    target_entity_id: str = Field(min_length=1, max_length=120)
    idempotency_key: str = Field(min_length=3, max_length=120)
    rationale: str | None = Field(default=None, max_length=1000)
    ttl_hours: int = Field(default=24, ge=1, le=168)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    decision_note: str | None = Field(default=None, max_length=1000)


class ApprovalResponse(BaseModel):
    id: int
    clinic_id: int
    action_type: str
    risk_level: str
    target_entity_type: str
    target_entity_id: str
    idempotency_key: str
    requested_by_user_id: int | None
    decided_by_user_id: int | None
    status: str
    rationale: str | None
    decision_note: str | None
    expires_at: datetime
    decided_at: datetime | None
    replayed: bool = False


class WorkflowRunRequest(BaseModel):
    workflow_key: str = Field(min_length=2, max_length=80)
    idempotency_key: str = Field(min_length=3, max_length=120)
    autonomy_tier: Literal["L0", "L1", "L2", "L3", "L4"] = "L3"
    approval_request_id: int | None = None
    connection_id: int | None = None
    tenant_egress_allowed: bool = False
    async_execution: bool = False
    input_payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunResponse(BaseModel):
    id: int
    clinic_id: int
    workflow_key: str
    idempotency_key: str
    approval_request_id: int | None
    status: str
    autonomy_tier: str
    output: dict[str, Any]
    error_code: str | None
    error_message: str | None
    replayed: bool = False


class VerifyActionRequest(BaseModel):
    connection_id: int | None = None
    entity_type: str = Field(min_length=2, max_length=48)
    external_id: str = Field(min_length=1, max_length=160)
    expected_status: str = Field(min_length=1, max_length=48)


def _serialize_approval(req: ApprovalRequest, *, replayed: bool = False) -> ApprovalResponse:
    return ApprovalResponse(
        id=req.id,
        clinic_id=req.clinic_id,
        action_type=req.action_type,
        risk_level=req.risk_level,
        target_entity_type=req.target_entity_type,
        target_entity_id=req.target_entity_id,
        idempotency_key=req.idempotency_key,
        requested_by_user_id=req.requested_by_user_id,
        decided_by_user_id=req.decided_by_user_id,
        status=req.status,
        rationale=req.rationale,
        decision_note=req.decision_note,
        expires_at=req.expires_at,
        decided_at=req.decided_at,
        replayed=replayed,
    )


def _serialize_run(run: WorkflowRun, *, replayed: bool = False) -> WorkflowRunResponse:
    return WorkflowRunResponse(
        id=run.id,
        clinic_id=run.clinic_id,
        workflow_key=run.workflow_key,
        idempotency_key=run.idempotency_key,
        approval_request_id=run.approval_request_id,
        status=run.status,
        autonomy_tier=run.autonomy_tier,
        output=run.output_json or {},
        error_code=run.error_code,
        error_message=run.error_message,
        replayed=replayed,
    )


@router.post("/policies/evaluate")
def evaluate_policy_endpoint(
    payload: PolicyEvalRequest,
    current_user: User = Depends(verify_active_clinic_admin),
) -> dict[str, Any]:
    decision = evaluate_policy(
        action_type=payload.action_type,
        autonomy_tier=payload.autonomy_tier,
        environment=get_app_environment(),
        patient_consent_verified=payload.patient_consent_verified,
        external_egress_allowed=external_ai_egress_enabled() and payload.tenant_egress_allowed,
        requires_approval_actions=payload.requires_approval_actions,
    )
    return {"clinic_id": current_user.clinic_id, "decision": decision.to_dict()}


@router.get("/intelligence/exceptions")
def get_exceptions_endpoint(
    stale_after_hours: int = Query(default=24, ge=1, le=720),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> dict[str, Any]:
    items = list_operational_exceptions(
        db, clinic_id=current_user.clinic_id, stale_after_hours=stale_after_hours
    )
    return {"clinic_id": current_user.clinic_id, "count": len(items), "exceptions": items}


@router.get("/approvals", response_model=list[ApprovalResponse])
def list_approvals_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> list[ApprovalResponse]:
    rows = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.clinic_id == current_user.clinic_id)
        .order_by(ApprovalRequest.id.desc())
        .all()
    )
    return [_serialize_approval(r) for r in rows]


@router.post("/approvals", response_model=ApprovalResponse, status_code=status.HTTP_201_CREATED)
def create_approval_endpoint(
    payload: ApprovalCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> ApprovalResponse:
    req, replayed = create_approval_request(
        db,
        clinic_id=current_user.clinic_id,
        requested_by_user_id=current_user.id,
        action_type=payload.action_type,
        target_entity_type=payload.target_entity_type,
        target_entity_id=payload.target_entity_id,
        idempotency_key=(idempotency_key or payload.idempotency_key).strip(),
        rationale=payload.rationale,
        ttl_hours=payload.ttl_hours,
    )
    return _serialize_approval(req, replayed=replayed)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalResponse)
def decide_approval_endpoint(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> ApprovalResponse:
    approval = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.clinic_id == current_user.clinic_id,
            ApprovalRequest.id == approval_id,
        )
        .first()
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    try:
        updated = decide_approval_request(
            db,
            clinic_id=current_user.clinic_id,
            approval=approval,
            decided_by_user_id=current_user.id,
            decision=payload.decision,
            decision_note=payload.decision_note,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _serialize_approval(updated)


@router.post("/workflows/runs", response_model=WorkflowRunResponse, status_code=status.HTTP_201_CREATED)
def create_workflow_run_endpoint(
    payload: WorkflowRunRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> WorkflowRunResponse:
    connector_healthy = True
    if payload.connection_id is not None:
        conn = (
            db.query(ConnectorConnection)
            .filter(
                ConnectorConnection.clinic_id == current_user.clinic_id,
                ConnectorConnection.id == payload.connection_id,
            )
            .first()
        )
        if conn is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Connection not found")
        connector_healthy = conn.status == "active"

    run, replayed = start_workflow_run(
        db,
        clinic_id=current_user.clinic_id,
        actor_id=current_user.id,
        workflow_key=payload.workflow_key,
        idempotency_key=(idempotency_key or payload.idempotency_key).strip(),
        autonomy_tier=payload.autonomy_tier,
        approval_request_id=payload.approval_request_id,
        input_payload=payload.input_payload,
        environment=get_app_environment(),
        external_egress_allowed=external_ai_egress_enabled() and payload.tenant_egress_allowed,
        connector_healthy=connector_healthy,
        async_execution=payload.async_execution,
    )
    return _serialize_run(run, replayed=replayed)


@router.post("/actions/{run_id}/verify")
def verify_action_endpoint(
    run_id: int,
    payload: VerifyActionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
) -> dict[str, Any]:
    run = (
        db.query(WorkflowRun)
        .filter(
            WorkflowRun.clinic_id == current_user.clinic_id,
            WorkflowRun.id == run_id,
        )
        .first()
    )
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")
    rec = verify_workflow_action(
        db,
        clinic_id=current_user.clinic_id,
        actor_id=current_user.id,
        workflow_run=run,
        connection_id=payload.connection_id,
        entity_type=payload.entity_type,
        external_id=payload.external_id,
        expected_status=payload.expected_status,
    )
    return {
        "id": rec.id,
        "workflow_run_id": rec.workflow_run_id,
        "entity_type": rec.entity_type,
        "external_id": rec.external_id,
        "expected_status": rec.expected_status,
        "observed_status": rec.observed_status,
        "verified": rec.verified,
        "details": rec.details_json,
    }


class OutboxDeadLetterResponse(BaseModel):
    id: int
    event_id: str
    event_type: str
    aggregate_type: str
    aggregate_id: str
    status: str
    attempts: int
    last_error: str | None = None
    created_at: str | None = None
    processed_at: str | None = None


def _serialize_outbox_event(event) -> OutboxDeadLetterResponse:
    return OutboxDeadLetterResponse(
        id=event.id,
        event_id=event.event_id,
        event_type=event.event_type,
        aggregate_type=event.aggregate_type,
        aggregate_id=str(event.aggregate_id),
        status=event.status,
        attempts=event.attempts,
        last_error=event.last_error,
        created_at=event.created_at.isoformat() if event.created_at else None,
        processed_at=event.processed_at.isoformat() if event.processed_at else None,
    )


@router.get("/governance/outbox/dead-letters", response_model=list[OutboxDeadLetterResponse])
def list_outbox_dead_letters_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
):
    events = list_dead_letter_outbox_events(
        db,
        clinic_id=current_user.clinic_id,
        limit=limit,
        offset=offset,
    )
    return [_serialize_outbox_event(ev) for ev in events]


class OutboxBulkReplayRequest(BaseModel):
    event_type: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=50, ge=1, le=200)


class OutboxBulkReplayResponse(BaseModel):
    replayed_count: int
    event_ids: list[str]


@router.post(
    "/governance/outbox/dead-letters/replay-all",
    response_model=OutboxBulkReplayResponse,
)
def replay_all_outbox_dead_letters_endpoint(
    payload: OutboxBulkReplayRequest | None = Body(default=None),
    event_type: str | None = Query(default=None, max_length=120),
    limit: int | None = Query(default=None, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
):
    resolved_event_type = (
        payload.event_type
        if payload is not None and "event_type" in payload.model_fields_set
        else event_type
    )
    resolved_limit = (
        payload.limit
        if payload is not None and "limit" in payload.model_fields_set
        else (limit if limit is not None else 50)
    )
    events = replay_all_dead_letter_outbox_events(
        db,
        clinic_id=current_user.clinic_id,
        actor_id=current_user.id,
        event_type=resolved_event_type,
        limit=resolved_limit,
    )
    return OutboxBulkReplayResponse(
        replayed_count=len(events),
        event_ids=[ev.event_id for ev in events],
    )


@router.post("/governance/outbox/{event_id}/replay", response_model=OutboxDeadLetterResponse)
def replay_outbox_dead_letter_endpoint(
    event_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
):
    try:
        event = replay_dead_letter_outbox_event(
            db,
            clinic_id=current_user.clinic_id,
            actor_id=current_user.id,
            event_id=event_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Outbox event not found for clinic.",
        )
    return _serialize_outbox_event(event)


class OutboxMetricsResponse(BaseModel):
    pending_count: int
    due_pending_count: int
    processing_count: int
    published_count: int
    failed_count: int
    dead_letter_count: int
    total_count: int
    oldest_pending_age_seconds: float | None = None


@router.get("/governance/outbox/metrics", response_model=OutboxMetricsResponse)
def get_outbox_metrics_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_admin),
):
    return OutboxMetricsResponse(**get_outbox_metrics(db, clinic_id=current_user.clinic_id))
