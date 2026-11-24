from fastapi import FastAPI
from pydantic import BaseModel, StrictStr

app = FastAPI(title="Target App")


class EchoPayload(BaseModel):
    text: StrictStr


@app.get("/")
def root():
    return {"message": "hello"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/echo")
def echo(payload: EchoPayload):
    return {"text": payload.text.upper()}
