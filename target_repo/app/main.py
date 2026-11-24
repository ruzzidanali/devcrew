from fastapi import FastAPI, Path, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, StrictStr
from pathlib import Path as FilePath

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


@app.get("/files/{filename}")
def get_file(filename: str = Path(...)):
    data_dir = FilePath("data").resolve()
    # Resolve the target file path safely
    try:
        file_path = (data_dir / filename).resolve()
    except Exception:
        raise HTTPException(status_code=404, detail="File not found")

    # Ensure the file is strictly inside the data directory to prevent path traversal
    if not str(file_path).startswith(str(data_dir)) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception:
        raise HTTPException(status_code=404, detail="File not found")

    return PlainTextResponse(content)
