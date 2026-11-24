"""DevCrew entry point.

    python main.py "Add a /health endpoint returning {'status': 'ok'}"          # full crew (lead -> dev -> qa -> security)
    python main.py "Add a /health endpoint ..." --solo                           # phase 1: one agent
    python main.py --resume                                                      # continue after a provider failure
"""
import argparse
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from core.agent import run_agent  # noqa: E402  (after load_dotenv so env vars are set)
from core.orchestrator import run_crew  # noqa: E402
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
    ap.add_argument("--skip-security", action="store_true", help="Skip the security stage (saves model calls)")
    args = ap.parse_args()
    if not args.task and not args.resume:
        ap.error("give a task, or use --resume")

    ws = Workspace(args.workdir)
    if args.solo:
        role = load_role("solo")
        run_agent(role.name, role.prompt, args.task, ws, role.tools, max_turns=role.max_turns)
    else:
        run_crew(args.task, ws, max_rounds=args.rounds, resume=args.resume, security=not args.skip_security)


if __name__ == "__main__":
    main()
