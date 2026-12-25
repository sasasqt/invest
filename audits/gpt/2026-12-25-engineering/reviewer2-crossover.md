#### Reviewer 2 crossover disposition · 25 December 2026

Pinned `sasasqt/invest` `main` commit `1d06cd49704ccb706a9994dae0589154694de1bc`, assigned tree `d51a60b103dbe0d20eabf25d265854abedef30b7`. Independent notes were saved before reading Reviewer 1’s initial notes, the delivery worksheet and the relevant prior published finding. Six key local file blobs matched the GitHub connector results for the pinned commit. The GitHub CI records describe historical execution. This review ran no product commands or tests, imports, installs, builds, vendor jobs or reserved-data workflows.

##### Final dispositions

| Item | Disposition | What the evidence establishes |
|---|---|---|
| `GA-2026-12-25-1` | **Keep · Low/P3 · Static regression-test gap** | The `RECORD` wrapper retry must refuse a manifest with no code revision or with `code_dirty` other than `False`. The integration oracle requires success if the parent source is known clean, but checks refusal for an unknown or dirty parent only after the wrapper already returns nonzero. An unexpectedly successful retry writes a record directory and passes this branch if the other ledger and output checks hold. Direct saver tests in the full workspace lane cover missing and dirty provenance, so this is not a verified product failure. The direct saver file is absent from the wheel suite’s explicit list. |
| `REVIEW-65` | **Keep open · Known · Fresh log confirmation** | Both workspace `checks` jobs use `uv sync --frozen`. The wheel and three independent jobs use `uv pip install` without lock constraints; four dependency versions in raw existing logs differ from the committed lock in every packaging cell. This substantiates the existing documentation/mode distinction without calling fresh dependency resolution a compatibility failure. [Source proposal in open PR #61](https://github.com/sasasqt/invest/blob/a547a793ec90aea87692d549671909d627ea8fbf/TODO.md#L94) |
| `GA-2026-12-18-1` | **Linked documentation extension · Existing finding** | The documented public allowlist names `bundle` and `schemas`, but both production consumers already import `invest_data.pit` and their independent jobs passed. The complete `invest-data` package is present. `find_spec('invest_mining')` tests evaluation-to-mining discoverability; it does not enforce the data-package module boundary claimed by `CI_CD_GUIDELINES.md:57`. This concrete enforcement overclaim extends the prior finding to CI documentation and does not warrant a separate ID. |
| Installed wheel/checkout origin mix | **Drop as an actual-product candidate** | Install logs and entry points support the intended provenance. No loaded module or descendant was observed to come from an incorrect location. Standard logs lack in-process origin binding and child interpreter/shebang identity. |
| Explicitly seeding `invest-data` | **Optional coverage observation · No finding** | Both consumers correctly declare the dependency today. Supplying it directly in independent cells and in the wheel job can mask a future omission from consumer metadata. The archive license gate’s header list excludes `Requires-Dist`. |
| Mixed clean revisions | **Already known · No duplicate** | The survivor condition across separate evaluation and quantile metadata is already recorded as `BH-2026-10-12-3` in `docs/audits/open-bugs.md:41`. |

##### Historical RECORD test oracle

All hypothetical rerun outcomes below assume first-pass inspection, normal workflow outputs, no further ledger change, and that the child context matches the stated parent context. “Refusal” includes the appropriate error and no record directory.

| Provenance context | Wrapper result | Fixture accepts | Saver contract accepts |
|---|---|---|---|
| Known clean source | Success and record | Yes | Yes |
| Known clean source | Provenance refusal | No | No |
| Unknown wheel | Refusal for no code revision | Yes | Yes |
| Unknown wheel | Unexpected success and record | Yes | No |
| Known dirty source | Refusal for dirty checkout | Yes | Yes |
| Known dirty source | Unexpected success and record | Yes | No |

`tests/test_pipeline.py:453–464` chooses from parent `code_revision()`, then `:464` makes directory existence agree with exit code. This does not identify the provenance written by either child `invest-eval` command (`strategy-evaluation/src/invest_evaluation/cli.py:279–298,343–359`). In a targeted fixture, identify the installed-wheel or controlled clean/dirty source mode independently from the generated fields. Keep the two child manifests unmodified, assert their expected `code_revision` and `code_dirty`, then assert the corresponding wrapper refusal and absent record or success and a complete record. Preserve the existing first-pass, no-second-append and saves-only-approved-files assertions. The replay archive test’s manifest rewrite at `tests/test_pipeline.py:297–321` intentionally tests archive contents under fabricated clean provenance and remains a positive control. The scripts-only working tree and temporary external ledger at `tests/test_pipeline.py:344–354,406–457` do not recreate committing an inspection to the default tracked ledger before replay.

##### Dependency versions from the pinned push

| Package | Committed lock / workspace checks | Wheels and all three independent jobs |
|---|---|---|
| `packaging` | `26.3` | `26.4` |
| `pandas` | `3.0.6` | `3.1.2` |
| `pyarrow` | `25.0.1` | `26.0.1` |
| `pytest` | `9.1.1` | `9.2.0` |

NumPy `2.4.6` for 3.11 and `2.5.3` for 3.13 match the lock’s Python-specific branches. All four packaging jobs ran on Python 3.11.18. Matplotlib `3.11.2` matched the lock in the jobs that installed it. The exact-head [CI run](https://github.com/sasasqt/invest/actions/runs/49475065589) gave successful `checks` (each `1607 passed, 1 skipped`), wheels (`1197 passed, 1 skipped`), independent data (`396 passed`), independent mining (`375 passed, 1 skipped`) and independent evaluation (`411 passed` and the mining-absence check green). No individual `RECORD` branch report was present in the quiet wheel summary.

##### Closing question

Should the standard wheel job provide explicit evidence that every CLI reached the installed packages and that wheel-backed `RECORD` refused admission, or is that evidence expected from a separate targeted check?

##### Unchecked checks

1. Compare pytest and every relevant CLI child’s resolved module origins to the installed distributions and record interpreter prefixes on the executing runner.
2. Exercise an unmodified installed-wheel retry and a controlled source retry in which the first inspection updates a tracked ledger, followed by its isolated commit and successful rerun.
3. Enumerate the complete production cross-component import graph, including lazy and dynamic imports, against the intended shared modules.
