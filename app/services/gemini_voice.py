"""Experimental Gemini Live bidirectional voice helper (not wired to booking tools)."""
from google.genai import types
from app.services.ai_service import create_gemini_client


async def create_gemini_live_session():
    """Open a Gemini Live audio session with read-only triage guidance."""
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
