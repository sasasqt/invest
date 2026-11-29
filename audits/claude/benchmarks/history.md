# Benchmark history: repo-audit-2026-11-29

- date: 2026-11-29
- main sha: c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6
- fingerprint: 53ec6ac9cb4d
- status: machine changed, not compared
- window: 4
- skipped lines: 0
- tool version: 1.0.0

## Cases

| case | reps | wall s | cpu s | peak RSS MiB | output bytes | change wall | change cpu | change RSS | change bytes | flags |
|---|---|---|---|---|---|---|---|---|---|---|
| formats-csv | 3 | 18.040 (17.332..19.028) | 19.645 (19.002..20.618) | 217.6 (217.3..217.7) | 6682302 (6682302..6682302) | - | - | - | - | - |
| formats-parquet | 3 | 18.659 (17.883..19.382) | 20.343 (19.525..20.936) | 257.9 (251.3..259.1) | 3503075 (3503075..3503075) | - | - | - | - | - |
| formats-sqlite | 3 | 16.450 (16.150..16.716) | 18.119 (17.760..18.399) | 202.0 (201.7..202.4) | 4710840 (4710840..4710840) | - | - | - | - | - |
| real-replay | 1 | 155.672 | 158.383 | 740.8 | 27644738 | - | - | - | - | insufficient-reps |
| synth-L | 3 | 62.331 (61.966..66.210) | 63.733 (63.512..67.591) | 472.4 (468.5..475.1) | 12356503 (12356503..12356503) | - | - | - | - | - |
| synth-M | 7 | 22.168 (21.133..22.711) | 23.801 (22.825..24.276) | 259.6 (253.8..262.9) | 3525509 (3525509..3525509) | - | - | - | - | - |
| synth-S | 7 | 7.729 (6.641..8.288) | 9.418 (8.379..9.919) | 194.9 (193.8..195.9) | 913501 (913501..913501) | - | - | - | - | - |
| synth-XL | 1 | 214.541 | 215.582 | 1450.9 | 41658109 | - | - | - | - | insufficient-reps |

## Stages (median seconds)

| case | stage | median s |
|---|---|---|
| formats-csv | invest-data synthetic | 2.398 |
| formats-csv | invest-eval quantiles | 6.702 |
| formats-csv | invest-eval run | 4.329 |
| formats-csv | invest-mine export | 2.336 |
| formats-csv | invest-mine search | 2.528 |
| formats-parquet | invest-data synthetic | 2.490 |
| formats-parquet | invest-eval quantiles | 7.232 |
| formats-parquet | invest-eval run | 4.140 |
| formats-parquet | invest-mine export | 2.248 |
| formats-parquet | invest-mine search | 2.528 |
| formats-sqlite | invest-data synthetic | 2.155 |
| formats-sqlite | invest-eval quantiles | 6.077 |
| formats-sqlite | invest-eval run | 3.960 |
| formats-sqlite | invest-mine export | 1.991 |
| formats-sqlite | invest-mine search | 2.140 |
| real-replay | invest-data yahoo | 17.671 |
| real-replay | invest-eval quantiles | 65.423 |
| real-replay | invest-eval run | 38.466 |
| real-replay | invest-mine evaluate | 11.824 |
| real-replay | invest-mine export | 20.898 |
| real-replay | invest-mine freeze | 0.543 |
| real-replay | invest-mine ledger | 0.551 |
| synth-L | invest-data synthetic | 8.976 |
| synth-L | invest-eval quantiles | 17.239 |
| synth-L | invest-eval run | 12.375 |
| synth-L | invest-mine export | 8.186 |
| synth-L | invest-mine search | 15.779 |
| synth-M | invest-data synthetic | 2.434 |
| synth-M | invest-eval quantiles | 6.870 |
| synth-M | invest-eval run | 4.619 |
| synth-M | invest-mine export | 2.401 |
| synth-M | invest-mine search | 5.963 |
| synth-S | invest-data synthetic | 0.682 |
| synth-S | invest-eval quantiles | 2.577 |
| synth-S | invest-eval run | 2.382 |
| synth-S | invest-mine export | 0.983 |
| synth-S | invest-mine search | 1.264 |
| synth-XL | invest-data synthetic | 34.303 |
| synth-XL | invest-eval quantiles | 55.850 |
| synth-XL | invest-eval run | 40.304 |
| synth-XL | invest-mine export | 29.503 |
| synth-XL | invest-mine search | 54.576 |

## Scaling

- cases: synth-S, synth-M, synth-L, synth-XL
- b = 0.690

## Flags

- real-replay: insufficient-reps: 1 counted repetition(s)
- synth-XL: insufficient-reps: 1 counted repetition(s)

## Gate failures

(none)

## Failed repetitions

(none)

## Skipped lines

(none)
