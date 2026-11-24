import os
from dotenv import load_dotenv
load_dotenv()
import openai
from openai import OpenAI
c = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
tool = [{"type": "function", "function": {"name": "ping", "description": "test tool",
         "parameters": {"type": "object", "properties": {}}}}]
for model in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash"]:
    try:
        c.chat.completions.create(model=model, messages=[{"role": "user", "content": "Say hi"}], tools=tool)
        print("OK  ", model)
    except openai.APIStatusError as e:
        print("FAIL", model, e.status_code, " ".join(e.response.text.split())[:160])
