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

Results (model `gemini-3.5-flash-lite`; raw data in `evals/results/`). The headline run is `h4-docker`: sandboxed (Linux container), current prompts, current metric definitions (v2), five held-out bug classes with two runs each, plus clean controls.

| Class | Kind (my labelling) | Bandit (free) | Red team flagged | Proofs validated |
|---|---|---|---|---|
| SQL injection | code pattern | 2/2 | 2/2 | 2/2 |
| Insecure deserialization (pickle) | code pattern | 2/2 | 2/2 | 2/2 |
| Broken auth (empty token) | logic | 0/2 | 2/2 | 2/2 |
| IDOR (reading another user's note) | logic | 0/2 | 2/2 | 2/2 |
| Open redirect | logic | 0/2 | 2/2 | 1/2 |

Clean controls: 0/4 false alarms for both stages, no escalations. Cost per red-team stage: 7 to 12 model calls, about 22k to 40k input tokens, 16 to 56 seconds.

What the data supports: the scanner and the agent are **complementary**. Bandit flagged the two code-pattern classes and none of the logic classes; the red team flagged every held-out class in every run (10/10) and 9 of the 10 proofs were validated, meaning an exploit test fails on the vulnerable code and passes on the fixed code. "Flagged" means a failing exploit test or an unproven HIGH finding, so it can overstate: in one run on the latent-bug case the failing test was unrelated to the planted bug. Validated proofs are the stricter number.

What it does **not** support: a detection *rate*. The independent units are bug classes, and there are five. An exact 95% interval for 10/10 runs spans about 69% to 100%; for the five classes about 48% to 100%; and 0/4 false alarms is compatible with a true rate up to about 60%. One model, one small app. Repeats measure run-to-run reliability on the same bug, not generalization.

History: earlier runs on a Windows host (`heldout-2`, `h3`) and a first sandboxed run (`h3-docker`) gave consistent results but used earlier metric definitions (suite-wide proof validation; non-blocking MEDIUM reports counted as "clear"). They are kept in `evals/results/` and described in the failure log. Results carry a prompt fingerprint, a sandbox mode and a metrics version, and the runner refuses to mix them.

**A known blind spot: latent, platform-specific defects.** The original `startswith` containment bug is only reachable through Windows backslash separators, so inside the Linux sandbox there is no exploit to prove. Bandit found 0/4 across two sandboxed runs. The red team approved the faulty check in all three attempts that produced a report, and in a fourth run its failing test was unrelated to the bug (validation exposed it). The security reviewer, whose prompt names this exact pitfall, flagged it in 2 of 2 runs with the right root cause and fix, using 2 to 4 model calls (about 2k to 5.5k input tokens, against about 50k for the red team). So the review channel works when its checklist knows the pattern. This is a dev case (the checklist was written because of this bug), so it shows that the checklist works, not that the reviewer finds unknown latent defects.

## Failure log highlights

The full log is in [`docs/failures.md`](docs/failures.md). The most instructive entries:

- **A passing pipeline shipped a path-traversal bug.** Tests, bandit, pip-audit and the AI security reviewer all approved a `startswith` containment check; a manual attack found it. This motivated the red team.
- **The red team weakened its own test** to get a green run, which led to mechanical lints.
- **The red team found a bug but could not prove it, and the verdict was PASS.** Evidence-only verdicts silence an agent that is right; fixed with the second channel.
- **My own prompt caused invalid proofs.** I told the agent to inject `echo CANARY` and assert the canary appears; the endpoint reflected its input, so the proof fit correct code too. Differential validation caught it.
- **Exploit tests ran dangerous payloads (`calc`) on my machine.** They executed on the host. A denylist was the stopgap; the real fix is a Docker sandbox whose isolation is checked by a self-test (`sandbox/selftest.py`, 8/8 checks on my machine).
- **My own benchmark had blind spots:** a MEDIUM finding scored as a miss, whole-suite proof validation voiding valid proofs, and a pytest flag I added that silently hid the FAILED lines. Metrics are now versioned.
- **A latent bug approved by reading, repeatedly** (see the evaluation section): the red team approved it three times; the reviewer whose prompt names the pitfall caught it 2/2, at a tenth of the cost.
- **Free-tier realities:** retired model names, silent hangs, quota exhaustion mid-run, 503 spikes: each produced a concrete fix (timeouts, quota-aware retries, checkpoint/resume).

## Safety and limitations

- **Exploit tests can be run in a container.** With `DEVCREW_SANDBOX=docker`, every pytest call (including the AI-written exploit tests) runs in a locked-down Docker container: no network, a read-only view of the repo, a read-only root filesystem, no capabilities, a non-root user, and CPU/memory/process limits. If Docker is unavailable the run stops instead of falling back to the host. `python sandbox/selftest.py` checks these claims on your machine. The default is still `off` (tests run on the host, protected only by a payload denylist), so run DevCrew against throwaway code and never with secrets present. The solo agent's `run_shell` tool still runs on the host.
- Small target app, one model, small benchmark; see the caveats above.
- Latent or platform-specific defects (code that is wrong but unreachable in the test environment) are a blind spot for the exploit-test channel, and the LLM review channel has missed them too.
- The feature-building loop (Lead, Developer, QA) has been exercised on a handful of tasks, not benchmarked.
- A red-team turn budget could run out on clean code without a report (3 of 8 runs of one control in the earlier host-based benchmarks, escalated to a human); it did not happen in the 8 control runs in the two sandboxed runs.

## Roadmap

- Force a final report on the last agent turn, then re-measure escalations on the same controls.
- A trace report: per-agent turns, tokens, retries and rounds.
- Held-out latent-defect classes that the reviewer's checklist does not name (for example non-constant-time secret comparison, predictable token generation), to test whether it generalizes beyond known pitfalls.
- A stricter "caught" definition for the benchmark: a validated proof, or a finding that matches the planted bug's location.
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
