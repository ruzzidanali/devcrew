# Benchmark run `first-heldout`

Model: `gemini-3.5-flash-lite` | stages: bandit, red | repeats per case: 1

Cells: planted bugs show `caught/runs` (red team adds how many were *proven* by a failing test); clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| sql_injection_users | heldout | SQL injection | 1/1 | 1/1 (proven 1) | 6 | 17,543 / 1,276 | 22 |

## Summary

- **Held-out split (the honest numbers):** Bandit 1/1 | Red team 1/1, 1 proven

Caveats: small samples, one model, one target app. Treat differences of one or two runs as noise; use `--repeats` before drawing conclusions.