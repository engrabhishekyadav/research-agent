import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

for name, key, url in [
    ("GROQ", "GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    ("GEMINI", "GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/"),
]:
    print(f"\n=== {name} ===")
    try:
        client = OpenAI(api_key=os.getenv(key), base_url=url)
        for m in client.models.list().data:
            print(m.id)
    except Exception as e:
        print("FAILED:", type(e).__name__, str(e)[:120])