"""Transactional outbox helper for reliable, PHI-safe async side effects.

Usage alongside ``app.services.idempotency``:
    1. Reserve an idempotency key for the incoming request.
    2. Mutate domain rows (e.g., billing ledger, treatment plan, claim draft).
    3. Call ``enqueue_outbox_event(db, ...)`` inside the *same* DB transaction.
       This helper validates metadata and calls ``db.flush()`` only — it never
       calls ``db.commit()`` so domain state and outbox state commit or roll back atomically.
    4. Commit the caller's transaction.
    5. A separate background worker polls ``outbox_events`` where
       ``status = 'pending' AND available_at <= now()`` using ``FOR UPDATE SKIP LOCKED``
       on PostgreSQL, delivers idempotently using ``idempotency_key``, and marks
       ``published`` (setting ``published_at``) or increments ``attempts`` / marks ``failed``.
"""
from datetime import datetime, timezone
import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.models import OutboxEvent

OUTBOX_VALID_STATUSES = frozenset({"pending", "published", "failed"})
_MAX_PAYLOAD_BYTES = 16_384
_FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "patient_name",
        "medical_history",
        "allergies",
        "surgical_notes",
        "clinical_notes",
        "symptoms",
        "transcript",
        "password",
        "hashed_password",
        "access_token",
        "refresh_token",
        "api_key",
        "secret",
    }
)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _validate_safe_payload(payload: dict[str, Any] | None) -> str:
    if payload is None:
        return "{}"
    if not isinstance(payload, dict):
        raise ValueError("Outbox payload must be a JSON object")

    for key in payload:
        if not isinstance(key, str):
            raise ValueError("Outbox payload keys must be strings")
        if key.strip().lower() in _FORBIDDEN_METADATA_KEYS:
            raise ValueError(f"Outbox payload must not contain sensitive field '{key}'")

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    if len(encoded.encode("utf-8")) > _MAX_PAYLOAD_BYTES:
        raise ValueError("Outbox payload exceeds maximum size of 16 KiB")
    return encoded


def enqueue_outbox_event(
    db: Session,
    *,
    clinic_id: int,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str | int,
    idempotency_key: str,
    payload: dict[str, Any] | None = None,
    available_at: datetime | None = None,
) -> OutboxEvent:
    """Validate and stage an ``OutboxEvent`` in the caller's active transaction."""
    if isinstance(clinic_id, bool) or not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("clinic_id must be a positive integer")
    if not event_type or not event_type.strip() or len(event_type.strip()) > 120:
        raise ValueError("event_type must be 1..120 non-whitespace characters")
    if not aggregate_type or not aggregate_type.strip() or len(aggregate_type.strip()) > 80:
        raise ValueError("aggregate_type must be 1..80 non-whitespace characters")
    aggregate_id_str = str(aggregate_id).strip()
    if not aggregate_id_str or len(aggregate_id_str) > 120:
        raise ValueError("aggregate_id must be 1..120 non-whitespace characters")
    key_str = idempotency_key.strip()
    if not key_str or len(key_str) > 120:
        raise ValueError("idempotency_key must be 1..120 non-whitespace characters")

    encoded_payload = _validate_safe_payload(payload)
    now = _utc_now_naive()
    event = OutboxEvent(
        clinic_id=clinic_id,
        event_type=event_type.strip(),
        aggregate_type=aggregate_type.strip(),
        aggregate_id=aggregate_id_str,
        idempotency_key=key_str,
        payload_json=encoded_payload,
        status="pending",
        attempts=0,
        available_at=available_at or now,
        created_at=now,
        published_at=None,
    )
    db.add(event)
    db.flush()
    return event
