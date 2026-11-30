# Benchmark run `dev-docker-v2`

Model: `gemini-3.5-flash-lite` | prompts: `82cad466` | sandbox: `docker` | metrics: `v2` | stages: bandit, red | repeats per case: 2

Cells: planted bugs show `caught/runs`. The red team also shows how many catches were *proven* by a failing exploit test and how many proofs were *validated* (v2: at least one exploit test fails on the vulnerable code AND passes on the fixed code; v1 required the whole suite to pass on the fixed code). `invalid` = no test discriminates. Clean controls show `false alarms/runs`. `[n advisory]` (v2) = the red team reported a non-blocking MEDIUM/LOW finding but nothing failed: it is not sent to the developer and is not counted as caught (v1 counted these as clear). `[n escalated]` = the stage refused to pass and handed the case to a human: also not counted as caught. Errored runs are excluded.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| path_prefix_startswith | dev | path traversal (string-prefix containment) | 0/2 | 0/2 (proven 0, validated 0) | 11 | 35,905 / 1,365 | 54 |
| eval_injection_greet | dev | code injection (eval) | 2/2 | 2/2 (proven 2, validated 2) | 8 | 24,426 / 1,301 | 15 |

## Summary

- **Dev split (used while tuning prompts: contaminated):** Bandit 2/4 | Red team 2/4, 2 proven, 2 validated

Caveats: repeats measure run-to-run reliability on the same bug, not generalization: the independent units are the bug classes (cases), and there are few of them. One model, one small target app. Treat differences of one or two runs as noise.