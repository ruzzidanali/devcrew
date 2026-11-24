"""Roles live in agents/*.md: a tiny header (name, tools, max_turns) followed by the system prompt."""
from dataclasses import dataclass
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"


@dataclass
class Role:
    name: str
    tools: list[str]
    max_turns: int
    prompt: str


def load_role(name: str) -> Role:
    text = (AGENTS_DIR / f"{name}.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ValueError(f"{name}.md is missing its --- header")
    header, prompt = text[4:].split("\n---\n", 1)
    meta = {}
    for line in header.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return Role(
        name=meta.get("name", name),
        tools=[t.strip() for t in meta.get("tools", "").split(",") if t.strip()],
        max_turns=int(meta.get("max_turns", 15)),
        prompt=prompt.strip(),
    )
