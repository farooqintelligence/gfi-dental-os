from decimal import Decimal
import json
import re
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session
from app.models.models import InsuranceClaim, TreatmentPlan, Patient
from app.services.llm import (
    LLMServiceError,
    generate_json_response,
    require_live_llm_response,
)

CDT_CODE_PATTERN = re.compile(r"^D\d{4}$")


class PreAuthAssessment(BaseModel):
    ada_codes: list[str] = Field(min_length=1, max_length=20)
    estimated_coverage: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    justification: str = Field(min_length=1, max_length=2000)


class InsurancePreAuthAgent:
    """
    AI-assisted pre-authorization draft generator.
    """
    async def process_treatment_plan(self, db: Session, clinic_id: int, treatment_plan_id: int):
        plan = db.query(TreatmentPlan).filter(TreatmentPlan.id == treatment_plan_id, TreatmentPlan.clinic_id == clinic_id).first()
        if not plan:
            return None
            
        patient = db.query(Patient).filter(
            Patient.id == plan.patient_id,
            Patient.clinic_id == clinic_id,
        ).first()
        if not patient:
            return None
        
        system_prompt = (
            "You are an automated dental insurance clearinghouse agent. Your job is to format a treatment plan "
            "into a standardized ADA Dental Claim packet. Generate the necessary billing codes based on the procedure. "
            "Return JSON ONLY with keys: 'ada_codes' (list of strings), 'estimated_coverage' (float), and 'justification' (string)."
        )
        user_prompt = f"Diagnosis: {plan.diagnosis}\nProcedure: {plan.procedure_name}\nCost: ${plan.cost}"
        
        llm_response = require_live_llm_response(
            await generate_json_response(
                system_prompt,
                user_prompt,
                clinic_id=clinic_id,
                db=db,
                feature_name="agent_insurance_preauth",
            )
        )
        try:
            assessment = PreAuthAssessment.model_validate(llm_response)
        except ValidationError as exc:
            raise LLMServiceError("Pre-authorization assessment is invalid") from exc
        if (
            any(not CDT_CODE_PATTERN.fullmatch(code) for code in assessment.ada_codes)
            or assessment.estimated_coverage > Decimal(plan.cost)
            or not assessment.justification.strip()
        ):
            raise LLMServiceError("Pre-authorization assessment is outside allowed bounds")

        packet = {
            "draft_id": str(uuid4()),
            "status": "Drafted",
            "ada_codes": assessment.ada_codes,
            "estimated_coverage": str(assessment.estimated_coverage.quantize(Decimal("0.01"))),
            "coverage_is_estimate": True,
            "justification": assessment.justification,
        }
        
        claim = InsuranceClaim(
            clinic_id=clinic_id,
            patient_id=patient.id,
            treatment_plan_id=plan.id,
            status="Drafted",
            packet_data=json.dumps(packet)
        )
        db.add(claim)
        plan.status = "Pre-Auth Drafted"
        db.commit()
        db.refresh(claim)
        return claim
