import datetime

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session
from app.models.models import RecallCampaign, Patient, TreatmentPlan
from app.services.llm import (
    LLMServiceError,
    generate_json_response,
    require_live_llm_response,
)


class RecallAssessment(BaseModel):
    needs_recall: bool
    reason: str = Field(min_length=1, max_length=1000)
    draft_message: str = Field(min_length=1, max_length=2000)

class RetentionAgent:
    """
    AI-assisted recall campaign draft generator.
    """
    async def scan_and_trigger_recalls(self, db: Session, clinic_id: int):
        six_months_ago = (
            datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            - datetime.timedelta(days=180)
        )
        
        treatments = db.query(TreatmentPlan).filter(
            TreatmentPlan.clinic_id == clinic_id,
            TreatmentPlan.updated_at <= six_months_ago,
        ).all()
        
        campaigns_created = []
        for t in treatments:
            patient = db.query(Patient).filter(
                Patient.id == t.patient_id,
                Patient.clinic_id == clinic_id,
            ).first()
            if not patient:
                continue
                
            system_prompt = (
                "You are an expert dental patient retention assistant. Analyze the treatment timing and procedure only. "
                "Determine if they are due for a recall/follow-up (e.g. 6-month cleaning, post-op check). "
                "Return JSON ONLY with keys: 'needs_recall' (boolean), 'reason' (string), and "
                "'draft_message' (a generic message template that does not identify a patient). "
                "No message will be sent automatically."
            )
            user_prompt = f"Last Treatment: {t.procedure_name}\nDate: {t.updated_at.isoformat()}"

            llm_response = require_live_llm_response(
                await generate_json_response(
                    system_prompt,
                    user_prompt,
                    clinic_id=clinic_id,
                    db=db,
                    feature_name="agent_retention_recall",
                )
            )
            try:
                assessment = RecallAssessment.model_validate(llm_response)
            except ValidationError as exc:
                raise LLMServiceError("Recall assessment is invalid") from exc
            reason = assessment.reason.strip()
            draft_message = assessment.draft_message.strip()
            if not reason or not draft_message:
                raise LLMServiceError("Recall assessment contains empty draft content")
                
            if assessment.needs_recall:
                campaign = RecallCampaign(
                    clinic_id=clinic_id,
                    patient_id=patient.id,
                    trigger_reason=reason,
                    message_content=draft_message,
                    status="Drafted"
                )
                db.add(campaign)
                campaigns_created.append(campaign)
                
        db.commit()
        for c in campaigns_created:
            db.refresh(c)
            
        return campaigns_created
