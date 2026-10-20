import os
from google import genai
from dotenv import load_dotenv

load_dotenv()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

print("Querying available models for this API key...")
try:
    for m in client.models.list():
        if "gemini" in m.name.lower():
            print(f" - {m.name} (display: {getattr(m, 'display_name', '')})")
except Exception as e:
    print(f"List models error: {e}")

# Test with gemini-3.8-flash or gemini-2.0-flash / gemini-1.5-flash
candidates = ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"]
for model_name in candidates:
    print(f"\nTesting candidate model '{model_name}'...")
    try:
        response = client.models.generate_content(
            model=model_name,
            contents="Verify GFI Dental OS enterprise agent connection."
        )
        print(f"[SUCCESS] Model '{model_name}' responded:\n{response.text}\n")
        break
    except Exception as exc:
        print(f"[FAIL] {model_name}: {exc}")

