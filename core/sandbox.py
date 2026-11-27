"""Run test commands inside a locked-down Docker container (DEVCREW_SANDBOX=docker).

Threat model: exploit tests written by an AI agent execute attacker-style payloads against vulnerable code.
Inside the container they get: no network, a READ-ONLY view of the repo (a throwaway copy is made in a
size-limited tmpfs, so tests can write freely and nothing reaches the host), a read-only root filesystem,
no Linux capabilities, no privilege escalation, a non-root user, and CPU / memory / process limits.

Fail closed: if Docker is unavailable we raise SandboxError. We never fall back to the host.
Note: the container is Linux. Windows-specific behaviour (for example backslash path separators) does not
exist inside it, so results are not comparable with host runs on Windows.
"""
import hashlib
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "sandbox" / "Dockerfile"
IMAGE_REPO = "devcrew-sandbox"
LIMITS = {"memory": "512m", "cpus": "1", "pids": "256", "work_tmpfs": "256m", "tmp_tmpfs": "64m"}
_available_until = 0.0


class SandboxError(RuntimeError):
    """The sandbox could not be used. Nothing was executed."""


def is_docker() -> bool:
    return os.getenv("DEVCREW_SANDBOX", "off").strip().lower() == "docker"


def mode() -> str:
    value = os.getenv("DEVCREW_SANDBOX", "off").strip().lower()
    if value not in ("docker", "off"):
        raise SandboxError(f"unknown DEVCREW_SANDBOX value {value!r}: use 'docker' or 'off'")
    return value


def _docker(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["docker", *args], capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout)
    except FileNotFoundError:
        raise SandboxError("the 'docker' command was not found (is Docker Desktop installed?)")
    except subprocess.TimeoutExpired:
        raise SandboxError(f"'docker {args[0]}' timed out")


def ensure_available():
    """Cheap preflight, cached for a minute. A stopped daemon must not look like a failing test."""
    global _available_until
    if time.time() < _available_until:
        return
    r = _docker(["info", "--format", "{{.ServerVersion}}"], timeout=30)
    if r.returncode != 0:
        raise SandboxError("Docker is not running or not reachable (start Docker Desktop). Details: "
                           + (r.stderr or r.stdout).strip()[:200])
    _available_until = time.time() + 60


def image_tag(requirements: Path) -> str:
    h = hashlib.sha1()
    h.update(DOCKERFILE.read_bytes().replace(b"\r\n", b"\n"))
    h.update(requirements.read_bytes().replace(b"\r\n", b"\n") if requirements.exists() else b"")
    return f"{IMAGE_REPO}:{h.hexdigest()[:10]}"


def ensure_image(workspace: Path) -> str:
    """Build the image on first use (needs network for pip); later runs reuse it. Rebuilds when the
    workspace's requirements.txt or the Dockerfile change."""
    req = workspace / "requirements.txt"
    tag = image_tag(req)
    if _docker(["image", "inspect", tag]).returncode == 0:
        return tag
    print(f"[sandbox] building image {tag} (one-time for these requirements; needs network for pip)...")
    with tempfile.TemporaryDirectory(prefix="devcrew-build-") as ctx:
        shutil.copy(DOCKERFILE, Path(ctx) / "Dockerfile")
        text = req.read_text(encoding="utf-8") if req.exists() else "pytest\n"
        (Path(ctx) / "requirements.txt").write_text(text, encoding="utf-8")
        r = _docker(["build", "-q", "-t", tag, ctx], timeout=900)
    if r.returncode != 0:
        raise SandboxError("image build failed: " + (r.stderr or r.stdout).strip()[-400:])
    return tag


def run_in_container(workspace: Path, command: list[str], timeout: int = 60) -> tuple[int, str]:
    """Run `command` in a fresh container with a throwaway copy of `workspace`. Returns (exit_code, output).
    Exit code 124 means the time limit was hit (the process was killed)."""
    ensure_available()
    image = ensure_image(workspace)
    src = str(workspace.resolve())
    if "," in src:
        raise SandboxError("the workspace path contains a comma, which docker --mount cannot express")
    name = f"devcrew-{uuid.uuid4().hex[:8]}"
    args = ["run", "--rm", "--name", name,
            "--network", "none",
            "--memory", LIMITS["memory"], "--memory-swap", LIMITS["memory"],
            "--cpus", LIMITS["cpus"], "--pids-limit", LIMITS["pids"],
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only",
            "--tmpfs", f"/tmp:rw,noexec,nosuid,size={LIMITS['tmp_tmpfs']}",
            "--tmpfs", f"/work:rw,nosuid,size={LIMITS['work_tmpfs']},uid=10001,gid=10001",
            "--mount", f"type=bind,source={src},target=/ws,readonly",
            "-w", "/work", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "HOME=/tmp",
            image, "sh", "-c", f'cp -R /ws/. /work/ && exec timeout -k 5 {int(timeout)} "$@"', "sh", *command]
    try:
        r = subprocess.run(["docker", *args], capture_output=True, encoding="utf-8", errors="replace",
                           timeout=timeout + 40)
    except FileNotFoundError:
        raise SandboxError("the 'docker' command was not found (is Docker Desktop installed?)")
    except subprocess.TimeoutExpired:
        _docker(["kill", name], timeout=20)
        return 124, f"timed out after {timeout}s (container killed)"
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode == 125:  # docker itself failed to start the container
        raise SandboxError("docker run failed: " + out.strip()[-300:])
    return r.returncode, out


def run_pytest(workspace: Path, target: str | None, timeout: int = 60) -> tuple[int, str]:
    cmd = ["python", "-m", "pytest", "-q", "--tb=short", "-rfEs", "-p", "no:cacheprovider"]
    if target:
        cmd.append(target)
    return run_in_container(workspace, cmd, timeout)
