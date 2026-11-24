import os
from dotenv import load_dotenv
load_dotenv()
import openai
from openai import OpenAI
c = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
tool = [{"type": "function", "function": {"name": "ping", "description": "test tool",
         "parameters": {"type": "object", "properties": {}}}}]
for model in ["gemini-2.5-flash", "gemini-flash-latest", "gemini-3.5-flash", "models/gemini-2.5-flash"]:
    for label, kw in [("plain", {}), ("with tool", {"tools": tool})]:
        try:
            r = c.chat.completions.create(model=model, messages=[{"role": "user", "content": "Say hi"}], **kw)
            print("OK  ", model, label, "->", (r.choices[0].message.content or "(tool call)")[:40])
        except openai.APIStatusError as e:
            print("FAIL", model, label, e.status_code, e.response.text[:300])
