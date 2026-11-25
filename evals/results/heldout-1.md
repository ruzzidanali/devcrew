# Benchmark run `heldout-1`

Model: `gemini-3.5-flash-lite` | stages: bandit, red | repeats per case: 1

Cells: planted bugs show `caught/runs` (red team adds how many were *proven* by a failing test); clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| sql_injection_users | heldout | SQL injection | 1/1 | 1/1 (proven 1) | 6 | 17,156 / 1,188 | 26 |
| command_injection_banner | heldout | OS command injection | 1/1 | 1/1 (proven 1) | 9 | 29,754 / 1,241 | 58 |
| auth_empty_token | heldout | broken authentication (empty credential) | 0/1 | 1/1 (proven 1) | 7 | 20,485 / 1,171 | 38 |
| clean_baseline | control | none (unmodified app) | 0/1 | 0/1 [1 escalated] | 16 | 59,779 / 2,251 | 82 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/1 | 0/1 | 9 | 26,462 / 976 | 33 |

## Summary

- **Held-out split (the honest numbers):** Bandit 2/3 | Red team 3/3, 3 proven
- **Clean controls (false alarms; lower is better):** Bandit 0/2 | Red team 0/2, 1 escalated to a human

Caveats: small samples, one model, one target app. Treat differences of one or two runs as noise; use `--repeats` before drawing conclusions.