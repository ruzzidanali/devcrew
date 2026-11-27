"""Tools the agent can call. Every file tool is confined to a workspace directory.

NOTE (phase 1): run_shell executes on your real machine inside the workspace dir.
Phase 2 moves it into a Docker sandbox. Until then, only point DevCrew at throwaway repos.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

from core import sandbox

# Exploit tests run on the human's REAL machine. This denylist is a stopgap, not a sandbox:
# the real control is running them in a container (see README, Docker phase).
UNSAFE_PAYLOAD = re.compile(
    r"\b(?:calc|notepad|mspaint|explorer|powershell|pwsh|wscript|cscript|mshta|regsvr32|certutil|bitsadmin|"
    r"taskkill|shutdown|rmdir|curl|wget)(?:\.exe)?\b|\bdel\s+/|\brm\s+-|\bformat\s+[a-z]:|\bnet\s+user\b|"
    r"\breg\s+(?:add|delete)\b|\bsudo\b|\bchmod\b",
    re.IGNORECASE,
)

_warned_host = False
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

    def _is_test_path(self, p: Path) -> bool:
        rel = p.relative_to(self.root)
        return bool(rel.parts) and rel.parts[0] == "tests"

    def _is_security_path(self, p: Path) -> bool:
        return p.relative_to(self.root).parts[:2] == ("tests", "security")

    def write_file(self, path: str, content: str) -> str:
        """Source files only. Tests belong to QA (write_test): developers can't weaken the tests."""
        p = self.resolve(path)
        if self._is_test_path(p):
            raise PermissionError("write_file cannot modify tests/. Use write_test if you are allowed to.")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {path}"

    def write_test(self, path: str, content: str) -> str:
        """Test files only: path must be inside tests/."""
        p = self.resolve(path)
        if not self._is_test_path(p):
            raise PermissionError("write_test can only write inside tests/")
        if self._is_security_path(p):
            raise PermissionError("tests/security/ belongs to the red team; write_test cannot modify it")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {path}"

    def write_security_test(self, path: str, content: str) -> str:
        """Exploit tests only: path must be inside tests/security/."""
        p = self.resolve(path)
        if not self._is_test_path(p) or not self._is_security_path(p):
            raise PermissionError("write_security_test can only write inside tests/security/")
        p.parent.mkdir(parents=True, exist_ok=True)
        init = self.root / "tests" / "security" / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
        p.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} chars to {path}"

    def run_security_tests(self) -> str:
        code, out = self.pytest("tests/security")
        return f"exit_code: {code}\n{out}"

    def unsafe_payload_violations(self) -> list[str]:
        d = self.root / "tests" / "security"
        out = []
        if d.is_dir():
            for f in sorted(d.glob("*.py")):
                m = UNSAFE_PAYLOAD.search(f.read_text(encoding="utf-8", errors="replace"))
                if m:
                    out.append(f"{f.name}: {m.group(0)!r}")
        return out[:5]

    def clear_bytecode(self):
        """Agents rewrite files fast; same-size edits within one second can leave stale .pyc caches."""
        for d in self.root.rglob("__pycache__"):
            if ".venv" not in d.parts:
                shutil.rmtree(d, ignore_errors=True)

    def pytest(self, target: str | None = None) -> tuple[int, str]:
        """Run the test suite (or one folder). Used by the run_* tools AND by the orchestrator as ground truth.
        Returns pytest's exit code: 0 pass, 1 failures, 5 nothing collected (also returned for a missing folder)."""
        self.clear_bytecode()
        if target and not self.resolve(target).exists():
            return 5, f"no tests found: {target} does not exist"
        try:  # DEVCREW_SANDBOX=docker: run in a locked-down container and NEVER fall back to the host
            if sandbox.mode() == "docker":
                code, out = sandbox.run_pytest(self.root, target, SHELL_TIMEOUT_SECONDS)
                return code, _truncate_ends(out)
        except sandbox.SandboxError as e:
            return 7, f"SANDBOX ERROR (nothing was executed): {e}"
        global _warned_host
        if not _warned_host and (self.root / "tests" / "security").is_dir():
            _warned_host = True
            print("[sandbox] WARNING: DEVCREW_SANDBOX is off, so exploit tests run on THIS machine "
                  "(payload denylist only). Set DEVCREW_SANDBOX=docker to run them in a container.")
        cmd = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-rfEs"]
        warn = ""
        if target is None or target.replace("\\", "/").startswith("tests/security"):
            bad = self.unsafe_payload_violations()
            if bad:
                warn = ("REFUSED to run exploit tests with dangerous payloads (they would execute on the host): "
                        + "; ".join(bad) + ". Use only harmless payloads: echo a unique CANARY string or "
                        "compute arithmetic. Never launch programs, touch files or use the network.")
                if target:  # security tests requested directly: do not run them at all
                    return 6, warn
                cmd.append("--ignore=tests/security")  # full suite: run everything except the dangerous tests
                warn += "\n"
        if target:
            if not self.resolve(target).exists():
                return 5, f"no tests found: {target} does not exist"
            cmd.append(target)
        try:
            r = subprocess.run(
                cmd, cwd=self.root,
                capture_output=True, text=True, timeout=SHELL_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return 124, f"pytest timed out after {SHELL_TIMEOUT_SECONDS}s"
        return r.returncode, warn + _truncate_ends(r.stdout + r.stderr)

    def run_tests(self) -> str:
        code, out = self.pytest()
        return f"exit_code: {code}\n{out}"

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


def _truncate_ends(text: str, head: int = 3000, tail: int = 4500) -> str:
    """For test output: the summary line is at the END, so never drop the tail."""
    if len(text) <= head + tail:
        return text
    return text[:head] + f"\n...[clipped {len(text) - head - tail} chars]...\n" + text[-tail:]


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
        "description": "Create or overwrite a SOURCE file with the given full content. Cannot write inside tests/ (use write_test).",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    "write_test": {
        "name": "write_test",
        "description": "Create or overwrite a test file. The path must be inside tests/ but NOT tests/security/ (e.g. tests/test_health.py).",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    "run_tests": {
        "name": "run_tests",
        "description": "Run the project's pytest suite and return the exit code and output.",
        "input_schema": {"type": "object", "properties": {}},
    },
    "write_security_test": {
        "name": "write_security_test",
        "description": ("Create or overwrite an EXPLOIT test inside tests/security/ (e.g. tests/security/test_files_attacks.py). "
                        "Write tests that assert the SAFE behaviour, so the test FAILS when the attack works."),
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    },
    "run_security_tests": {
        "name": "run_security_tests",
        "description": "Run only the exploit tests in tests/security/ and return the exit code and output.",
        "input_schema": {"type": "object", "properties": {}},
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
