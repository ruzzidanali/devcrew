"""Prove the sandbox isolation claims on YOUR machine. Needs Docker Desktop running.

    python sandbox/selftest.py

Each check runs a tiny program inside the container and verifies the result. The first run builds the image
(needs network); expect about a minute. Any FAIL means a claim in the README is not true on your setup.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import sandbox  # noqa: E402

NET = ("import socket\ntry:\n    socket.create_connection(('1.1.1.1', 53), timeout=3)\n    print('REACHED')\n"
       "except OSError:\n    print('BLOCKED')")
RO = "try:\n    open('/ws/marker.txt', 'w').write('x')\n    print('WROTE')\nexcept OSError:\n    print('READONLY')"
RM = "import os\nos.remove('/work/marker.txt')\nprint('DELETED_COPY')"
UID = "import os\nprint(os.getuid())"
ROOTFS = "try:\n    open('/usr/local/evil', 'w').write('x')\n    print('WROTE')\nexcept OSError:\n    print('READONLY')"
MEM = "x = b'x' * (900 * 1024 * 1024)\nprint('ALLOCATED')"
SLEEP = "import time\ntime.sleep(60)"


def py(code: str) -> list[str]:
    return ["python", "-c", code]


def build_checks(marker: Path):
    return [
        ("no network access", py(NET), 20, lambda c, o: "BLOCKED" in o and "REACHED" not in o),
        ("repo is mounted read-only", py(RO), 20,
         lambda c, o: "READONLY" in o and marker.read_text() == "original"),
        ("changes land in a throwaway copy", py(RM), 20, lambda c, o: "DELETED_COPY" in o and marker.exists()),
        ("runs as a non-root user", py(UID), 20, lambda c, o: o.strip().endswith("10001")),
        ("root filesystem is read-only", py(ROOTFS), 20, lambda c, o: "READONLY" in o),
        ("memory is capped (512 MB)", py(MEM), 60, lambda c, o: c != 0 and "ALLOCATED" not in o),
        ("runaway process is killed on timeout", py(SLEEP), 5, lambda c, o: c == 124),
    ]


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="devcrew-selftest-") as d:
        ws = Path(d)
        (ws / "marker.txt").write_text("original")
        (ws / "requirements.txt").write_text((ROOT / "target_repo" / "requirements.txt").read_text())
        failures = 0
        print("DevCrew sandbox self-test\n")
        for name, cmd, timeout, ok in build_checks(ws / "marker.txt"):
            t0 = time.time()
            try:
                code, out = sandbox.run_in_container(ws, cmd, timeout)
                passed = bool(ok(code, out))
                detail = "" if passed else f"  (exit {code}, output: {out.strip()[-120:]!r})"
            except sandbox.SandboxError as e:
                passed, detail = False, f"  (sandbox error: {e})"
            failures += not passed
            print(f"  {'PASS' if passed else 'FAIL'}  {name:<40} {time.time() - t0:4.1f}s{detail}")
        time.sleep(2)
        left = subprocess.run(["docker", "ps", "-q", "--filter", "name=devcrew-"], capture_output=True, text=True).stdout.split()
        print(f"  {'PASS' if not left else 'FAIL'}  no containers left running")
        failures += bool(left)
    print("\n" + ("All checks passed." if not failures else f"{failures} check(s) FAILED."))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
