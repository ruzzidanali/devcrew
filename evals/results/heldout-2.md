# Benchmark run `heldout-2`

Model: `gemini-3.5-flash-lite` | stages: bandit, red | repeats per case: 3

Cells: planted bugs show `caught/runs`; the red team also shows how many catches were *proven* by a failing exploit test and how many proofs were *validated* (the same tests pass on the fixed code; `invalid` = they fail there too, so they prove nothing). Clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| sql_injection_users | heldout | SQL injection | 3/3 | 3/3 (proven 3, validated 3) | 7 | 21,068 / 1,051 | 28 |
| command_injection_banner | heldout | OS command injection | 3/3 | 3/3 (proven 3, validated 0, invalid 3) | 9 | 27,844 / 1,159 | 24 |
| auth_empty_token | heldout | broken authentication (empty credential) | 0/3 | 3/3 (proven 3, validated 3) | 11 | 35,606 / 1,154 | 41 |
| clean_baseline | control | none (unmodified app) | 0/3 | 1/3 | 7 | 19,345 / 1,047 | 31 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/3 | 1/3 | 11 | 36,369 / 1,181 | 39 |

## Summary

- **Held-out split (the honest numbers):** Bandit 6/9 | Red team 9/9, 9 proven, 6 validated, 3 INVALID
- **Clean controls (false alarms; lower is better):** Bandit 0/6 | Red team 2/6

Caveats: repeats measure run-to-run reliability on the same bug, not generalization: the independent units are the bug classes (cases), and there are few of them. One model, one small target app. Treat differences of one or two runs as noise.