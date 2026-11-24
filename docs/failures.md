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
