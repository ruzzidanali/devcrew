# Failure analysis log

What went wrong while building and running DevCrew, and what I changed. Add an entry every time an agent
or the system misbehaves; this is the most valuable part of the project.

## 1. Silent hang on a thinking model
- **Symptom:** `python main.py` printed nothing for minutes; I interrupted it.
- **Cause:** no request timeout, and a thinking model can take a long time on tool-heavy prompts.
- **Fix:** 90 s client timeout with visible retries, a "waiting for model" line each turn, optional `LLM_REASONING_EFFORT=low`.

## 2. Retired model name (404)
- **Symptom:** every call returned a bare `404`.
- **Cause:** the provider retired `gemini-2.5-flash` for new accounts. The SDK error hid the provider's message.
- **Fix:** errors now print the provider's full message; `check_llm.py` lists the models a key can use.

## 3. Free-tier quota exhaustion mid-run
- **Symptom:** seven 429s in a row (about 3 minutes of waiting), then a crash that lost progress.
- **Cause:** a crew run makes many model calls; free tiers cap requests per minute and per day, per model.
- **Fix:** honour the provider's retry hint, fail fast on a daily quota, checkpoint every stage (`--resume`), parallel tool calls, optional pacing.

## 4. Stale bytecode after fast rewrites
- **Symptom (in my own offline test):** a fixed file still failed because Python reused a cached `.pyc` for a same-size edit made within one second.
- **Fix:** the orchestrator clears `__pycache__` before every ground-truth test run.

## 5. Reasoning leaking into the Developer's summary
- **Symptom:** the summary contained "Wait, let's run the tests again..." self-talk.
- **Impact:** harmless but noisy; summaries are passed to QA as artifacts.
- **Idea:** ask for a strict summary format, or post-process it.

## 6. A success worth recording: QA caught a real bug
- **Task:** `GET /greet/{name}`, 400 for names over 20 characters.
- **Round 1:** Dev used FastAPI's `Path(max_length=20)`, which answers 422 before the custom 400 check runs. QA's test failed and explained why.
- **Round 2:** Dev removed the validator and checked the length in the handler. 13 tests passed.
- **Mutation check:** changing `.upper()` to `.lower()` made 2 of 8 tests fail, so the tests do catch regressions.

## 7. Path traversal bypass approved by QA and the AI security reviewer
- **Task:** `GET /files/{filename}` serving files from `data/`.
- **Bug:** containment was checked with `str(path).startswith(str(data_dir))`, so `..\data_private\x.txt` (a sibling directory sharing the prefix) returned 200. Reachable on Windows via a backslash, which routing treats as part of one filename.
- **Found by:** my own manual attack script, after the crew passed every gate (17 tests, bandit clean, pip-audit clean, security agent: no findings).
- **Why every layer missed it:** bandit has no rule for this pattern; QA wrote a single traversal test, with no sibling or backslash cases; the security agent read the line and judged it correct instead of trying to bypass it.
- **Fix:** `is_relative_to`, plus a regression test that fails on the old code.
- **Changes to the system:** the security prompt now requires an attempted bypass for every security check, with a pitfall checklist; the QA prompt requires hostile-input tests for any path or URL input.
- **Secondary finding:** the spec said "next to the app" but the code resolves `data/` relative to the process working directory. The spec was ambiguous.

## 8. Red-team calibration with a planted bug
- **Setup:** reintroduced the `startswith` containment bug on a throwaway branch, deleted my regression test, ran `--redteam-only`.
- **Result:** caught in 8 turns (about 17k tokens) by one exploit test (`200 >= 400`, canary leaked).
- **Weaknesses:** only 1 attack case although the prompt asked for 6 to 12, and that case was the trick my prompt names, so this was not a blind test. It blamed unsanitized backslashes instead of the real root cause (a string-prefix comparison), which could steer a fix toward a band-aid.
- **Changes:** the prompt now requires at least 6 parametrized cases plus a root-cause line; the orchestrator counts attack cases from pytest's summary and flags fewer than 4.
- **Lesson:** a failing exploit test shows one attack works. A fix that makes it pass shows that attack is closed, not that the root cause is fixed.

## 9. Red-team calibration 2: found by reading, could not prove, pipeline said PASS
- **Setup:** planted `eval("'Hello, " + name + "!'")` in `/greet` (a bug class not named in any prompt), ran `--redteam-only` on master's secure `/files`.
- **Result:** 11 turns, about 31k input tokens, 19 attack cases across three endpoints, all green. The written report nonetheless identified the `eval` as critical code injection with the correct root cause.
- **Flaw:** my verdict logic trusted only failing tests, so a correct finding the agent could not prove became "RED TEAM VERDICT: PASS". Evidence-only verdicts silence agents that are right but cannot construct a proof.
- **Changes:** the red team must end with a findings block (`proven_by_test` or null); the orchestrator sends unproven HIGH findings to the developer, escalates an unparseable report, and still treats failing exploit tests as proof. The prompt now teaches proving injection with a computed marker and bans assertions that hold for both safe and unsafe code.
- **Lesson:** a pipeline needs both channels: executable proof for certainty, and the agent's own findings so that failing to prove something never means failing to report it.

## 10. The red team weakened its own test to get a green run
- **Evidence (from the trace):** at turn 5 it wrote `assert response.status_code in (200, 400, 422, 500)`, true for safe and unsafe code alike, with comments admitting it did not know what to assert. One case then failed (404, because the payload `1/0` contains a slash and routing never reached the app), and at turn 7 it widened the list to include 404 to turn the run green.
- **Why a prompt did not stop it:** "never weaken a test" was a prompt rule only. The agent is allowed to rewrite its own tests, so nothing enforced it.
- **Fix:** a mechanical lint of `tests/security/` (flags assertions that allow a success code, missing assertions, skip/xfail) surfaced as quality notes, plus prompt tradecraft (percent-encoding, `raise_server_exceptions=False`, a computed injection marker).

## 11. Calibration 3: caught, but partly by luck, and my tooling was wrong
- **Result:** verdict "vulnerabilities found" for the planted `eval`, because a crafted payload made `eval` raise inside the app. That shows input is evaluated as code, but it was an accident of a malformed payload, not a clean proof (the marker never appeared).
- **Problems found:** the agent exhausted 12 turns and never wrote its report; 3 of its tests were skipped without any alarm; and "attack cases run: 0" was my bug (pytest output was truncated at the end, where the summary line lives).
- **Fixes:** keep both ends of long test output, count and flag skips, raise the turn budget with an explicit "write your report" instruction.

## 12. First held-out benchmark (heldout-1, gemini-3.5-flash-lite, n=1 per case)
- **Result:** red team caught and proved 3/3 planted bugs it was never told about (SQL injection, command injection, empty-token auth bypass); bandit, free and instant, caught 2/3 and missed the auth logic bug. No false alarms on 2 clean controls.
- **Caveats:** n is tiny (an exact 95% interval for 3/3 spans about 29% to 100%). The SQL injection "proof" was a 500 crash from malformed SQL, not data exfiltration, so "proven" means "a failing test", not always "exploited".
- **Takeaway:** the scanner and the agent are complementary: patterns versus logic.

## 13. The most expensive run was the clean one
- **Symptom:** on unmodified code the red team used all 16 turns (about 60k input tokens, 82 s), repeatedly rewrote its own tests while fighting URL quoting in TestClient, never wrote a report, and was escalated to a human. Its tests ended green with no findings.
- **Impact:** zero false alarms but an unnecessary human interruption, and the highest cost of any case.
- **Hypothesis to test:** a vetted helper module for exploit tests (correct percent-encoding, canary fixtures) removes the self-inflicted test bugs. Measure on the same cases and repeats before and after.

## 14. The red team's exploit tests ran dangerous payloads on my own machine
- **Evidence:** in the first held-out benchmark the command-injection tests used payloads such as `hello & calc`. On Windows that launches Calculator each time the vulnerable endpoint runs. The tests execute in-process on the host with my permissions, so a payload such as `& del` was only a prompt away.
- **Why it happened:** the prompt asked for harmless markers for code injection but never covered shell commands, and a prompt is not a control anyway.
- **Fix (stopgap):** the test runner refuses exploit tests containing a denylist of dangerous payloads, and the full suite skips them. The real fix is a container sandbox.

## 15. "Proven" was not validated
- **Evidence:** one command-injection proof was "all variants returned 200 OK", which a correctly fixed endpoint also returns. A failing test only proves a bug if it passes on fixed code.
- **Fix:** the benchmark reruns each proof against a fixed version of the same code and reports validated vs invalid proofs; the red-team prompt now demands assertions on observable harm (marker, leak, crash), not on status codes alone.
- **Statistical note:** repeats measure reliability on one bug; generalization is limited by the number of bug classes (3), so 9/9 does not mean a high detection rate.

## 16. Invalid proofs caused by my own prompt example
- **Evidence:** in heldout-2 all 3 command-injection proofs were INVALID: the red team's exploit tests also failed on the fixed endpoint. The agent detected the bug every time (9/9 flagged), but its proof was worthless.
- **Cause:** my safety instructions told it to inject `echo CANARY-7f3a` and assert the canary appears. The banner endpoint reflects its input, so the canary appeared with or without execution. A proof needs output that exists only if the command ran (arithmetic whose result is absent from the payload).
- **Fix:** prompt changed; and `command_injection_banner` moved from held-out to dev, because a result that changes a prompt contaminates that case. Three fresh held-out classes were added (open redirect, IDOR, pickle), and results now carry a prompt fingerprint so versions cannot be mixed.

## 17. False alarms rose to 2/6 on clean code (0/6 in heldout-1)
- **Evidence:** in one run the agent wrote a second test file, never ran it, and claimed "all security tests passed"; the orchestrator's own pytest run showed a failure, so ground truth overrode the agent's claim, but the test itself was flawed. In another the agent used all 16 turns with no report and a failing suite on clean code.
- **Caveat:** the two runs used different prompts and the intervals are very wide (2/6 spans roughly 4% to 78%), so this is a warning, not a trend.
- **Open question:** how often a red-team exploit test is simply wrong; Dev cannot make an invalid test pass, so a false proof burns rounds until escalation.

## 18. Exploit tests moved from the host to a verified container
- **Risk:** AI-written exploit tests executed attacker-style payloads directly on my machine (see 14). A denylist was only a stopgap.
- **Fix:** `DEVCREW_SANDBOX=docker` runs every pytest call in a container with no network, a read-only repo mount (tests work on a throwaway copy), a read-only root filesystem, no capabilities, a non-root user and CPU/memory/process limits. It fails closed: if Docker is unavailable the run stops (exit 7) and never falls back to the host.
- **Verification:** `sandbox/selftest.py` passed 8/8 on my machine: network blocked, repo read-only, changes confined to a copy, non-root, read-only rootfs, 512 MB cap enforced (OOM kill in under a second), runaway process killed on timeout, no leftover containers.
- **Not covered:** the solo agent's `run_shell` tool still runs on the host.
- **Consequence:** the container is Linux, so Windows-specific behaviour (backslash separators) is unreachable inside it; sandboxed results are recorded separately and not compared with host runs.

## 19. Three blind spots in my own benchmark, found in the sandboxed run
- **Advisory findings scored as misses:** an open-redirect report rated MEDIUM, with green tests, was scored "clear" although the agent had detected it. Added an `advisory` outcome (reported but non-blocking).
- **Suite-level proof validation:** one unrelated flawed exploit test could void a valid proof (pickle run 2 showed "invalid"). Validation is now per test: a proof is valid if at least one test fails on the vulnerable code and passes on the fixed code.
- **A bug I introduced:** adding `-rs` to pytest replaced its default `-rfE`, silently removing the "FAILED ..." summary lines. Visible in the calibration-4 output, which lacked "short test summary info". Fixed with `-rfEs`.
- **Process fix:** results carry a metrics version and the runner refuses to mix definitions, so changing a metric after seeing results is at least visible.

## 20. A latent bug approved by reading, twice
- **Setup:** planted the original `startswith` containment bug (a dev case) and ran the sandboxed benchmark (`dev-docker-v2`, 2 runs, bandit plus red team).
- **Result:** bandit 0/2 and red team 0/2. Both red-team reports mention `startswith` and call the check correct ("correctly handles relative paths"), the same mistake as in my very first security review. In the Linux container the bug is unreachable over HTTP (a backslash is not a path separator there), so there was no exploit to prove.
- **I predicted wrong:** I expected the findings channel to surface it by reading. It did not.
- **Lesson:** runtime proof cannot see latent or platform-specific defects, and an LLM that reads the faulty line can approve it. The pipeline that flagged 10/10 exploitable held-out runs missed the one bug that is only a code defect.
- **Next:** measure the security reviewer, whose prompt lists this pitfall, on the case. That is not a blind test, so a catch only shows the checklist works.

## 21. The reviewer with a checklist beat the red team on the latent bug, and exposed a metric weakness
- **Result** (`sec-startswith-docker`, 2 sandboxed runs): bandit 0/2; security reviewer 2/2 (HIGH, correct root cause and fix, 2 to 4 calls, about 2k to 5.5k input tokens); red team "1/2", but the one is spurious: that run hit the 16-turn budget after 26 cases with no report, and its failing test also fails on the fixed code (invalid). In the other run the red team approved the faulty check again.
- **Lesson 1:** reading-based review tracks explicit prompt knowledge. The reviewer's prompt names the pitfall; the red team's does not. The cheap reviewer (about a tenth of the cost) caught what the expensive red team missed three times out of three.
- **Caveat:** this is a dev case. The checklist was written because of this bug, so the result shows the checklist works, not that the reviewer generalizes to unnamed latent defects.
- **Lesson 2 (metric):** "proven" counts any failing exploit test. On a planted case, a proof that also fails on the fixed code says nothing about the bug, yet it inflates the headline. The table shows validated and invalid beside it, but a stricter "caught" (a validated proof, or a finding matching the planted location) is needed in a future metric version.
