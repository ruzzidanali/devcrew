"""Phase 1 entry point: run a single developer agent against a workspace.

Usage:
    python main.py "Add a /health endpoint that returns {'status': 'ok'} and a test for it"
"""
import argparse
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from core.agent import run_agent  # noqa: E402  (after load_dotenv so env vars are set)
from core.tools import Workspace  # noqa: E402

ROOT = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description="DevCrew - phase 1: single developer agent")
    ap.add_argument("task", help="What you want built")
    ap.add_argument("--workdir", default=str(ROOT / "target_repo"))
    ap.add_argument("--max-turns", type=int, default=15)
    args = ap.parse_args()

    system_prompt = (ROOT / "agents" / "dev.md").read_text(encoding="utf-8")
    ws = Workspace(args.workdir)
    run_agent(
        role="dev",
        system_prompt=system_prompt,
        task=args.task,
        workspace=ws,
        tool_names=["list_files", "read_file", "write_file", "run_shell"],
        max_turns=args.max_turns,
    )


if __name__ == "__main__":
    main()
