import asyncio
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.services.ai_service import GeminiServiceError, process_inbound_call
from app.api.v1.deps import get_current_user, verify_active_dentist
from app.models.models import User

router = APIRouter(prefix="/ai-agent", tags=["AI Voice Agent"])


@router.get("/metrics")
async def get_ai_metrics(current_user: User = Depends(get_current_user)):
    return {
        "active_status": "Simulated demo metrics",
        "total_calls_today": 34,
        "success_rate": "99.8%",
        "average_handling_time": "1m 38s",
        "languages_supported": ["English", "Hindi", "Telugu"],
        "is_demo_data": True,
    }


@router.get("/calls")
async def get_ai_calls(current_user: User = Depends(get_current_user)):
    return [
        {
            "call_id": "synthetic-demo-call-001",
            "patient_name": "Synthetic Demo Caller",
            "phone_number": "+1-555-0101",
            "intent": "General scheduling inquiry",
            "duration": "00:00",
            "status": "Simulated only; no call or appointment was made",
            "transcript": "Synthetic demo transcript: caller asks about clinic hours.",
            "timestamp": "Synthetic demo record",
            "is_demo_data": True,
        }
    ]


@router.post("/simulate-call")
async def simulate_call(
    patient_name: str = "Synthetic Demo Caller",
    intent: str = "General scheduling inquiry",
    current_user: User = Depends(verify_active_dentist),
    db: Session = Depends(get_db),
):
    sample_transcript = f"Patient {patient_name} called regarding {intent}."
    try:
        result = await process_inbound_call(
            clinic_id=current_user.clinic_id,
            clinic_name="GFI Dental OS demo clinic",
            spoken_utterance=sample_transcript,
            db=db,
        )
    except GeminiServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="Call simulation is unavailable.",
        ) from exc

    return {
        "call_id": f"synthetic-demo-call-{int(asyncio.get_event_loop().time())}",
        "patient_name": patient_name,
        "phone_number": "+1-555-0101",
        "intent": intent,
        "duration": "00:00",
        "status": "Simulated only; no call or appointment was made",
        "transcript": (
            f"Synthetic demo transcript: caller asks about {intent}. "
            "No appointment was booked."
        ),
        "timestamp": "Synthetic demo record",
        "analysis": result["voice_response"],
        "is_demo_data": True,
    }