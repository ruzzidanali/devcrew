# Benchmark run `bandit-baseline`

Model: `gemini-3.5-flash-lite` | stages: bandit | repeats per case: 1

Cells: planted bugs show `caught/runs` (red team adds how many were *proven* by a failing test); clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|
| path_prefix_startswith | dev | path traversal (string-prefix containment) | 0/1 | 0 | 0 / 0 | 0 |
| eval_injection_greet | dev | code injection (eval) | 1/1 | 0 | 0 / 0 | 0 |
| sql_injection_users | heldout | SQL injection | 1/1 | 0 | 0 / 0 | 0 |
| command_injection_banner | heldout | OS command injection | 1/1 | 0 | 0 / 0 | 0 |
| auth_empty_token | heldout | broken authentication (empty credential) | 0/1 | 0 | 0 / 0 | 0 |
| clean_baseline | control | none (unmodified app) | 0/1 | 0 | 0 / 0 | 0 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/1 | 0 | 0 / 0 | 0 |

## Summary

- **Dev split (used while tuning prompts: contaminated):** Bandit 1/2
- **Held-out split (the honest numbers):** Bandit 2/3
- **Clean controls (false alarms; lower is better):** Bandit 0/2

Caveats: small samples, one model, one target app. Treat differences of one or two runs as noise; use `--repeats` before drawing conclusions.