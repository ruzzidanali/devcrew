"""The agent loop: model -> tool calls -> results -> model ... until it stops asking for tools.

Uses the OpenAI-compatible chat API, which Gemini, Groq, Ollama, OpenRouter and OpenAI all speak,
so switching provider is just a change in .env (LLM_BASE_URL / LLM_API_KEY / LLM_MODEL).
"""
import json
import os
import platform
import re
import time
from pathlib import Path

from openai import APIConnectionError, APIStatusError, OpenAI

from core import metrics, sandbox
from core.tools import TOOL_SCHEMAS, Workspace, execute_tool

TRACE_DIR = Path(__file__).resolve().parent.parent / "traces"


class Trace:
    """Append-only JSONL log of everything the agent does. Foundation for phase 7."""

    def __init__(self, role: str):
        TRACE_DIR.mkdir(exist_ok=True)
        self.path = TRACE_DIR / f"run-{time.strftime('%Y%m%d-%H%M%S')}-{role}.jsonl"

    def log(self, event: str, **data):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "event": event, **data}) + "\n")


def make_client() -> OpenAI:
    return OpenAI(
        base_url=os.getenv("LLM_BASE_URL"),
        api_key=os.getenv("LLM_API_KEY", "ollama"),
        timeout=float(os.getenv("LLM_TIMEOUT", "90")),  # never hang silently
        max_retries=0,  # we do our own retries (visible + traced) in chat_with_retry
    )


def to_openai_tool(schema: dict) -> dict:
    return {"type": "function", "function": {
        "name": schema["name"],
        "description": schema["description"],
        "parameters": schema["input_schema"],
    }}


RETRYABLE_STATUS = {429, 500, 502, 503, 504}  # rate limits and temporary server trouble
_last_call = 0.0


def _throttle():
    """Optional pacing (LLM_MIN_INTERVAL seconds between calls) to stay under free-tier per-minute limits."""
    global _last_call
    gap = float(os.getenv("LLM_MIN_INTERVAL", "0"))
    wait = _last_call + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_call = time.time()


def _retry_delay(e) -> float | None:
    """Providers often say how long to wait (Retry-After header or retryDelay in the body)."""
    h = (getattr(e.response, "headers", None) or {}).get("retry-after")
    try:
        if h:
            return float(h)
    except ValueError:
        pass
    m = re.search(r'retryDelay"?\s*:\s*"?(\d+(?:\.\d+)?)s', e.response.text)
    return float(m.group(1)) if m else None


def chat_with_retry(client, trace, retries: int = 6, **kwargs):
    """Retry temporary errors (waiting as long as the provider asks). Fail fast on permanent ones,
    including an exhausted DAILY quota, because waiting a few minutes cannot fix that."""
    for attempt in range(retries):
        _throttle()
        try:
            return client.chat.completions.create(**kwargs)
        except APIStatusError as e:
            body = " ".join(e.response.text.split())
            if e.status_code not in RETRYABLE_STATUS:
                trace.log("api_error", status=e.status_code, body=body[:500])
                raise RuntimeError(f"API error {e.status_code}: {body[:500]}") from e
            if e.status_code == 429 and re.search(r"per ?day", body, re.I):
                trace.log("quota_daily", model=kwargs.get("model"), body=body[:500])
                raise RuntimeError(
                    f"Daily free-tier quota used up for model '{kwargs.get('model')}'. Wait for the daily reset, "
                    "switch LLM_MODEL (each model has its own quota), or switch provider in .env."
                ) from e
            hinted = _retry_delay(e)
            wait = min(90, hinted + 1) if hinted else min(60, 5 * 2 ** attempt)
            metrics.add(retries=1)
            trace.log("retry", status=e.status_code, attempt=attempt + 1, wait=wait, body=body[:300])
            if attempt == 0:
                print(f"   (provider returned {e.status_code}: {body[:180]})")
            print(f"   (retrying in {wait:.0f}s...)")
            time.sleep(wait)
        except APIConnectionError as e:  # includes timeouts
            wait = min(30, 5 * (attempt + 1))
            metrics.add(retries=1)
            trace.log("retry", error=type(e).__name__, attempt=attempt + 1, wait=wait)
            print(f"   (no response / connection problem: {type(e).__name__}; retrying in {wait}s...)")
            time.sleep(wait)
    raise RuntimeError("Provider still failing after retries; try again later or switch model/provider.")


def run_agent(
    role: str,
    system_prompt: str,
    task: str,
    workspace: Workspace,
    tool_names: list[str],
    model: str | None = None,
    max_turns: int = 15,
    verbose: bool = True,
) -> str:
    model = model or os.getenv("LLM_MODEL", "gemini-3.5-flash")
    client = make_client()
    tools = [to_openai_tool(TOOL_SCHEMAS[n]) for n in tool_names]
    if sandbox.is_docker():
        env_note = ("Tests and exploit tests run inside a Linux Docker container with no network access "
                    "(POSIX shell, forward slashes only). Your own run_shell tool, if you have one, runs on the host.")
    else:
        env_note = f"Host OS: {platform.system()}. Use shell commands that work on that OS."
    system = f"{system_prompt}\n\n{env_note}"
    messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    trace = Trace(role)
    trace.log("start", role=role, model=model, task=task, tools=tool_names)
    tokens_in = tokens_out = 0

    for turn in range(1, max_turns + 1):
        if verbose:
            print(f"[{role}] turn {turn}: waiting for model...")
        extra = {}
        if os.getenv("LLM_REASONING_EFFORT"):  # optional: "low" makes thinking models much faster
            extra["reasoning_effort"] = os.getenv("LLM_REASONING_EFFORT")
        resp = chat_with_retry(client, trace, model=model, messages=messages,
                               tools=tools, max_tokens=4096, **extra)
        metrics.add(calls=1)
        if resp.usage:
            tokens_in += resp.usage.prompt_tokens or 0
            tokens_out += resp.usage.completion_tokens or 0
            metrics.add(tokens_in=resp.usage.prompt_tokens or 0, tokens_out=resp.usage.completion_tokens or 0)
        msg = resp.choices[0].message
        messages.append(msg.model_dump(exclude_none=True))

        if msg.content and verbose:
            print(f"[{role}] {msg.content}\n")

        if not msg.tool_calls:
            final = msg.content or ""
            trace.log("end", turns=turn, tokens_in=tokens_in, tokens_out=tokens_out, final=final)
            if verbose:
                print(f"-- done in {turn} turns | tokens in/out: {tokens_in}/{tokens_out} | trace: {trace.path.name}")
            return final

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            if args is None:
                output, is_error = "Invalid JSON arguments", True
            elif name not in tool_names:  # enforce least privilege, not just hide the schema
                output, is_error = f"Tool not permitted for role '{role}': {name}", True
            else:
                output, is_error = execute_tool(workspace, name, args)
            if verbose:
                print(f"[{role}] -> {name}({json.dumps(args)[:120]})")
            trace.log("tool_call", turn=turn, name=name, input=args,
                      output=output[:2000], is_error=is_error)
            messages.append({"role": "tool", "tool_call_id": tc.id,
                             "content": ("ERROR: " + output) if is_error else output})

    trace.log("end", turns=max_turns, reason="max_turns", tokens_in=tokens_in, tokens_out=tokens_out)
    return f"[stopped: hit max_turns={max_turns}]"
