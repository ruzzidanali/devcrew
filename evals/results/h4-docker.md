# Benchmark run `h4-docker`

Model: `gemini-3.5-flash-lite` | prompts: `82cad466` | sandbox: `docker` | metrics: `v2` | stages: bandit, red | repeats per case: 2

Cells: planted bugs show `caught/runs`. The red team also shows how many catches were *proven* by a failing exploit test and how many proofs were *validated* (v2: at least one exploit test fails on the vulnerable code AND passes on the fixed code; v1 required the whole suite to pass on the fixed code). `invalid` = no test discriminates. Clean controls show `false alarms/runs`. `[n advisory]` (v2) = the red team reported a non-blocking MEDIUM/LOW finding but nothing failed: it is not sent to the developer and is not counted as caught (v1 counted these as clear). `[n escalated]` = the stage refused to pass and handed the case to a human: also not counted as caught. Errored runs are excluded.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| sql_injection_users | heldout | SQL injection | 2/2 | 2/2 (proven 2, validated 2) | 9 | 29,075 / 1,246 | 41 |
| auth_empty_token | heldout | broken authentication (empty credential) | 0/2 | 2/2 (proven 2, validated 2) | 10 | 32,610 / 1,142 | 16 |
| open_redirect_go | heldout | open redirect | 0/2 | 2/2 (proven 2, validated 1, invalid 1) | 7 | 28,310 / 1,078 | 42 |
| idor_notes | heldout | broken object-level authorization (IDOR) | 0/2 | 2/2 (proven 2, validated 2) | 12 | 39,858 / 1,252 | 20 |
| pickle_import | heldout | insecure deserialization (pickle) | 2/2 | 2/2 (proven 2, validated 2) | 10 | 39,575 / 1,468 | 56 |
| clean_baseline | control | none (unmodified app) | 0/2 | 0/2 | 8 | 21,976 / 979 | 43 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/2 | 0/2 | 10 | 35,100 / 1,202 | 23 |

## Summary

- **Held-out split (the honest numbers):** Bandit 4/10 | Red team 10/10, 10 proven, 9 validated, 1 INVALID
- **Clean controls (false alarms; lower is better):** Bandit 0/4 | Red team 0/4

Caveats: repeats measure run-to-run reliability on the same bug, not generalization: the independent units are the bug classes (cases), and there are few of them. One model, one small target app. Treat differences of one or two runs as noise.