from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session
from typing import List

from app.api.v1.deps import verify_active_clinic_user, verify_active_dentist
from app.core.database import get_db
from app.models.models import Patient, User
from app.schemas.schemas import PatientCreate, PatientResponse
from app.services.idempotency import mark_idempotency_complete, mark_idempotency_failed, request_digest, reserve_idempotency
from app.services.audit_log import (
    AuditLogPersistenceError,
    persist_audit_event,
    record_audit_event,
)

router = APIRouter(
    prefix="/patients",
    tags=["Patients"],
)


def _patient_response(patient: Patient, current_user: User) -> PatientResponse:
    response = PatientResponse.model_validate(patient)
    if current_user.role == "STAFF":
        return response.model_copy(update={"medical_history": None})
    return response


@router.post("/", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def create_patient(
    patient: PatientCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=36, max_length=36),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    reservation = reserve_idempotency(
        db,
        clinic_id=current_user.clinic_id,
        operation="create-patient",
        key=idempotency_key,
        digest=request_digest(patient),
    )
    existing_patient = (
        db.query(Patient)
        .filter(Patient.phone == patient.phone, Patient.clinic_id == current_user.clinic_id)
        .first()
    )
    if existing_patient:
        mark_idempotency_failed(db, reservation)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A patient with this phone number already exists."
        )
    
    db_patient = Patient(**patient.model_dump(), clinic_id=current_user.clinic_id)
    db.add(db_patient)
    try:
        db.flush()
        record_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="patient.created",
            entity_type="patient",
            entity_id=db_patient.id,
        )
        mark_idempotency_complete(reservation)
        db.commit()
        db.refresh(db_patient)
    except Exception:
        db.rollback()
        mark_idempotency_failed(db, reservation)
        raise
    return db_patient

@router.get("/", response_model=List[PatientResponse])
def get_patients(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_user),
):
    patients = (
        db.query(Patient)
        .filter(Patient.clinic_id == current_user.clinic_id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    response = [_patient_response(patient, current_user) for patient in patients]
    try:
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="patient.listed",
            entity_type="patient_collection",
            metadata={"skip": skip, "limit": limit, "result_count": len(response)},
        )
    except AuditLogPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit logging is unavailable; retry the request.",
        ) from exc
    return response

@router.get("/search", response_model=List[PatientResponse])
def search_patients(
    q: str = Query(..., min_length=1, max_length=100),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_user),
):
    query = q.strip()
    if not query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query cannot be empty or only whitespace.",
        )
    if "\x00" in query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid search query characters.",
        )

    escaped_query = (
        query.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    search_pattern = f"%{escaped_query}%"
    patients = (
        db.query(Patient)
        .filter(
            Patient.clinic_id == current_user.clinic_id,
            or_(
                Patient.name.ilike(search_pattern, escape="\\"),
                Patient.phone.ilike(search_pattern, escape="\\"),
            ),
        )
        .order_by(Patient.name.asc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    response = [_patient_response(patient, current_user) for patient in patients]
    try:
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="patient.searched",
            entity_type="patient_collection",
            metadata={"skip": skip, "limit": limit, "result_count": len(response)},
        )
    except AuditLogPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit logging is unavailable; retry the request.",
        ) from exc
    return response

@router.get("/{patient_id}", response_model=PatientResponse)
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_clinic_user),
):
    patient = (
        db.query(Patient)
        .filter(Patient.id == patient_id, Patient.clinic_id == current_user.clinic_id)
        .first()
    )
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found."
        )
    response = _patient_response(patient, current_user)
    try:
        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="patient.viewed",
            entity_type="patient",
            entity_id=patient.id,
        )
    except AuditLogPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Audit logging is unavailable; retry the request.",
        ) from exc
    return response