# Results

| Setup | Questions | Fully correct | Must-cite recall | Retrieval recall | Valid citations | On target | Seconds per answer | Tool rounds |
|---|---|---|---|---|---|---|---|---|
| keyword | 40 | 0 (0%) | 4% | 30% | 16% | 75% | 18.4 | 0.0 |
| vector | 40 | 4 (10%) | 14% | 44% | 47% | 57% | 23.8 | 0.0 |
| graph | 40 | 9 (22%) | 33% | 77% | 64% | 51% | 21.8 | 0.0 |
| agent | 40 | 20 (50%) | 66% | - | 100% | 35% | 43.6 | 0.4 |

## Must-cite recall by kind

| Kind | keyword | vector | graph | agent |
|---|---|---|---|---|
| locate | 6% | 25% | 19% | 50% |
| callers | 0% | 25% | 81% | 100% |
| impact | 0% | 0% | 64% | 100% |
| explain | 9% | 17% | 22% | 30% |
| history | 0% | 0% | 0% | 100% |
| tests | 0% | 0% | 0% | 29% |
