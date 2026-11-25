"""Security stage helpers: run real scanners, and judge the security agent's report.

Design: scanners (bandit, pip-audit) produce evidence; the security agent triages it;
the orchestrator makes the final call and FAILS CLOSED:
  - unparseable report        -> inconclusive (escalate to human)
  - scanner HIGH not triaged  -> inconclusive (the agent skipped evidence)
  - confirmed HIGH/CRITICAL   -> send back to the developer
  - HIGH dismissed as false positive -> allowed, but listed for the human to double-check
"""
import json
import re
import subprocess
import sys

from core.tools import Workspace

BLOCKING = {"CRITICAL", "HIGH"}


def run_bandit(ws: Workspace) -> tuple[list[dict] | None, str]:
    """Returns (findings, note). findings is None if bandit could not run."""
    try:
        r = subprocess.run(
            [sys.executable, "-m", "bandit", "-r", ".", "-x", "./tests,./.venv", "-f", "json", "-q"],
            cwd=ws.root, capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        return None, "bandit timed out"
    if "No module named bandit" in r.stderr:
        return None, "bandit is not installed (run: pip install bandit)"
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None, f"bandit output not parseable: {(r.stderr or r.stdout)[:300]}"
    findings = [{
        "test_id": f.get("test_id"), "severity": str(f.get("issue_severity", "")).upper(),
        "confidence": f.get("issue_confidence"), "file": str(f.get("filename", "")).replace("\\", "/"),
        "line": f.get("line_number"), "issue": f.get("issue_text"), "code": (f.get("code") or "")[:200],
    } for f in data.get("results", [])]
    return findings, ""


def run_pip_audit(ws: Workspace) -> str:
    """Returns a human-readable summary. Never raises: a missing audit is a note, not a crash."""
    if not (ws.root / "requirements.txt").exists():
        return "no requirements.txt, dependency audit skipped"
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pip_audit", "-r", "requirements.txt", "-f", "json", "--progress-spinner", "off"],
            cwd=ws.root, capture_output=True, text=True, timeout=240,
        )
    except subprocess.TimeoutExpired:
        return "pip-audit timed out, dependency audit skipped"
    if "No module named pip_audit" in r.stderr:
        return "pip-audit is not installed (run: pip install pip-audit), dependency audit skipped"
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return f"pip-audit failed, dependency audit skipped: {(r.stderr or r.stdout)[:300]}"
    lines = []
    for dep in data.get("dependencies", []):
        for v in dep.get("vulns", []):
            lines.append(f"{dep.get('name')} {dep.get('version')}: {v.get('id')} (fix versions: {v.get('fix_versions')})")
    return "\n".join(lines) or "pip-audit: no known vulnerabilities in requirements.txt"


def changed_files(ws: Workspace) -> str:
    """Files that differ from the last commit (so commit before each run!)."""
    try:
        r = subprocess.run(["git", "status", "--short", "--untracked-files=all", "."],
                           cwd=ws.root, capture_output=True, text=True, timeout=30)
        lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
    except Exception:
        lines = []
    src = [ln for ln in lines if not ln[3:].replace("\\", "/").startswith("tests/")]
    return "\n".join(src) or "(could not detect changes: review all source files)"


def parse_findings(report: str) -> list[dict] | None:
    """Pull the last JSON block out of the agent's report. None means unparseable."""
    candidates = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", report, re.S)
    if not candidates:
        i = report.rfind('{"findings"')
        if i != -1:
            candidates = [report[i:]]
    for text in reversed(candidates):
        try:
            data = json.loads(text)
            if isinstance(data, dict) and isinstance(data.get("findings"), list):
                return [f for f in data["findings"] if isinstance(f, dict)]
        except json.JSONDecodeError:
            continue
    return None


def _sev(f: dict) -> str:
    return str(f.get("severity", "")).upper()


def _fmt(f: dict) -> str:
    return (f"[{_sev(f)}] {f.get('file')}:{f.get('line')} {f.get('title') or f.get('id')} "
            f"- {f.get('reason') or f.get('root_cause', '')} Fix: {f.get('fix', 'n/a')}")


fmt_finding = _fmt


def evaluate(report: str, raw_bandit: list[dict] | None) -> tuple[str, str, list[str]]:
    """Returns (verdict, info, notes). verdict is 'pass' | 'fix' | 'inconclusive'."""
    findings = parse_findings(report)
    if findings is None:
        return "inconclusive", "The security report had no parseable JSON findings block.", []

    # Ground truth: every HIGH scanner finding must have been triaged by the agent.
    reported = {(str(f.get("id", "")).upper(), str(f.get("file", "")).replace("\\", "/").split("/")[-1]) for f in findings}
    unaddressed = [r for r in (raw_bandit or []) if r["severity"] in BLOCKING
                   and (str(r["test_id"]).upper(), r["file"].split("/")[-1]) not in reported]
    if unaddressed:
        names = ", ".join(f"{u['test_id']} at {u['file']}:{u['line']}" for u in unaddressed)
        return "inconclusive", f"The security agent did not triage HIGH scanner findings: {names}", []

    confirmed = [f for f in findings if f.get("status") == "confirmed" and _sev(f) in BLOCKING]
    notes = [f"DISMISSED {_fmt(f)}" for f in findings if f.get("status") == "false_positive" and _sev(f) in BLOCKING]
    notes += [f"ADVISORY {_fmt(f)}" for f in findings
              if f.get("status") == "confirmed" and _sev(f) not in BLOCKING]
    if confirmed:
        return "fix", "Security findings to fix:\n" + "\n".join(_fmt(f) for f in confirmed), notes
    return "pass", "", notes
