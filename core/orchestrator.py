"""The 'company': Lead writes a spec, Dev implements, QA tests. Loop until tests pass or we give up.

Key design choice: the verdict comes from a real pytest run done by the orchestrator,
NOT from what any agent claims. Agents talk to each other through artifacts (spec, summaries,
test output), each with a fresh context.
"""
import subprocess

from core.agent import Trace, run_agent
from core.roles import load_role
from core.tools import Workspace


def _run(role_name: str, task: str, ws: Workspace) -> str:
    role = load_role(role_name)
    print(f"\n===== {role.name.upper()} =====")
    return run_agent(role.name, role.prompt, task, ws, role.tools, max_turns=role.max_turns)


def run_crew(request: str, ws: Workspace, max_rounds: int = 3) -> bool:
    trace = Trace("crew")
    trace.log("start", request=request, max_rounds=max_rounds)

    spec = _run("lead", f"Feature request:\n{request}", ws)
    trace.log("spec", spec=spec)

    feedback = ""
    for rnd in range(1, max_rounds + 1):
        print(f"\n########## ROUND {rnd}/{max_rounds} ##########")
        dev_task = f"Specification:\n{spec}\n"
        if feedback:
            dev_task += f"\nQA feedback from the previous round. Fix the source code:\n{feedback}\n"
        dev_summary = _run("dev", dev_task, ws)

        qa_task = (f"Specification:\n{spec}\n\nDeveloper summary:\n{dev_summary}\n\n"
                   "Write tests for uncovered acceptance criteria, run them, and report.")
        qa_report = _run("qa", qa_task, ws)

        code, output = ws.pytest()  # ground truth
        trace.log("round", round=rnd, pytest_exit=code, dev=dev_summary, qa=qa_report, output=output)
        print(f"\n[orchestrator] pytest exit code: {code}")
        if code == 0:
            print("\nALL TESTS PASS. Ready for human review.")
            _show_changes(ws)
            trace.log("end", result="pass", rounds=rnd)
            return True
        feedback = f"QA report:\n{qa_report}\n\nActual pytest output:\n{output}"

    print("\nESCALATING TO HUMAN: tests still failing after max rounds.")
    print(feedback[-1500:])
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
