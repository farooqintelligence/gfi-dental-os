"""Opt-in live Gemini connectivity smoke test; excluded from automated tests."""

import os


def run_gemini_smoke_test() -> None:
    if os.environ.get("GFI_RUN_LIVE_MODEL_SMOKE_TESTS") != "1":
        raise SystemExit("Set GFI_RUN_LIVE_MODEL_SMOKE_TESTS=1 to opt in.")
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is required.")

    from google import genai

    client = genai.Client(api_key=api_key)
    model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    response = client.models.generate_content(
        model=model_name,
        contents="Verify the configured model endpoint with a generic connectivity check.",
    )
    print(f"Model {model_name} connectivity check completed.")
    print(response.text)


if __name__ == "__main__":
    run_gemini_smoke_test()
