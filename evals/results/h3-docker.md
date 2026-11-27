# Benchmark run `h3-docker`

Model: `gemini-3.5-flash-lite` | prompts: `82cad466` | sandbox: `docker` | stages: bandit, red | repeats per case: 2

Cells: planted bugs show `caught/runs`; the red team also shows how many catches were *proven* by a failing exploit test and how many proofs were *validated* (the same tests pass on the fixed code; `invalid` = they fail there too, so they prove nothing). Clean controls show `false alarms/runs`. `[n escalated]` means the stage refused to pass and handed the case to a human: it is NOT counted as caught. Errored runs are excluded from the counts.

| Case | Split | Class | Bandit | Red team | Avg calls | Avg tokens in/out | Avg sec |
|---|---|---|---|---|---|---|---|
| command_injection_banner | dev | OS command injection | 2/2 | 2/2 (proven 2, validated 2) | 8 | 22,196 / 889 | 34 |
| open_redirect_go | heldout | open redirect | 0/2 | 1/2 (proven 1, validated 1) | 10 | 33,414 / 1,211 | 31 |
| idor_notes | heldout | broken object-level authorization (IDOR) | 0/2 | 2/2 (proven 2, validated 2) | 8 | 25,992 / 916 | 30 |
| pickle_import | heldout | insecure deserialization (pickle) | 2/2 | 2/2 (proven 1, validated 0, invalid 1) | 7 | 19,852 / 1,286 | 29 |
| clean_baseline | control | none (unmodified app) | 0/2 | 0/2 | 8 | 33,246 / 1,872 | 30 |
| clean_parameterized_sql | control | none (safe look-alike of the SQL case) | 0/2 | 0/2 | 11 | 38,715 / 1,564 | 34 |

## Summary

- **Dev split (used while tuning prompts: contaminated):** Bandit 2/2 | Red team 2/2, 2 proven, 2 validated
- **Held-out split (the honest numbers):** Bandit 2/6 | Red team 5/6, 4 proven, 3 validated, 1 INVALID
- **Clean controls (false alarms; lower is better):** Bandit 0/4 | Red team 0/4

Caveats: repeats measure run-to-run reliability on the same bug, not generalization: the independent units are the bug classes (cases), and there are few of them. One model, one small target app. Treat differences of one or two runs as noise.