import os
from dotenv import load_dotenv
load_dotenv()
from openai import OpenAI
print("base_url:", os.getenv("LLM_BASE_URL"))
print("model:", os.getenv("LLM_MODEL"))
key = os.getenv("LLM_API_KEY") or ""
print("key looks set:", bool(key) and "your-" not in key)
c = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=key)
for m in c.models.list():
    print(m.id)
