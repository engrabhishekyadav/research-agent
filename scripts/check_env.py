import os
from dotenv import load_dotenv
load_dotenv()
for k in ["GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"]:
    v = os.getenv(k)
    print(k, "->", f"loaded ({len(v)} chars)" if v else "NOT FOUND")