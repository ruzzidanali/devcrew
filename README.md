# DevCrew

An AI software team built from scratch in Python: a **Lead**, a **Developer**, a **QA engineer**, a **Security reviewer** and a **Red team** work on a real codebase, and a human approves the merge. The point of the project is not the agents. It is the *controls around them*: least-privilege tools, verdicts taken from real tools instead of agent claims, and a benchmark that measures how often the team is actually right.

Built as a learning project on a free LLM tier (Gemini via an OpenAI-compatible API), developed on Windows with Python 3.14. No agent framework: the whole loop is plain Python so every behaviour can be inspected.

## How it works

```mermaid
flowchart LR
  R[Request] --> L[Lead writes a spec]
  L --> D[Developer writes source]
  D --> Q[QA writes tests]
  Q --> P{pytest passes?}
  P -- no --> D
  P -- yes --> S[Security: bandit + pip-audit + agent triage]
  S --> V{confirmed HIGH?}
  V -- yes --> D
  V -- no --> RT[Red team writes exploit tests]
  RT --> W{exploit fails, or unproven HIGH?}
  W -- yes --> D
  W -- no --> H[Human review: git diff, commit]
```

Each loop is capped (3 rounds by default). When it runs out, or a stage cannot give a usable answer, the run **escalates to the human** instead of guessing. Nothing is committed automatically.

| Role | Can read | Can write | Cannot |
|---|---|---|---|
| Lead | repo | nothing | edit anything |
| Developer | repo | source files | touch any test |
| QA | repo | `tests/` (not `tests/security/`) | edit source |
| Security | repo, scanner output | nothing | edit anything |
| Red team | repo | `tests/security/` only | edit source or other tests |

These permissions are enforced **in code** (the tool layer refuses the write), not just in prompts. I learned why the hard way: see the failure log.

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r target_repo/requirements.txt
copy .env.example .env          # add a free Gemini key, pick one provider block; add DEVCREW_SANDBOX=docker (recommended)
python -m pytest target_repo -q # sanity check
```

Providers: any OpenAI-compatible endpoint (Gemini free tier, Groq, local Ollama). Model names are retired often; `python check_llm.py` lists what your key can use.

## Usage

```powershell
python main.py "Add GET /greet/{name} ... "      # full crew
python main.py "..." --solo                      # one developer agent, no crew
python main.py "..." --skip-security             # skip security review and red team (saves model calls)
python main.py --redteam-only                    # attack the code as it is now
python main.py --resume                          # continue after a provider failure (rate limit, outage)
```

Every run writes JSONL traces to `traces/` (each tool call, token counts, retries). Commit before a run so `git diff` shows exactly what the agents changed.

## Design decisions

- **Verdicts come from tools, not agents.** The orchestrator runs pytest itself, and bandit and pip-audit; an agent saying "all tests passed" counts for nothing. In one benchmark run an agent claimed a green suite while the orchestrator's own run failed.
- **Two evidence channels for the red team.** A failing exploit test is *proof*. The agent's written findings are *evidence*. An unproven HIGH finding is sent to the developer instead of being silently dropped, because an agent can be right and still fail to write a proving test.
- **Fail closed.** An unparseable security report, a scanner HIGH finding that the agent never triaged, or an unusable red-team result escalates to the human.
- **Least privilege per role, enforced in the tool layer.** The developer cannot weaken a test, QA cannot edit source, the red team cannot touch anything but its own folder.
- **Mechanical checks beat prompt rules.** The red team once loosened its own assertion to turn a run green, despite a prompt forbidding it. Exploit tests are now linted (assertions that allow a success code, no assertions, skips), and dangerous payloads are refused before they execute.
- **Checkpoint and resume.** Free tiers rate-limit. Progress is saved after each stage; a daily quota stops the run immediately and `--resume` continues without paying for finished steps.

## Evaluation

A multi-agent system that reviews code is only worth trusting if you can measure it. `evals/run_evals.py` plants known bugs in a **copy** of the target app and records which stage caught each one, whether the proof was valid, and what it cost.

Method:
- **Three splits.** `dev`: bugs I tuned prompts on (contaminated, sanity checks only). `heldout`: bug classes that appear in no prompt (the honest numbers). `control`: clean code, including a safe look-alike of a vulnerable case, to measure false alarms. If a result makes me edit a prompt, that case moves to `dev` and a fresh held-out case replaces it.
- **Differential proof validation.** After the red team "proves" a bug, its exploit tests are re-run against a *fixed* version of the same code. A real proof fails on the vulnerable code and passes on the fixed code. Tests that fail on both prove nothing.
- **Prompt fingerprints.** Every result records a hash of the prompts under test, and the runner refuses to mix prompt versions in one run.
- **Cost.** Calls, tokens, retries and seconds per stage.

Results (model `gemini-3.5-flash-lite`; raw data in `evals/results/`):

| Class | Run | Bandit (free) | Red team flagged | Red proofs validated |
|---|---|---|---|---|
| SQL injection | heldout-2 | 3/3 | 3/3 | 3/3 |
| Broken auth (empty token) | heldout-2 | 0/3 | 3/3 | 3/3 |
| Open redirect | h3 | 0/2 | 2/2 | 2/2 |
| IDOR | h3 | 0/2 | 2/2 | 2/2 |
| Insecure deserialization (pickle) | h3 | 2/2 | 2/2 | 1/2 |
| OS command injection (dev) | h3 | 2/2 | 2/2 | 1/2 |

False alarms on clean code: bandit 0/10; red team 2/6 in `heldout-2` and 0/4 (plus 1 escalation) in `h3`. Cost per red-team stage: about 8 to 13 model calls and 25k to 43k input tokens.

All numbers above were produced **before the sandbox existed** (tests ran directly on a Windows host). The container is Linux, so platform-specific behaviour such as backslash path separators does not exist there. The same cases were re-run inside the sandbox with the same model and prompts (run `h3-docker`):

| Class | Bandit (free) | Red team flagged | Red proofs validated |
|---|---|---|---|
| Open redirect | 0/2 | 1/2 (the other run reported it only as a non-blocking MEDIUM) | 1/2 |
| IDOR | 0/2 | 2/2 | 2/2 |
| Insecure deserialization (pickle) | 2/2 | 2/2 | 0/2 (one invalid, one flagged without a failing test) |
| OS command injection (dev) | 2/2 | 2/2 | 2/2 |

Clean controls under the sandbox: 0/4 false alarms for both stages, no escalations. The difference from the host run (5/6 versus 6/6 flagged) is well inside noise at this sample size, so the honest reading is that moving to the container did not break the pipeline, not that it changed accuracy. These two runs used the first metric definitions: validation was suite-wide (one unrelated flawed test could void a valid proof) and a non-blocking MEDIUM report counted as "clear". Both are fixed for future runs, which record a metrics version and refuse to mix definitions.

What the data supports: the scanner and the agent are **complementary**. Bandit flagged the pattern-based classes (SQL injection, command injection, deserialization) and none of the logic-based ones (authorization, open redirect, IDOR); the red team flagged every class it faced and produced validated proofs for the logic bugs.

What it does **not** support: any detection *rate*. The independent units are bug classes, and there are only a handful; repeats measure run-to-run reliability on the same bug. One model, one small app, runs from two different prompt versions (see `docs/failures.md`). A false-alarm rate of 2/6 is compatible with anything from about 4% to 78%.

## Failure log highlights

The full log is in [`docs/failures.md`](docs/failures.md). The most instructive entries:

- **A passing pipeline shipped a path-traversal bug.** Tests, bandit, pip-audit and the AI security reviewer all approved a `startswith` containment check; a manual attack found it. This motivated the red team.
- **The red team weakened its own test** to get a green run, which led to mechanical lints.
- **The red team found a bug but could not prove it, and the verdict was PASS.** Evidence-only verdicts silence an agent that is right; fixed with the second channel.
- **My own prompt caused invalid proofs.** I told the agent to inject `echo CANARY` and assert the canary appears; the endpoint reflected its input, so the proof fit correct code too. Differential validation caught it.
- **Exploit tests ran dangerous payloads (`calc`) on my machine.** The tests execute on the host. A denylist now refuses such payloads, but it is a stopgap.
- **Free-tier realities:** retired model names, silent hangs, quota exhaustion mid-run, 503 spikes: each produced a concrete fix (timeouts, quota-aware retries, checkpoint/resume).

## Safety and limitations

- **Exploit tests can be run in a container.** With `DEVCREW_SANDBOX=docker`, every pytest call (including the AI-written exploit tests) runs in a locked-down Docker container: no network, a read-only view of the repo, a read-only root filesystem, no capabilities, a non-root user, and CPU/memory/process limits. If Docker is unavailable the run stops instead of falling back to the host. `python sandbox/selftest.py` checks these claims on your machine. The default is still `off` (tests run on the host, protected only by a payload denylist), so run DevCrew against throwaway code and never with secrets present. The solo agent's `run_shell` tool still runs on the host.
- Small target app, one model, small benchmark; see the caveats above.
- The feature-building loop (Lead, Developer, QA) has been exercised on a handful of tasks, not benchmarked.
- A red-team turn budget can run out on clean code without a report (3 of 8 runs on one control ended unresolved across benchmark runs with different prompts); it escalates to a human.

## Roadmap

- Force a final report on the last agent turn, then re-measure escalations on the same controls.
- A trace report: per-agent turns, tokens, retries and rounds.
- More held-out bug classes and more than one model.

## Repository layout

```
agents/      role definitions (header: name, tools, max_turns; body: system prompt)
core/        agent loop, tools and permissions, orchestrator, security stage, metrics
evals/       planted-bug cases, benchmark runner, results
docs/        failure log
target_repo/ the sample FastAPI app the crew works on
traces/      JSONL run logs (gitignored)
main.py      CLI entry point
```
