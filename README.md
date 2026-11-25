# DevCrew

An AI software team (developer, QA, security, ...) built from scratch in Python.
You act as the CEO: agents do the work, you approve the merge.

## Status: Phase 5 - Lead / Developer / QA / Security crew

- [x] Agent loop (model -> tools -> results -> repeat)
- [x] Workspace-confined file tools + shell tool
- [x] Least-privilege enforcement per role
- [x] JSONL traces with token counts
- [ ] Phase 2: Docker sandbox
- [x] Phase 3: Role system (Lead, Dev, QA) defined in `agents/*.md`
- [x] Phase 4 (basic): QA loop grounded in a real pytest run, capped at N rounds
- [x] Phase 5: Security agent (bandit + pip-audit evidence, agent triage, fail-closed verdict)
- [x] Phase 5b: Red-team agent whose findings are failing exploit tests in `tests/security/`
- [ ] Phase 6: Orchestrator state machine + human approval
- [ ] Phase 7: Trace viewer / observability
- [ ] Phase 8: Eval benchmark

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r target_repo/requirements.txt
copy .env.example .env      # Windows (use cp on Mac/Linux); then add your free key
python -m pytest target_repo -q   # sanity check: should pass
```

## Free LLM options

DevCrew talks to any OpenAI-compatible API. In `.env` choose Gemini (free tier, no card),
Groq (free tier), or Ollama (local). Free tiers have rate limits and may log prompts,
so never send secrets or private code. Weaker models make more tool-calling mistakes;
that is a good thing to document in your failure analysis.

## Run

```bash
python main.py "Add a /health endpoint returning {'status': 'ok'}"          # full crew
python main.py "Add a /health endpoint ..." --solo
python main.py --resume                       # continue after a provider failure
python main.py "..." --skip-security           # save model calls                          # single agent
```

Watch the agent explore, edit, and run tests. Then inspect `traces/*.jsonl`
and `git diff` in `target_repo/` (init a git repo there first so you can review/revert).

## Safety (phase 1)

- File tools cannot escape the workspace directory.
- `run_shell` runs on your machine (60s timeout, output truncated). Use a throwaway repo
  until phase 2 adds the Docker sandbox.
- Each role may only call tools on its allow-list; the loop enforces it, not just the prompt.
- Turn cap prevents runaway loops.

## Design decisions

- **Least privilege by tool:** Lead is read-only, Dev can write source but not `tests/`, QA can write `tests/` but not source.
- **Ground-truth verdicts:** the orchestrator runs pytest itself; agent claims are never trusted.
- **Artifacts, not chat:** spec, summaries and test output are passed between agents, each with a fresh context.
- **Security fails closed:** scanners produce evidence, the security agent triages it, and the orchestrator blocks on confirmed HIGH findings or escalates if the review is unparseable or skips a scanner HIGH.
- **Executable security evidence:** the red team can only write exploit tests (`tests/security/`), and a failing exploit test is the finding. QA cannot edit those tests, and Dev cannot edit any tests.
- **Capped loop + human gate:** at most N dev/QA rounds, then escalation; nothing is committed automatically.

- **Provider-agnostic:** OpenAI-compatible API, so the same loop runs on Gemini, Groq, Ollama or paid models.
- **Plain loop, no framework:** the whole agent is ~80 lines, so every behaviour is inspectable.
- **Tool errors go back to the model** as `is_error` results so it can self-correct.
- **Trace everything:** every tool call and token count is logged from day one.
