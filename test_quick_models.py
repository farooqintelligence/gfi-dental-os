import os
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

models_to_test = [
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-flash-latest",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash",
]

for m in models_to_test:
    print(f"Testing '{m}'...", flush=True)
    try:
        res = client.models.generate_content(
            model=m,
            contents="Say 'OK'",
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=10,
            )
        )
        print(f"-> SUCCESS with '{m}': {res.text.strip()}", flush=True)
        break
    except Exception as e:
        err_msg = str(e)
        if "404" in err_msg:
            print(f"-> 404 (model retired/unavailable)", flush=True)
        else:
            print(f"-> Error: {err_msg[:120]}", flush=True)

