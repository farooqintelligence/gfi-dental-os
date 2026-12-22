import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import verify_active_clinic_user
from app.core.database import get_db
from app.models.models import AuditLog, User

router = APIRouter(prefix="/api/v1/audit-logs", tags=["Audit Logs"])


@router.get("")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(verify_active_clinic_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"SUPER_ADMIN", "TENANT_ADMIN", "CLINIC_ADMIN"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clinic administrator access is required.",
        )

    events = (
        db.query(AuditLog)
        .filter(AuditLog.clinic_id == current_user.clinic_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": event.id,
            "actor_id": event.actor_id,
            "clinic_id": event.clinic_id,
            "action": event.action,
            "entity_type": event.entity_type,
            "entity_id": event.entity_id,
            "metadata": json.loads(event.metadata_json),
            "created_at": event.created_at,
        }
        for event in events
    ]
