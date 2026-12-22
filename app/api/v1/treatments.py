import logging
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List

from app.api.v1.deps import verify_active_clinic_user, verify_active_dentist
from app.core.database import get_db
from app.models.models import TreatmentPlan, Patient, User
from app.schemas.schemas import TreatmentPlanCreate, TreatmentPlanResponse
from app.services.idempotency import mark_idempotency_complete, mark_idempotency_failed, request_digest, reserve_idempotency
from app.services.audit_log import AuditLogPersistenceError, persist_audit_event, record_audit_event

logger = logging.getLogger("gfi.treatments")

router = APIRouter()


@router.get("/", response_model=List[TreatmentPlanResponse])
def list_treatment_plans(
    patient_id: int | None = Query(default=None, gt=0),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_user),
):
    query = db.query(TreatmentPlan).filter(TreatmentPlan.clinic_id == current_user.clinic_id)
    if patient_id is not None:
        query = query.filter(TreatmentPlan.patient_id == patient_id)
    plans = query.order_by(TreatmentPlan.id.desc()).offset(skip).limit(limit).all()
    try:
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="treatment_plan.listed",
            entity_type="treatment_plan",
            metadata={"count": len(plans), "patient_filtered": patient_id is not None},
        )
    except AuditLogPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to audit treatment plan read",
        ) from exc
    return plans

@router.post("/", response_model=TreatmentPlanResponse, status_code=status.HTTP_201_CREATED)
def create_treatment_plan(
    plan: TreatmentPlanCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=36, max_length=36),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    try:
        reservation = reserve_idempotency(
            db,
            clinic_id=current_user.clinic_id,
            operation="create-treatment-plan",
            key=idempotency_key,
            digest=request_digest(plan),
        )
        patient = (
            db.query(Patient)
            .filter(
                Patient.id == plan.patient_id,
                Patient.clinic_id == current_user.clinic_id,
            )
            .first()
        )
        if not patient:
            mark_idempotency_failed(db, reservation)
            raise HTTPException(status_code=404, detail="Patient not found")
        
        db_plan = TreatmentPlan(**plan.model_dump(), clinic_id=current_user.clinic_id)
        db.add(db_plan)
        try:
            db.flush()
            record_audit_event(
                db,
                actor_id=current_user.id,
                clinic_id=current_user.clinic_id,
                action="treatment_plan.created",
                entity_type="treatment_plan",
                entity_id=db_plan.id,
            )
            mark_idempotency_complete(reservation)
            db.commit()
            db.refresh(db_plan)
        except Exception as inner_e:
            db.rollback()
            mark_idempotency_failed(db, reservation)
            raise inner_e
            
        return db_plan
        
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "Failed to create treatment plan (exception_type=%s)",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="Failed to create treatment plan",
        )