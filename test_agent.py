import os
from google import genai
from dotenv import load_dotenv

# Load environment variables from your local .env file
load_dotenv()

api_key = os.environ.get("GEMINI_API_KEY")
if not api_key:
    raise ValueError("GEMINI_API_KEY is not set in environment or .env file.")

print(f"Loaded GEMINI_API_KEY: {api_key[:6]}...{api_key[-4:]} (Active)")

# Initialize the Gemini client using your environment variable
client = genai.Client(api_key=api_key)

model_name = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
print(f"Dispatching test prompt to model '{model_name}'...")

try:
    response = client.models.generate_content(
        model=model_name,
        contents="Verify GFI Dental OS enterprise agent connection."
    )
    print("\n--- AI Agent Test Response ---")
    print(response.text)
    print("------------------------------")
    print(" Gemini API connection verified successfully!")
except Exception as exc:
    print("\n--- Google GenAI Server Response ---")
    print(f"API Error Detail: {exc}")
    print("------------------------------------")
