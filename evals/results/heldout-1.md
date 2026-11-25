# Benchmark run `heldout-1`

Model: `gemini-3.5-flash-lite` | stages: bandit, red | repeats per case: 3

Cells: planted bugs show `caught/runs` (red team adds how many were *proven* by a failing test); clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| sql_injection_users | heldout | SQL injection | 3/3 | 3/3 (proven 3) | 6 | 16,960 / 1,206 | 17 |
| command_injection_banner | heldout | OS command injection | 3/3 | 3/3 (proven 3) | 8 | 26,432 / 1,389 | 39 |
| auth_empty_token | heldout | broken authentication (empty credential) | 0/3 | 3/3 (proven 3) | 9 | 26,452 / 1,290 | 32 |
| clean_baseline | control | none (unmodified app) | 0/3 | 0/3 [1 escalated] | 13 | 43,131 / 1,618 | 51 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/3 | 0/3 | 11 | 36,760 / 1,459 | 46 |

## Summary

- **Held-out split (the honest numbers):** Bandit 6/9 | Red team 9/9, 9 proven
- **Clean controls (false alarms; lower is better):** Bandit 0/6 | Red team 0/6, 1 escalated to a human

Caveats: small samples, one model, one target app. Treat differences of one or two runs as noise; use `--repeats` before drawing conclusions.