from fastapi import FastAPI, Path
from fastapi.responses import JSONResponse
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


@app.get("/greet/{name}")
def greet(name: str = Path(...)):
    if len(name) > 20:
        return JSONResponse(status_code=400, content={"error": "name too long"})
    return {"greeting": f"Hello, {name}!"}
