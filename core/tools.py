"""Tools the agent can call. Every file tool is confined to a workspace directory.

NOTE (phase 1): run_shell executes on your real machine inside the workspace dir.
Phase 2 moves it into a Docker sandbox. Until then, only point DevCrew at throwaway repos.
"""
import subprocess
from pathlib import Path

MAX_OUTPUT_CHARS = 8000
SHELL_TIMEOUT_SECONDS = 60


class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"Workspace does not exist: {self.root}")

    def resolve(self, rel_path: str) -> Path:
        """Resolve a path and refuse anything that escapes the workspace."""
        p = (self.root / rel_path).resolve()
        if p != self.root and self.root not in p.parents:
            raise PermissionError(f"Path escapes workspace: {rel_path}")
        return p

    # ---- tools -------------------------------------------------------
    def list_files(self, path: str = ".") -> str:
        base = self.resolve(path)
        if not base.is_dir():
            return f"Not a directory: {path}"
        skip = {".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"}
        lines = []
        for p in sorted(base.rglob("*")):
            if any(part in skip for part in p.parts):
                continue
            if p.is_file():
                lines.append(str(p.relative_to(self.root)))
        return "\n".join(lines) or "(empty)"

    def read_file(self, path: str) -> str:
        p = self.resolve(path)
        if not p.is_file():
            return f"File not found: {path}"
        text = p.read_text(encoding="utf-8", errors="replace")
        return _truncate(text)

    def write_file(self, path: str, content: str) -> str:
        p = self.resolve(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {path}"

    def run_shell(self, command: str) -> str:
        try:
            r = subprocess.run(
                command, shell=True, cwd=self.root, capture_output=True,
                text=True, timeout=SHELL_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return f"Command timed out after {SHELL_TIMEOUT_SECONDS}s"
        out = f"exit_code: {r.returncode}\n--- stdout ---\n{r.stdout}\n--- stderr ---\n{r.stderr}"
        return _truncate(out)


def _truncate(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + f"\n...[truncated {len(text) - MAX_OUTPUT_CHARS} chars]"


# JSON schemas the model sees. Clear descriptions = better tool use.
TOOL_SCHEMAS = {
    "list_files": {
        "name": "list_files",
        "description": "List all files under a directory in the workspace (recursive).",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Directory, default '.'"}},
        },
    },
    "read_file": {
        "name": "read_file",
        "description": "Read a text file from the workspace.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    "write_file": {
        "name": "write_file",
        "description": "Create or overwrite a file in the workspace with the given full content.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    "run_shell": {
        "name": "run_shell",
        "description": "Run a shell command in the workspace root (e.g. run tests). 60s timeout.",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
    },
}


def execute_tool(ws: Workspace, name: str, args: dict) -> tuple[str, bool]:
    """Run a tool. Returns (output, is_error). Errors go back to the model, not the crash log."""
    fn = getattr(ws, name, None)
    if name not in TOOL_SCHEMAS or fn is None:
        return f"Unknown tool: {name}", True
    try:
        return fn(**args), False
    except Exception as e:  # PermissionError, bad args, IO errors...
        return f"{type(e).__name__}: {e}", True
