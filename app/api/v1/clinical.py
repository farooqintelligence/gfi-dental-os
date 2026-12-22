import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.core.database import get_db
from app.models.models import Patient
from app.services.llm import generate_json_response
from app.api.v1.deps import verify_active_dentist
from app.models.models import User
from app.services.audit_log import record_audit_event
from datetime import datetime, timezone

router = APIRouter(prefix="/clinical", tags=["Clinical"])
logger = logging.getLogger(__name__)

class ToothAuditRequest(BaseModel):
    patient_id: int
    tooth_number: int
    proposed_condition: str

@router.post("/audit-tooth")
async def audit_tooth_action(
    payload: ToothAuditRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(verify_active_dentist),
):
    # 1. Fetch real patient from SQLite database
    patient = db.query(Patient).filter(
        Patient.id == payload.patient_id,
        Patient.clinic_id == current_user.clinic_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found in database")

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
        # 2. Construct prompt incorporating real database records
        # Use getattr with safe defaults since these columns might not exist on the simplified Patient model
        allergies = getattr(patient, "allergies", "None documented")
        surgical_notes = getattr(patient, "surgical_notes", "None documented")
        
        prompt = f"""
        You are an elite Clinical Audit Guardrail AI agent for GFI Dental OS.
        Evaluate the proposed dental treatment against the relevant clinical history.
        Do not request or infer the patient's identity.

        Known Allergies: {allergies}
        Medical History: {patient.medical_history}
        Surgical Notes: {surgical_notes}
        Proposed Action: Apply {payload.proposed_condition} on Tooth #{payload.tooth_number}

        Return a strict JSON object with:
        - "safety_status": "CLEAR" or "WARNING"
        - "contraindication_detected": true or false
        - "clinical_note": string explaining any allergy or medical risks
        """

        # 3. Query local FreeLLMAPI gateway via unified client
        # In our llm client, generate_json_response takes system_prompt and user_prompt
        # We'll split the prompt for strict adherence to our unified client interface
        system_prompt = "You are an elite Clinical Audit Guardrail AI agent for GFI Dental OS. Return a strict JSON object."
        user_prompt = prompt
        
        audit_report = await generate_json_response(system_prompt, user_prompt)
        
        # Ensure fallback doesn't crash the payload mapping
        is_simulated = bool(audit_report.get("simulated"))
        if is_simulated:
            is_warning = "penicillin" in str(allergies).lower() and "antibiotic" in payload.proposed_condition.lower()
            audit_report = {
                "safety_status": "WARNING" if is_warning else "CLEAR",
                "contraindication_detected": is_warning,
                "clinical_note": "[SIMULATED] High risk detected due to allergy profile." if is_warning else "[SIMULATED] No contraindications detected."
            }
            
        return {
            "status": "simulated" if is_simulated else "completed",
            "is_demo_data": is_simulated,
            "agent": "ClinicalAuditGuardrail",
            "packet": {
                "patient": patient.name,
                "checked_allergies": allergies,
                "audit": audit_report
            },
            "timestamp": datetime.now(timezone.utc).isoformat()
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
