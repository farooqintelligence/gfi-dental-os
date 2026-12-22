"""Opt-in live model discovery; this script makes external API calls."""

import os


def run_model_discovery() -> None:
    if os.environ.get("GFI_RUN_LIVE_MODEL_SMOKE_TESTS") != "1":
        raise SystemExit("Set GFI_RUN_LIVE_MODEL_SMOKE_TESTS=1 to opt in.")
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is required.")

    from google import genai

    client = genai.Client(api_key=api_key)
    for model in client.models.list():
        if "gemini" in model.name.lower():
            print(model.name)


if __name__ == "__main__":
    run_model_discovery()
