"""DevCrew entry point.

    python main.py "Add a /health endpoint returning {'status': 'ok'}"          # full crew (lead -> dev -> qa)
    python main.py "Add a /health endpoint ..." --solo                           # phase 1: one agent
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
    ap.add_argument("task", help="What you want built")
    ap.add_argument("--workdir", default=str(ROOT / "target_repo"))
    ap.add_argument("--rounds", type=int, default=3, help="Max dev<->QA rounds before escalating to you")
    ap.add_argument("--solo", action="store_true", help="Use a single developer agent instead of the crew")
    args = ap.parse_args()

    ws = Workspace(args.workdir)
    if args.solo:
        role = load_role("solo")
        run_agent(role.name, role.prompt, args.task, ws, role.tools, max_turns=role.max_turns)
    else:
        run_crew(args.task, ws, max_rounds=args.rounds)


if __name__ == "__main__":
    main()
