"""The 'company': Lead writes a spec, Dev implements, QA tests, Security reviews, Red team attacks.
Loop until every gate passes or we give up and escalate to the human.

Key design choices:
- Verdicts come from real tools (pytest, bandit, pip-audit), NOT from what an agent claims.
- Agents talk through artifacts (spec, summaries, test output, scanner output), each with a fresh context.
- Security FAILS CLOSED: an unusable or incomplete security review escalates to the human.
- Progress is checkpointed to traces/last_run.json, so after a provider failure `--resume`
  continues instead of paying for the finished steps again.
"""
import json
import re
import subprocess

from core.agent import TRACE_DIR, Trace, run_agent
from core.roles import load_role
from core.security import BLOCKING, changed_files, evaluate, fmt_finding, lint_exploit_tests, parse_findings, run_bandit, run_pip_audit
from core.tools import Workspace

STATE_FILE = TRACE_DIR / "last_run.json"


def _run(role_name: str, task: str, ws: Workspace) -> str:
    role = load_role(role_name)
    print(f"\n===== {role.name.upper()} =====")
    return run_agent(role.name, role.prompt, task, ws, role.tools, max_turns=role.max_turns)


def _save(state: dict):
    TRACE_DIR.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _security_stage(spec: str, ws: Workspace, trace: Trace, audit_deps: bool = True) -> tuple[str, str, list[str]]:
    """Run scanners, let the security agent triage, then judge. Returns (verdict, info, notes)."""
    raw, bandit_note = run_bandit(ws)
    deps = run_pip_audit(ws) if audit_deps else "dependency audit skipped (benchmark run)"
    if raw is None:
        print(f"[orchestrator] WARNING: {bandit_note}")
        bandit_text = f"UNAVAILABLE: {bandit_note}"
    else:
        bandit_text = json.dumps(raw, indent=2) if raw else "no findings"
        highs = sum(1 for r in raw if r["severity"] in ("HIGH", "CRITICAL"))
        print(f"[orchestrator] bandit: {len(raw)} finding(s), {highs} high")
    print(f"[orchestrator] pip-audit: {(deps.splitlines() or [''])[0][:150]}")
    task = (f"Specification:\n{spec}\n\nChanged files (git status):\n{changed_files(ws)}\n\n"
            f"bandit results:\n{bandit_text}\n\npip-audit results:\n{deps}\n\n"
            "Triage every scanner finding, review the changed files, and report.")
    report = _run("sec", task, ws)
    verdict, info, notes = evaluate(report, raw)
    if raw is None:  # a skipped scan must be visible in the final summary, not just mid-run
        notes.insert(0, f"SCANNER DID NOT RUN: {bandit_note}")
    if "skipped" in deps:
        notes.insert(0, f"DEPENDENCY AUDIT DID NOT RUN: {deps}")
    trace.log("security", verdict=verdict, info=info, notes=notes, bandit=raw, deps=deps, report=report)
    print(f"\n[orchestrator] security verdict: {verdict}")
    return verdict, info, notes


MIN_ATTACK_CASES = 4


def _attack_count(pytest_output: str) -> int:
    """How many attack cases actually ran, read from pytest's summary line (passed + failed + errors)."""
    last = next((ln for ln in reversed(pytest_output.splitlines()) if ln.strip()), "")
    return sum(int(n) for n, _ in re.findall(r"(\d+) (passed|failed|errors?)", last))


def _skip_count(pytest_output: str) -> int:
    last = next((ln for ln in reversed(pytest_output.splitlines()) if ln.strip()), "")
    m = re.search(r"(\d+) skipped", last)
    return int(m.group(1)) if m else 0


def _clip(text: str, limit: int = 2500) -> str:
    return text if len(text) <= limit else text[: limit // 2] + "\n...[clipped]...\n" + text[-limit // 2:]


def _redteam_stage(spec: str, ws: Workspace, trace: Trace) -> tuple[str, str, list[str]]:
    """Red team writes exploit tests; the verdict is a real pytest run of tests/security."""
    task = (f"Specification:\n{spec}\n\nChanged files (git status):\n{changed_files(ws)}\n\n"
            "Attack the change: write exploit tests in tests/security/, run them, and report.")
    report = _run("red", task, ws)
    code, out = ws.pytest("tests/security")  # ground truth
    if code == 7:
        raise RuntimeError("Sandbox unavailable: " + out[:300])
    summary = next((ln for ln in reversed(out.splitlines()) if ln.strip()), "")
    trace.log("redteam", pytest_exit=code, output=out, report=report)
    cases = _attack_count(out)
    thin = " THIN COVERAGE: fewer than %d attack cases, consider rerunning." % MIN_ATTACK_CASES if cases < MIN_ATTACK_CASES else ""
    print(f"\n[orchestrator] red-team exploit tests exit code: {code} | attack cases run: {cases}")
    trace.log("redteam_coverage", cases=cases)
    quality = lint_exploit_tests(ws)
    skipped = _skip_count(out)
    if skipped:
        quality.append(f"{skipped} exploit test(s) were SKIPPED: a skipped attack proves nothing")
    for q in quality:
        print(f"[orchestrator] red-team test quality: {q}")
    trace.log("redteam_quality", notes=quality)
    findings = parse_findings(report)
    if code in (2, 3, 4, 6):
        return "inconclusive", f"The red-team tests could not run (pytest exit {code}):\n{out[-800:]}", []
    if code == 1:  # failing exploit tests = proven vulnerabilities
        return "fix", ("Red-team exploit tests FAIL, which means real vulnerabilities. "
                       "Fix the SOURCE so they pass. Do not touch tests.\n\n"
                       f"Red-team report:\n{report}\n\nActual pytest output:\n{out}"), []
    # code is 0 (all exploit tests defended) or 5 (none written). Tests alone must not hide the agent's findings.
    if findings is None:
        return "inconclusive", "The red-team report had no parseable findings block, so a green test run cannot be trusted.", []
    unproven = [f for f in findings if str(f.get("severity", "")).upper() in BLOCKING]
    if unproven:
        return "fix", ("The red team reports high-severity issue(s) it could NOT prove with a failing test. "
                       "Treat them as real unless you can show they are not, and fix the SOURCE:\n"
                       + "\n".join(fmt_finding(f) for f in unproven)
                       + f"\n\nRed-team report:\n{report}"), []
    notes = [f"ADVISORY (red team) {fmt_finding(f)}" for f in findings]
    if code == 5:
        notes.insert(0, "RED TEAM wrote no exploit tests: check that this is plausible for this change")
    else:
        notes.insert(0, f"RED TEAM: every exploit test was defended ({summary}).{thin}")
    return "pass", "", notes + [f"QUALITY {q}" for q in quality]


def run_redteam_only(ws: Workspace) -> bool:
    """Attack the code as it is now (no Lead/Dev/QA). Handy for calibration and evals with planted bugs."""
    trace = Trace("redteam")
    try:
        verdict, info, notes = _redteam_stage("(no spec: review the existing code)", ws, trace)
    except RuntimeError as e:
        print(f"\nSTOPPED: {e}")
        return False
    print(f"\nRED TEAM VERDICT: {'VULNERABILITIES FOUND' if verdict == 'fix' else verdict.upper()}")
    for n in notes:
        print("  - " + n)
    if verdict != "pass":
        print(_clip(info))
    print("\nExploit tests are in tests/security/. Keep them (git add) or discard (git clean -fd target_repo/tests/security).")
    return verdict == "pass"


def run_crew(request: str | None, ws: Workspace, max_rounds: int = 3,
             resume: bool = False, security: bool = True, redteam: bool = True) -> bool:
    trace = Trace("crew")
    state = {"request": request, "spec": None, "round": 1, "dev_summary": None, "feedback": ""}
    if resume:
        if not STATE_FILE.exists():
            print("Nothing to resume (traces/last_run.json not found).")
            return False
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        print(f"Resuming: round {state['round']}, "
              f"{'QA' if state['dev_summary'] else 'Dev'} is next. Request: {state['request']}")
    trace.log("start", request=state["request"], max_rounds=max_rounds, resumed=resume, security=security, redteam=redteam)

    try:
        if not state["spec"]:
            state["spec"] = _run("lead", f"Feature request:\n{state['request']}", ws)
            _save(state)
        spec = state["spec"]

        for rnd in range(state["round"], max_rounds + 1):
            state["round"] = rnd
            print(f"\n########## ROUND {rnd}/{max_rounds} ##########")
            if not state["dev_summary"]:
                dev_task = f"Specification:\n{spec}\n"
                if state["feedback"]:
                    dev_task += ("\nFeedback from the previous round (QA or security). "
                                 f"Fix the source code:\n{state['feedback']}\n")
                state["dev_summary"] = _run("dev", dev_task, ws)
                _save(state)

            qa_task = (f"Specification:\n{spec}\n\nDeveloper summary:\n{state['dev_summary']}\n\n"
                       "Write tests for uncovered acceptance criteria, run them, and report.")
            qa_report = _run("qa", qa_task, ws)

            code, output = ws.pytest()  # ground truth
            if code == 7:  # sandbox unavailable: nothing ran, so this says nothing about the code
                raise RuntimeError("Sandbox unavailable: " + output[:300])
            trace.log("round", round=rnd, pytest_exit=code, dev=state["dev_summary"], qa=qa_report, output=output)
            print(f"\n[orchestrator] pytest exit code: {code}")
            if code != 0:
                state["feedback"] = f"QA report:\n{qa_report}\n\nActual pytest output:\n{output}"
                state["dev_summary"] = None
                _save(state)
                continue

            notes: list[str] = []
            if security:
                verdict, info, notes = _security_stage(spec, ws, trace)
                if verdict == "inconclusive":
                    print(f"\nESCALATING TO HUMAN: security review inconclusive. {info}")
                    trace.log("end", result="security_inconclusive", rounds=rnd, info=info)
                    _show_changes(ws)
                    return False
                if verdict == "fix":
                    state["feedback"] = info
                    state["dev_summary"] = None
                    _save(state)
                    continue
                if redteam:
                    rverdict, rinfo, rnotes = _redteam_stage(spec, ws, trace)
                    if rverdict == "inconclusive":
                        print(f"\nESCALATING TO HUMAN: red-team stage inconclusive. {rinfo}")
                        trace.log("end", result="redteam_inconclusive", rounds=rnd, info=rinfo)
                        _show_changes(ws)
                        return False
                    if rverdict == "fix":
                        state["feedback"] = rinfo
                        state["dev_summary"] = None
                        _save(state)
                        continue
                    notes += rnotes

            print("\nALL CHECKS PASS. Ready for human review.")
            if notes:
                print("\nSecurity notes for you to double-check:")
                for n in notes:
                    print("  - " + n)
            _show_changes(ws)
            trace.log("end", result="pass", rounds=rnd, notes=notes)
            STATE_FILE.unlink(missing_ok=True)
            return True
    except RuntimeError as e:  # provider trouble: keep progress, tell the human how to continue
        trace.log("end", result="provider_error", error=str(e))
        print(f"\nSTOPPED: {e}")
        if state["spec"]:
            print("Progress is saved. Continue later with:  python main.py --resume")
        else:
            print("No step had finished yet, so just run the same command again.")
        _show_changes(ws)
        return False

    print("\nESCALATING TO HUMAN: checks still failing after max rounds.")
    print(state["feedback"][-1500:])
    _show_changes(ws)
    trace.log("end", result="escalated", rounds=max_rounds)
    return False


def _show_changes(ws: Workspace):
    try:
        r = subprocess.run(["git", "status", "--short", "."], cwd=ws.root, capture_output=True, text=True)
        print("\nChanged files (git status):\n" + (r.stdout.strip() or "(none)"))
        print("\nReview with `git diff`. Keep with `git commit`, or discard with `git restore . ; git clean -fd target_repo`.")
    except Exception:
        pass
