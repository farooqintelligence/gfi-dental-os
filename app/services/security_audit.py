import logging

from fastapi import Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import TENANT_CLINIC_ID_KEY, scoped_tenant_context
from app.core.rls_helpers import insert_anonymous_security_audit_postgres
from app.models.models import SecurityAuditLog, User

logger = logging.getLogger(__name__)


def record_security_event(
    db: Session,
    request: Request,
    event_type: str,
    user: User | None = None,
) -> None:
    client = request.client
    ip_address = client.host if client else "unknown"
    try:
        if user is None or user.clinic_id is None:
            if insert_anonymous_security_audit_postgres(
                db,
                event_type=event_type,
                ip_address=ip_address,
            ):
                db.commit()
                return
            db.add(
                SecurityAuditLog(
                    user_id=user.id if user else None,
                    clinic_id=None,
                    event_type=event_type,
                    ip_address=ip_address,
                )
            )
            db.commit()
            return

        if db.info.get(TENANT_CLINIC_ID_KEY) == user.clinic_id:
            db.add(
                SecurityAuditLog(
                    user_id=user.id,
                    clinic_id=user.clinic_id,
                    event_type=event_type,
                    ip_address=ip_address,
                )
            )
            db.commit()
            return

        with scoped_tenant_context(db, user.clinic_id):
            db.add(
                SecurityAuditLog(
                    user_id=user.id,
                    clinic_id=user.clinic_id,
                    event_type=event_type,
                    ip_address=ip_address,
                )
            )
            db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "Failed to persist security audit event %s (exception_type=%s)",
            event_type,
            type(exc).__name__,
        )
