"""The 'company': Lead writes a spec, Dev implements, QA tests. Loop until tests pass or we give up.

Key design choices:
- The verdict comes from a real pytest run done by the orchestrator, NOT from what any agent claims.
- Agents talk through artifacts (spec, summaries, test output), each with a fresh context.
- Progress is checkpointed to traces/last_run.json, so if the provider fails (rate limits, outages)
  you can continue with `--resume` instead of paying for the finished steps again.
"""
import json
import subprocess

from core.agent import TRACE_DIR, Trace, run_agent
from core.roles import load_role
from core.tools import Workspace

STATE_FILE = TRACE_DIR / "last_run.json"


def _run(role_name: str, task: str, ws: Workspace) -> str:
    role = load_role(role_name)
    print(f"\n===== {role.name.upper()} =====")
    return run_agent(role.name, role.prompt, task, ws, role.tools, max_turns=role.max_turns)


def _save(state: dict):
    TRACE_DIR.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def run_crew(request: str | None, ws: Workspace, max_rounds: int = 3, resume: bool = False) -> bool:
    trace = Trace("crew")
    state = {"request": request, "spec": None, "round": 1, "dev_summary": None, "feedback": ""}
    if resume:
        if not STATE_FILE.exists():
            print("Nothing to resume (traces/last_run.json not found).")
            return False
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        print(f"Resuming: round {state['round']}, "
              f"{'QA' if state['dev_summary'] else 'Dev'} is next. Request: {state['request']}")
    trace.log("start", request=state["request"], max_rounds=max_rounds, resumed=resume)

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
                    dev_task += f"\nQA feedback from the previous round. Fix the source code:\n{state['feedback']}\n"
                state["dev_summary"] = _run("dev", dev_task, ws)
                _save(state)

            qa_task = (f"Specification:\n{spec}\n\nDeveloper summary:\n{state['dev_summary']}\n\n"
                       "Write tests for uncovered acceptance criteria, run them, and report.")
            qa_report = _run("qa", qa_task, ws)

            code, output = ws.pytest()  # ground truth
            trace.log("round", round=rnd, pytest_exit=code, dev=state["dev_summary"], qa=qa_report, output=output)
            print(f"\n[orchestrator] pytest exit code: {code}")
            if code == 0:
                print("\nALL TESTS PASS. Ready for human review.")
                _show_changes(ws)
                trace.log("end", result="pass", rounds=rnd)
                STATE_FILE.unlink(missing_ok=True)
                return True
            state["feedback"] = f"QA report:\n{qa_report}\n\nActual pytest output:\n{output}"
            state["dev_summary"] = None
            _save(state)
    except RuntimeError as e:  # provider trouble: keep progress, tell the human how to continue
        trace.log("end", result="provider_error", error=str(e))
        print(f"\nSTOPPED: {e}")
        print("Progress is saved. Continue later with:  python main.py --resume")
        _show_changes(ws)
        return False

    print("\nESCALATING TO HUMAN: tests still failing after max rounds.")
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
