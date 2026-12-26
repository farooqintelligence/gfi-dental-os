"""Experimental Gemini Live bidirectional voice helper (not wired to booking tools)."""
from google.genai import types

from app.core.config import external_ai_egress_enabled
from app.services.ai_service import create_gemini_client


async def create_gemini_live_session(*, tenant_egress_allowed: bool = False):
    """Open a Gemini Live audio session with read-only triage guidance."""
    if not external_ai_egress_enabled():
        raise PermissionError(
            "External AI data egress is disabled by deployment policy for Gemini Live voice sessions."
        )
    if not tenant_egress_allowed:
        raise PermissionError(
            "Tenant AI policy does not permit external AI egress for Gemini Live voice sessions."
        )

    client = create_gemini_client()
    model_id = "gemini-2.5-flash"

    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=types.Content(
            parts=[
                types.Part.from_text(
                    text=(
                        "You are an advisory AI receptionist for GFI Dental OS. "
                        "Triage dental urgency calmly in English, Hindi, or Telugu. "
                        "Never diagnose, reveal unrelated records, or claim that an "
                        "appointment has been booked or confirmed without human verification."
                    )
                )
            ]
        ),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
            )
        ),
    )

    return client.aio.live.connect(model=model_id, config=config)
