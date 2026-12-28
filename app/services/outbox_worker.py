"""Transactional outbox worker for asynchronous governed workflow execution.

Polls ``outbox_events`` where ``status = 'pending'`` and ``next_attempt_at <= now()``,
uses ``FOR UPDATE SKIP LOCKED`` on PostgreSQL, executes registered handlers idempotently,
and transitions events to ``published``, retryable ``pending`` (with backoff), or
``dead_letter`` once ``max_attempts`` is exhausted.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.governance import WorkflowRun
from app.models.models import OutboxEvent
from app.services.audit_log import record_audit_event

OutboxHandler = Callable[[Session, OutboxEvent], dict[str, Any] | None]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _sanitize_error(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}".strip()
    return msg[:500]


def handle_workflow_execute(db: Session, event: OutboxEvent) -> dict[str, Any]:
    """Execute a queued WorkflowRun referenced by an outbox event."""
    run_id = int(event.aggregate_id)
    run = (
        db.query(WorkflowRun)
        .filter(
            WorkflowRun.clinic_id == event.clinic_id,
            WorkflowRun.id == run_id,
        )
        .first()
    )
    if run is None:
        raise ValueError(f"WorkflowRun {run_id} not found for clinic {event.clinic_id}")

    if run.status in {"succeeded", "rejected"}:
        return {"skipped": True, "status": run.status}

    now = _utc_now()
    run.status = "running"
    if run.started_at is None:
        run.started_at = now
    db.flush()

    output = dict(run.output_json or {})
    output["worker_executed_at"] = now.isoformat()
    output["outbox_event_id"] = event.event_id
    output["outcome"] = "executed_async_worker"

    run.status = "succeeded"
    run.output_json = output
    run.error_code = None
    run.error_message = None
    run.finished_at = now
    db.flush()

    record_audit_event(
        db,
        actor_id=None,
        clinic_id=event.clinic_id,
        action="governance.workflow.worker_completed",
        entity_type="workflow_run",
        entity_id=run.id,
        metadata={"workflow_key": run.workflow_key, "event_id": event.event_id},
    )
    return {"workflow_run_id": run.id, "status": run.status}


DEFAULT_OUTBOX_HANDLERS: dict[str, OutboxHandler] = {
    "governance.workflow.execute": handle_workflow_execute,
}


def process_pending_outbox_events(
    db: Session,
    *,
    clinic_id: int | None = None,
    batch_size: int = 20,
    max_attempts: int = 3,
    base_backoff_seconds: int = 30,
    handlers: dict[str, OutboxHandler] | None = None,
) -> dict[str, int]:
    """Claim and process due pending outbox events with bounded retries and DLQ."""
    now = _utc_now()
    handler_map = dict(DEFAULT_OUTBOX_HANDLERS)
    if handlers:
        handler_map.update(handlers)

    query = db.query(OutboxEvent).filter(
        OutboxEvent.status == "pending",
        OutboxEvent.next_attempt_at <= now,
    )
    if clinic_id is not None:
        query = query.filter(OutboxEvent.clinic_id == clinic_id)

    query = query.order_by(OutboxEvent.next_attempt_at.asc(), OutboxEvent.id.asc()).limit(
        max(1, batch_size)
    )

    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    events = query.all()
    stats = {"claimed": len(events), "published": 0, "retried": 0, "dead_lettered": 0}

    for event in events:
        event.status = "processing"
        event.attempts = (event.attempts or 0) + 1
        db.flush()

        handler = handler_map.get(event.event_type)
        try:
            if handler is not None:
                handler(db, event)
            event.status = "published"
            event.processed_at = _utc_now()
            event.last_error = None
            stats["published"] += 1
        except Exception as exc:  # noqa: BLE001
            sanitized = _sanitize_error(exc)
            event.last_error = sanitized
            if event.attempts >= max_attempts:
                event.status = "dead_letter"
                event.processed_at = _utc_now()
                stats["dead_lettered"] += 1
                if event.event_type == "governance.workflow.execute":
                    _mark_workflow_run_failed(db, event, sanitized)
            else:
                backoff = base_backoff_seconds * (2 ** (event.attempts - 1))
                event.status = "pending"
                event.next_attempt_at = _utc_now() + timedelta(seconds=backoff)
                stats["retried"] += 1
        db.flush()

    db.commit()
    return stats


def _mark_workflow_run_failed(db: Session, event: OutboxEvent, error_message: str) -> None:
    try:
        run_id = int(event.aggregate_id)
    except (TypeError, ValueError):
        return
    run = (
        db.query(WorkflowRun)
        .filter(
            WorkflowRun.clinic_id == event.clinic_id,
            WorkflowRun.id == run_id,
        )
        .first()
    )
    if run is None:
        return
    run.status = "failed"
    run.error_code = "OUTBOX_DEAD_LETTER"
    run.error_message = error_message
    run.finished_at = _utc_now()
    record_audit_event(
        db,
        actor_id=None,
        clinic_id=event.clinic_id,
        action="governance.workflow.worker_failed",
        entity_type="workflow_run",
        entity_id=run.id,
        metadata={"workflow_key": run.workflow_key, "event_id": event.event_id},
    )


def list_dead_letter_outbox_events(
    db: Session,
    *,
    clinic_id: int,
    limit: int = 50,
    offset: int = 0,
) -> list[OutboxEvent]:
    """Return clinic-scoped dead-lettered outbox events ordered newest first."""
    return (
        db.query(OutboxEvent)
        .filter(
            OutboxEvent.clinic_id == clinic_id,
            OutboxEvent.status == "dead_letter",
        )
        .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def _reset_outbox_event_for_replay(
    db: Session,
    *,
    clinic_id: int,
    event: OutboxEvent,
    now: datetime,
) -> None:
    """Reset a dead-lettered outbox event (and linked failed WorkflowRun) for replay."""
    event.status = "pending"
    event.attempts = 0
    event.last_error = None
    event.processed_at = None
    event.next_attempt_at = now

    if event.event_type == "governance.workflow.execute" and event.aggregate_type == "workflow_run":
        try:
            run_id = int(event.aggregate_id)
        except (TypeError, ValueError):
            run_id = None
        if run_id is not None:
            run = (
                db.query(WorkflowRun)
                .filter(WorkflowRun.clinic_id == clinic_id, WorkflowRun.id == run_id)
                .first()
            )
            if run is not None and run.status == "failed":
                run.status = "queued"
                run.error_code = None
                run.error_message = None
                run.finished_at = None


def replay_dead_letter_outbox_event(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int,
    event_id: str,
) -> OutboxEvent | None:
    """Re-queue a clinic-scoped dead-lettered outbox event and record an audit trail."""
    event = (
        db.query(OutboxEvent)
        .filter(
            OutboxEvent.clinic_id == clinic_id,
            OutboxEvent.event_id == event_id,
        )
        .first()
    )
    if event is None:
        return None
    if event.status != "dead_letter":
        raise ValueError(
            f"Outbox event {event_id} cannot be replayed from status '{event.status}'."
        )

    _reset_outbox_event_for_replay(db, clinic_id=clinic_id, event=event, now=_utc_now())

    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="governance.outbox.replayed",
        entity_type="outbox_event",
        entity_id=event.id,
        metadata={"event_id": event.event_id, "event_type": event.event_type},
    )
    db.commit()
    db.refresh(event)
    return event


def replay_all_dead_letter_outbox_events(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int,
    event_type: str | None = None,
    limit: int = 50,
) -> list[OutboxEvent]:
    """Atomically re-queue clinic-scoped dead-lettered outbox events oldest first."""
    if limit <= 0:
        return []

    query = db.query(OutboxEvent).filter(
        OutboxEvent.clinic_id == clinic_id,
        OutboxEvent.status == "dead_letter",
    )
    if event_type is not None:
        query = query.filter(OutboxEvent.event_type == event_type)

    query = query.order_by(OutboxEvent.created_at.asc(), OutboxEvent.id.asc()).limit(limit)

    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        query = query.with_for_update(skip_locked=True)

    events = query.all()
    if not events:
        return []

    now = _utc_now()
    for event in events:
        _reset_outbox_event_for_replay(db, clinic_id=clinic_id, event=event, now=now)

    record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action="governance.outbox.bulk_replayed",
        entity_type="outbox_event",
        entity_id=None,
        metadata={
            "replayed_count": len(events),
            "event_ids": [event.event_id for event in events],
            "event_type": event_type,
        },
    )
    db.commit()
    for event in events:
        db.refresh(event)
    return events


def get_outbox_metrics(db: Session, *, clinic_id: int) -> dict[str, int | float | None]:
    """Return clinic-scoped outbox queue depth and oldest pending event lag."""
    now = _utc_now()
    rows = (
        db.query(OutboxEvent.status, OutboxEvent.created_at, OutboxEvent.next_attempt_at)
        .filter(OutboxEvent.clinic_id == clinic_id)
        .all()
    )

    counts = {
        "pending_count": 0,
        "due_pending_count": 0,
        "processing_count": 0,
        "published_count": 0,
        "failed_count": 0,
        "dead_letter_count": 0,
        "total_count": len(rows),
    }
    oldest_pending_created = None

    for status_val, created_at, next_attempt_at in rows:
        key = f"{status_val}_count"
        if key in counts:
            counts[key] += 1
        if status_val == "pending":
            if next_attempt_at is not None:
                due_ts = next_attempt_at.replace(tzinfo=None)
                if due_ts <= now.replace(tzinfo=None):
                    counts["due_pending_count"] += 1
            if created_at is not None:
                created_naive = created_at.replace(tzinfo=None)
                if oldest_pending_created is None or created_naive < oldest_pending_created:
                    oldest_pending_created = created_naive

    oldest_age_seconds: float | None = None
    if oldest_pending_created is not None:
        delta = (now.replace(tzinfo=None) - oldest_pending_created).total_seconds()
        oldest_age_seconds = round(max(0.0, delta), 2)

    return {
        **counts,
        "oldest_pending_age_seconds": oldest_age_seconds,
    }
