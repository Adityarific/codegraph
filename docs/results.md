# Results

| Setup | Questions | Fully correct | Must-cite recall | Retrieval recall | Valid citations | On target | Seconds per answer | Tool rounds |
|---|---|---|---|---|---|---|---|---|
| keyword | 40 | 0 (0%) | 5% | 30% | 32% | 40% | 18.4 | 0.0 |
| vector | 40 | 4 (10%) | 14% | 44% | 47% | 57% | 23.8 | 0.0 |
| graph | 40 | 10 (25%) | 38% | 77% | 65% | 52% | 21.8 | 0.0 |
| agent | 40 | 20 (50%) | 68% | - | 100% | 35% | 37.6 | 0.5 |

## Must-cite recall by kind

| Kind | keyword | vector | graph | agent |
|---|---|---|---|---|
| locate | 6% | 25% | 19% | 50% |
| callers | 6% | 25% | 94% | 100% |
| impact | 0% | 0% | 64% | 100% |
| explain | 9% | 17% | 26% | 39% |
| history | 0% | 0% | 0% | 100% |
| tests | 0% | 0% | 14% | 29% |
