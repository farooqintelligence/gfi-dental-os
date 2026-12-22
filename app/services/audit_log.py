import json
import logging
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.models import AuditLog

logger = logging.getLogger(__name__)


class AuditLogPersistenceError(RuntimeError):
    pass


def record_audit_event(
    db: Session,
    *,
    actor_id: int | None,
    clinic_id: int,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    event = AuditLog(
        actor_id=actor_id,
        clinic_id=clinic_id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        metadata_json=json.dumps(metadata or {}, sort_keys=True, default=str),
    )
    db.add(event)
    return event


def persist_audit_event(
    db: Session,
    *,
    actor_id: int | None,
    clinic_id: int,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    event = record_audit_event(
        db,
        actor_id=actor_id,
        clinic_id=clinic_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata=metadata,
    )
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "Audit event persistence failed (exception_type=%s)",
            type(exc).__name__,
        )
        raise AuditLogPersistenceError("Audit event could not be persisted") from exc
    return event
