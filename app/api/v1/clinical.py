from datetime import datetime, timezone
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import demo_mode_enabled, external_ai_egress_enabled
from app.core.database import get_db
from app.models.models import Patient, User
from app.services.llm import generate_json_response
from app.api.v1.deps import verify_active_dentist
from app.services.audit_log import persist_audit_event, record_audit_event

router = APIRouter(prefix="/clinical", tags=["Clinical"])
logger = logging.getLogger(__name__)


class ToothAuditRequest(BaseModel):
    patient_id: int = Field(gt=0)
    tooth_number: int = Field(ge=1, le=32)
    proposed_condition: str = Field(min_length=1, max_length=500)


@router.post("/audit-tooth")
async def audit_tooth_action(
    payload: ToothAuditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    patient = db.query(Patient).filter(
        Patient.id == payload.patient_id,
        Patient.clinic_id == current_user.clinic_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found in database")

    if not demo_mode_enabled() and not external_ai_egress_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="External AI data egress is disabled; clinician review is required.",
        )

    record_audit_event(
        db,
        actor_id=current_user.id,
        clinic_id=current_user.clinic_id,
        action="clinical.tooth_audit.requested",
        entity_type="patient",
        entity_id=patient.id,
        metadata={"tooth_number": payload.tooth_number},
    )
    db.commit()

    try:
        allergies = getattr(patient, "allergies", "None documented")
        surgical_notes = getattr(patient, "surgical_notes", "None documented")

        user_prompt = (
            "Evaluate the proposed dental treatment against the relevant clinical history. "
            "Do not request or infer the patient's identity.\n\n"
            f"Known Allergies: {allergies}\n"
            f"Medical History: {patient.medical_history}\n"
            f"Surgical Notes: {surgical_notes}\n"
            f"Proposed Action: Apply {payload.proposed_condition} on Tooth #{payload.tooth_number}\n\n"
            'Return a strict JSON object with:\n'
            '- "safety_status": "CLEAR" or "WARNING"\n'
            '- "contraindication_detected": true or false\n'
            '- "clinical_note": string explaining any allergy or medical risks\n'
        )
        system_prompt = (
            "You are a Clinical Audit Guardrail AI assistant for GFI Dental OS. "
            "Return a strict JSON object."
        )

        audit_report = await generate_json_response(
            system_prompt,
            user_prompt,
            clinic_id=current_user.clinic_id,
            db=db,
            feature_name="clinical_tooth_audit",
        )

        is_simulated = bool(audit_report.get("simulated"))
        if is_simulated:
            is_warning = (
                "penicillin" in str(allergies).lower()
                and "antibiotic" in payload.proposed_condition.lower()
            )
            audit_report = {
                "safety_status": "WARNING" if is_warning else "CLEAR",
                "contraindication_detected": is_warning,
                "clinical_note": (
                    "[SIMULATED] High risk detected due to allergy profile."
                    if is_warning
                    else "[SIMULATED] No contraindications detected."
                ),
            }

        persist_audit_event(
            db,
            actor_id=current_user.id,
            clinic_id=current_user.clinic_id,
            action="clinical.tooth_audit.completed",
            entity_type="patient",
            entity_id=patient.id,
            metadata={
                "tooth_number": payload.tooth_number,
                "simulated": is_simulated,
                "safety_status": audit_report.get("safety_status"),
            },
        )
        return {
            "status": "simulated" if is_simulated else "completed",
            "is_demo_data": is_simulated,
            "agent": "ClinicalAuditGuardrail",
            "packet": {
                "patient_id": patient.id,
                "checked_allergies": allergies,
                "audit": audit_report,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        logger.warning(
            "Clinical audit unavailable for clinic %s (%s)",
            current_user.clinic_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Clinical audit unavailable; clinician review is required.",
        ) from exc
