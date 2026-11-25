"""DevCrew entry point.

    python main.py "Add a /health endpoint returning {'status': 'ok'}"          # full crew (lead -> dev -> qa -> security)
    python main.py "Add a /health endpoint ..." --solo                           # phase 1: one agent
    python main.py --resume                                                      # continue after a provider failure
    python main.py --redteam-only                                                # attack the code as it is now
"""
import argparse
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from core.agent import run_agent  # noqa: E402  (after load_dotenv so env vars are set)
from core.orchestrator import run_crew, run_redteam_only  # noqa: E402
from core.roles import load_role  # noqa: E402
from core.tools import Workspace  # noqa: E402

ROOT = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description="DevCrew: an AI software team")
    ap.add_argument("task", nargs="?", help="What you want built (omit with --resume)")
    ap.add_argument("--workdir", default=str(ROOT / "target_repo"))
    ap.add_argument("--rounds", type=int, default=3, help="Max dev<->QA rounds before escalating to you")
    ap.add_argument("--solo", action="store_true", help="Use a single developer agent instead of the crew")
    ap.add_argument("--resume", action="store_true", help="Continue the last crew run after a provider failure")
    ap.add_argument("--skip-security", action="store_true", help="Skip the security review AND red team (saves model calls)")
    ap.add_argument("--skip-redteam", action="store_true", help="Skip only the red-team exploit tests")
    ap.add_argument("--redteam-only", action="store_true", help="Just attack the current code (no Lead/Dev/QA)")
    args = ap.parse_args()
    if not args.task and not args.resume and not args.redteam_only:
        ap.error("give a task, or use --resume")

    ws = Workspace(args.workdir)
    if args.redteam_only:
        run_redteam_only(ws)
    elif args.solo:
        role = load_role("solo")
        run_agent(role.name, role.prompt, args.task, ws, role.tools, max_turns=role.max_turns)
    else:
        run_crew(args.task, ws, max_rounds=args.rounds, resume=args.resume, security=not args.skip_security, redteam=not args.skip_redteam)


if __name__ == "__main__":
    main()
