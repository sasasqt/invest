# Evidence for the 2026-11-18 checkpoint review

The scripts and outputs behind the numbers in the [checkpoint report](../2026-11-18-m3.md), pinned to `main` at `eb64ad8` (tag `checkpoint-m3-1`). Most were written and first run by the three reviewer sessions (R1 hand-offs, R2 statistics, R3 test health). The checkpoint session reran the ones marked *repeated* on a clean checkout of `eb64ad8`; *repeated 2026-12-31* means the rerun of that day, which gave the saved output again unless a row says otherwise. Everything else is reviewer-reported. All runs used synthetic data or the saved 2026-10-07 Yahoo snapshot, and nothing touched the reserved 2025+ window or the tracked ledger.

**Before running anything**, set these variables, all with absolute paths. The command blocks below were run as written from an empty `$OUT` on 2027-01-01. Parentheses around a block make it stop at its first failed command.

```sh
export INVEST=<checkout of eb64ad8, after `uv sync --frozen`>
export OUT=<empty scratch folder>
E=<this folder>  B="$INVEST/.venv/bin"  PY="$INVEST/.venv/bin/python"
```

No script deletes or overwrites earlier output. Each one writes to new folders or files under `$OUT`, or to the ones its arguments name, and stops when they exist: the shell scripts before they run anything, the Python scripts at the latest at the first path that is taken. To run a script again, use a new `$OUT`. One script edits files that exist: `run_mutants.py` writes each mutant into the copy of the checkout in `MUTATION_REPO` and restores the files afterwards, also when a second file cannot be written. Two runs on one copy take turns. A run that is killed leaves the last mutant in that copy. Outputs named `*.reviewer.out` or kept under `out/` are the reviewer's. Outputs named `*.repeat*` or kept under `out/repeat/` are the checkpoint session's.

**Changes to the scripts since they ran:**

- When they were committed, absolute paths became environment variables, and ruff formatted and linted the files (a file-level `noqa` covers long lines). In `run_cli_y.sh` that edit left an unmatched quote, so the committed copy did not run until 2026-12-31.
- On 2026-12-31, after the ChatGPT review of #61, `ntrials_lowered.sh`, `r1_import_frequency.sh`, `r1_signals_market_and_horizon.sh` and `ledger_paths.sh` began to check that `$OUT` holds the setup, and `r1_declared_timing_metadata.py` to refuse a folder that holds files.
- The same day added `compare_keyed.py`, `ledger_labels.sh`, `r1_matching_market_control.sh`, `causality_decisions_probe.py`, `run_decisions_probe.py`, `scan_history.py` and `checks/`.
- On 2027-01-01, after the next ChatGPT review, every script that deleted its earlier output stopped doing so, and `run_cli.sh`, `run_cli_y.sh`, `make_weekly.py`, `eval_weekly.py` and `run_mutants*.py` stopped writing over it. `run_cli.sh` and `run_cli_y.sh` also check their inputs and stop when one of their background commands fails. `run_mutants*.py` resolve `MUTATION_REPO`: with a relative path they tested the unchanged checkout, so every mutant seemed to survive (the saved outcomes include the kills, so those runs used an absolute path). The three comparers refuse a cut so early that no label is complete by then, and `compare_keyed.py` prints the two folders it compares. `r1_scale_invariance_probe.py` prints every formula that changes instead of the first ten. `r1_matching_market_control.sh` gained a run that changes only the market, and `scan_history.py` lists more files. `replay_snapshot.sh` is new.
- Every changed script was run again on 2027-01-01. The saved outputs of the control, the history scan and `compare_keyed.py` were replaced (the last one gained a line with the folder names). The other scripts gave their saved outputs again, apart from a timestamp in `ledger_paths.sh`. Of the mutants, M9, M18 and, from batch 3, M22, M23, M3q, M3p and M2p were run again, with the same outcomes.
- On 2027-01-02, after the ChatGPT review of that day, `r1_signals_market_and_horizon.sh` began to write into one new folder (`work/wrong_market`) and `run_mutants.py` to make its results file before the first test, so that of two overlapping runs with the same output path the second stops. `r1_import_frequency.sh` and `ledger_paths.sh` pass paths to Python as arguments, so a folder name may hold an apostrophe. `run_mutants.py` now runs all three batches, which had a copy of it each. It checks all edits of a mutant before it writes one (`mutation/applied.py`, new), runs the tests on the unchanged copy first, and stops when pytest cannot start, which exits with 1 like a failed test. It and `run_decisions_probe.py` refuse a folder whose name holds a colon, which Python would split into two: the unchanged checkout was tested there. `compare.py`, `compare_y.py` and `stats_check.py` exit with 1 when they find a difference. `r1_signals_market_and_horizon.sh` shows why an evaluation was refused, and `run_cli.sh` and `run_cli_y.sh` end the commands still running when one fails. `r1_scale_invariance_probe.py` compares the scores of every instrument and says where there are none. `settlement_basis.py` is new. These scripts were run again that day; apart from the scale probe's new lines, the new folder's name and a timestamp in `ledger_paths.sh` they gave the saved outputs, and M2, M9, M18, M22 and M2p the same outcomes.

[checks/test_evidence_scripts.py](checks/test_evidence_scripts.py) tests the scripts themselves, with stand-ins for the command-line tools. Every shell script parses, leaves earlier output untouched, and runs nothing when its scratch folder is wrong or a setup folder it reads is missing. `run_cli.sh` and `run_cli_y.sh` stop when a command fails, and the commands still running with them. The market control notices a changed universe. A mutant is tested in the copy it was written to and taken out again, and it does not count as killed when its tests fail on the unchanged copy or pytest cannot start. Every shell script also finishes below folders whose names hold spaces, quotes and a dollar sign. The comparison by key reports a missing row, an unmatched key and a changed value in every table it reads, and compares only labels complete by the cut. The Yahoo replay runs nothing unless `snapshot.json` is the saved one. The history scan lists a raw snapshot file that a later commit removed. CI does not collect this folder. Run it from a checkout of this repository with `uv run pytest docs/reviews/2026-11-18-m3/checks` (about a minute).

Not saved: the output of three checks the checkpoint session ran itself, which are the comparison across reports in section 1 of the report, the README commands, and the further test trees run for M16 and M17.

Not committed: the Yahoo snapshot and any output that prints its rows (vendor terms), and the bug-hunt findings ledger behind the escapes log, which by the project's rule stays outside the repository; its open rows are mirrored in [docs/audits/open-bugs.md](../../audits/open-bugs.md).

## REVIEW-57: size of the factor confirmation test ([hac/](hac/))

| Script | What it does | Seed, replications | Result |
|---|---|---|---|
| `null_hac_ma.py [reps] [seed]` | Feeds MA(h−1) IC series with mean 0 (what `h`-day overlapping labels give a persistent factor) to `newey_west_mean_test` with `newey_west_lags(n, h)`, the call `search.confirm` makes, and counts one-sided 5% rejections for n ∈ {60, 250, 750} and h ∈ {1, 5, 10, 20}. Also prints the share of the true long-run variance Bartlett weights at lag `h` capture (0.733 at h = 5, 0.683 at h = 20). | Seed 5, 4,000 (reviewer). *Repeated:* seed 5, 4,000 (identical output) and seed 6, 4,000. | n = 60: 0.105 (h = 5), 0.203 (h = 20). n = 250: 0.081, 0.119. Seed 6: 0.105, 0.201; 0.084, 0.115. Nominal 0.050; standard error 0.004 to 0.006 at these rates. Negative control: h = 1 gives 0.050 and 0.052 at n = 750, 0.059 and 0.054 at n = 250, and 0.061 and 0.059 at n = 60, so up to 0.011 of the excess in short samples is not due to overlap. |
| `null_hac.py [reps] [sessions] [seed]` | The same test on the real pipeline: random-walk opens for 60 names, a factor independent of returns that is AR(1) over time (ρ = 0 or 0.98), `forward_returns`, Spearman `daily_ic`. The `sessions` input is 300 and leaves 301 dates with a label at every horizon. | Seed 2026, 400 (reviewer). *Repeated:* seed 7, 2,000. | Persistent factor (ρ = 0.98): 0.072 (h = 5) and 0.120 (h = 20) at 400 replications, standard error about 0.013 and 0.016. *Repeat:* 0.088 and 0.114 at 2,000, standard error about 0.006 and 0.007. Negative control: h = 1 gives 0.062 and 0.051. With ρ = 0 the IC series is barely autocorrelated, and the rate is 0.051 to 0.059 in the repeat. The reviewer's 400 replications gave 0.052 and 0.058, and 0.085 at h = 20, which the repeat does not confirm (0.059). |
| `fix_direction.py` | Checks whether a longer Bartlett lag alone fixes the size. | Seed 9, 3,000: `"$PY" "$E/hac/fix_direction.py"`. *Repeated 2026-12-31.* | A lag of 2h or 3h still gives 0.068 at n = 250 and h = 5, and 0.083 or 0.080 at n = 750 and h = 20, so a longer lag alone is not enough. |

The ChatGPT review of #61 derived the same variance shares (0.7333 and 0.6833) independently.

## REVIEW-58 to REVIEW-61: hand-offs ([handoffs/](handoffs/))

The R1 scripts expect two synthetic markets and a search under `$OUT/work`:

```sh
W="$OUT/work"
"$B"/invest-data synthetic --seed 7 --out "$W/syn7" --universe-out "$W/uni7" --fundamentals-out "$W/fund7"
"$B"/invest-data synthetic --seed 8 --out "$W/syn8" --universe-out "$W/uni8" --fundamentals-out "$W/fund8"
"$B"/invest-mine search --data "$W/syn7" --universe "$W/uni7" --trials 200 --ledger "$W/ledger.jsonl" --out "$W/search7"
"$B"/invest-mine export --data "$W/syn7" --universe "$W/uni7" --from-search "$W/search7" --out "$W/sig7"
```

The R2 scripts, and the scripts here that take a `<market>`, expect a different layout: the default synthetic market and a 40-trial search under `$OUT/syn`. Two seeds are involved, and both are the defaults: the market's is 7 and the search's is 0. That search writes the factor `f_f4031d273d5d`, which `ntrials_lowered.sh` exports:

```sh
D="$OUT/syn"
"$B"/invest-data synthetic --seed 7 --out "$D/market" --format parquet --universe-out "$D/universe" --fundamentals-out "$D/fundamentals"
"$B"/invest-mine search --seed 0 --data "$D/market" --universe "$D/universe" --trials 40 --ledger "$D/ledger.jsonl" --out "$D/search"
```

With and without the two `--seed` options, these commands gave the same market (content hash `8b27d0a14384df22…`) and the same five factors.

| Script | Finding | Expected if correct | Observed |
|---|---|---|---|
| `r1_import_frequency.sh` | REVIEW-59 (R1-1) | `import-csv` refuses weekly or Saturday-dated bars, or declares their real spacing | Both publish as `frequency: "1d"`, calendar `XNYS`; the weekly bundle evaluates with exit 0, annualised at 252. *Repeated* (`out/repeat/r1-1.txt`). |
| `weekly/make_weekly.py`, `weekly/eval_weekly.py` (R3), with the [commands below](#weekly-bars) | REVIEW-59 (R3-1) | A weekly bundle is refused, or its metrics are annualised weekly | CAGR 16.1% and Sharpe 0.66 with status `ok`. *Repeated 2026-12-31:* CAGR 0.1607, Sharpe 0.6624. The same run with `annualization` 52 in its config gives 0.0293 and 0.2866 (2027-01-02, `out/repeat/weekly.txt`). `weekly/RESULT.txt` estimates 3.1% and 0.30 by re-annualising the result only, which leaves borrow costs charged per day. |
| `r1_declared_timing_metadata.py <out dir>` | REVIEW-59 (R1-4) | A universe declared with an inclusive end, or fundamentals declared known at the next open, are refused or read as declared | Both are read with the contract's own convention: the member drops one session early, and the value is used at the close one session early. Signals with another `available_at` are refused (the control). *Repeated* (`out/repeat/r1-4.txt`). |
| `r1_signals_market_and_horizon.sh` | REVIEW-58 (R1-2), REVIEW-60 (R1-3) | Evaluation refuses, or at least warns about, signals scored on another market, and shows the factor's horizon beside the holding period | Signals scored on seed 7 and evaluated on seed 8 exit 0 with `confirmation_passed` and no warning about the market (the one warning, about SYN044, is a missing closing price); the manifest records no market identity for the signals; horizon 1 against `rebalance_every` 5, and `report.md` never mentions the horizon. *Repeated* (`out/repeat/r1-2_3.txt`). |
| `r1_matching_market_control.sh` (2026-12-31, changed 2027-01-01) | REVIEW-58, control | The same signals, config and universe on the market they were scored on and on seed 8, so that only the market differs (the script compares the content hashes of the bundles it passed) | Net CAGR +13.6% with no warning on seed 7, −11.6% with the closing-price warning on seed 8 (`out/repeat/r1_matching_market_control.txt`). With seed 8's universe as well it is −11.5%, the run of `r1_signals_market_and_horizon.sh` and the figure in the report. |
| `r1_timing_parity.py "$OUT/syn/market"` | Label convention (checked, consistent) | The engine's holding return for one decision equals the mining label when `rebalance_every = h` and `delay = 0` | Equal to 1e-12 for the one decision tested: one name, h = 5, no costs. *Repeated 2026-12-31.* |
| `r1_bucket_rule_parity.py` | Bucket and tail rules (checked, consistent) | Mining and evaluation assign the same members | 0 mismatches in 377 random cross-sections, 182 of them with ties. The other 23 of the 400 draws have fewer names than buckets and are skipped. *Repeated 2026-12-31.* |
| `r1_scale_invariance_probe.py "$OUT/syn/market"` | Price-level scale check (checked) | No formula the check accepts changes under an earlier rescale | 421 accepted formulas, 328 of them distinct, on the first 200 sessions of the synthetic market. After SYN003's earlier prices are multiplied by 0.37, its own scores change in 13, all through `ts_corr` or `ts_std`, whose rounding residue is REVIEW-47 and REVIEW-48: four by up to 1.6e-4, 0.47, 0.74 and 1.2, nine by less than 1e-6. In 376 they stay the same, and in 32 SYN003 has no score in the window. Another instrument's scores change in one of the 13 (`cs_rank` of a `ts_corr`) and in no other formula; 29 have no score for any instrument in the window. *Repeated 2026-12-31 and 2027-01-01; since 2027-01-02 with the other instruments* (`out/repeat/r1_scale_invariance_probe.txt`; the reviewer's output covers SYN003 only and lists ten of the 13). |
| `r1_trade_blotter_units.py "$OUT/hist/eval" "$SNAPSHOT"` ([Yahoo replay](#yahoo-replay)) | REVIEW-61 (R1-5) | `trades.csv` says its units are adjusted, or shows as-traded values | Adjusted units without a statement. The output prints vendor-derived prices, so it is not committed. |
| `settlement_basis.py` (2027-01-02) | REVIEW-61 | A delisting settlement is taken on a stated basis | It enters as given: with two adjusted shares per real share, a stock bought and settled at 80 as traded (40 adjusted) has P&L 0 when 40 is supplied, and +100% in both the P&L and the universe benchmark when 80 is (`out/repeat/settlement_basis.txt`). |
| `yahoo_split_check.py "$SNAPSHOT"` | The project's total-return adjustment (`total_return_adjust`) on AAPL, NVDA, TSLA, GOOGL and AMZN (checked) | `close × volume` unchanged by the adjustment, and Yahoo's closes already adjusted for splits | Largest relative difference 2.2e-16 over each name's whole history. On the day of each name's split (4:1 to 20:1, 2020 to 2022) Yahoo's close moves by 13% at most, so its closes already account for the split. *Repeated 2026-12-31 and 2027-01-01.* The output prints snapshot rows, so it is not committed. |
| `ntrials_lowered.sh` | K8 remainder (known, documented) | Without search evidence an explicit `--n-trials` replaces the bundle's count | It does, and it can turn a verdict into `supported`; with search evidence the lower value is refused, which this script does not run (`test_cli_refuses_fewer_trials_than_the_search_family` does). *Repeated*, and again on 2026-12-31 with a relative and an absolute `$OUT`, from an empty `$OUT` with the `$OUT/syn` setup above (`out/repeat/ntrials_lowered.txt`): the recorded 47 trials give DSR 0.836, check `fail` and portfolio `inconclusive`; `--n-trials 1` exits 0 with DSR 0.999 and portfolio `supported`. |
| `recheck_bh_2026_10_21_2.py "$OUT/syn/market"` | BH-2026-10-21-2 (fixed by #58) | A member settled at 0 counts −100% in the universe benchmark | It does. *Repeated 2026-12-31.* |

### Weekly bars

```sh
(set -e
mkdir "$OUT/weekly" "$OUT/weekly/out"
cd "$OUT/weekly"
"$PY" "$E/handoffs/weekly/make_weekly.py"
"$B"/invest-data import-csv out/weekly.csv --out out/market --dataset-id weekly --currency USD --calendar XNYS --price-adjustment total_return_adjusted
"$PY" "$E/handoffs/weekly/eval_weekly.py"
"$B"/invest-eval run --data out/market --signals out/signals --config out/config.json --no-scenarios --out out/eval
sed 's/"annualization": 252/"annualization": 52/' out/config.json > out/config52.json
"$B"/invest-eval run --data out/market --signals out/signals --config out/config52.json --no-scenarios --out out/eval52
)
```

## Research validity ([research/](research/))

| Script | Check | Result (reviewer-reported unless marked *repeated*) |
|---|---|---|
| `perturb/make_perturbed.py`, `perturb/run_cli.sh`, `perturb/compare.py`, `compare_keyed.py` | Changing prices, volume, bars, universe intervals and fundamentals strictly after 2021-06-15 leaves the compared rows up to that date unchanged, on synthetic data. [Commands and scope](#leak-test-commands-and-scope) | `perturb/compare.out`: every compared row is the same. *Repeated 2026-12-31 and 2027-01-01.* By key, with the signals exported from the changed data (`perturb/compare_keyed.repeat.out`) and, since 2027-01-01, with the original signals evaluated on the changed data (`perturb/compare_keyed_original_signals.repeat.out`): 16 tables and 144,695 rows each, all equal. The original signals reach only the backtest and the quantile portfolios (5 tables, 6,690 rows); the other 11 tables of that run repeat the first comparison. Control (`perturb/compare_keyed.next-session.repeat.out`): with the cut one session later, 14 of the 16 tables differ. |
| `yahoo/replay_snapshot.sh`, `yahoo/make_yahoo.py`, `yahoo/run_cli_y.sh`, `yahoo/compare_y.py`, `compare_keyed.py` | The same on the Yahoo replay for prices, volume and bars after 2017-06-30 (Y1), and a later corporate action that rescales the bars up to that date (Y2) | `yahoo/compare_y.out`: Y1 and Y2 the same within its tolerances. *Repeated 2026-12-31 and 2027-01-01.* By key (`yahoo/compare_keyed_y1.repeat.out`, `compare_keyed_y2.repeat.out`): 15 tables, 1,120,342 rows; Y1 equal with no tolerance, Y2 within the tolerances below. |
| `ledger/ledger_labels.sh` (2026-12-31) | What each command does with and without `--ledger` | `ledger/ledger_labels.repeat.out`: a search that confirms on the reserved window is `unrecorded` without a ledger, `confirmatory` the first time with one, and `exploratory` the second time or after a recorded `evaluate`. `evaluate` refuses the window only with `--ledger` and only until a confirmation has used it; `export` and `invest-eval` never refuse it. |
| `ledger/ledger_paths.sh` | Reserved-window and reuse paths through the command-line tools, on a new temporary ledger. Needs the `$OUT/syn` setup in the [hand-offs section](#review-58-to-review-61-hand-offs-handoffs) | `ledger/ledger_paths.out`. *Repeated* from an empty `$OUT` (`ledger/ledger_paths.repeat.out`): the same output apart from the reservation's timestamp. |
| `stats_check.py` | PSR, DSR, the expected maximum Sharpe, both HAC t-statistics, Holm, Benjamini-Hochberg and rank IC with ties against the published formulas, one example each, and the mean block length of the bootstrap for a requested 8 | `stats_check.out`: all match, the block length within 2%. From the 2014 DSR paper's example the library is checked on the expected maximum (0.1132 a day); the paper's DSR of 0.9004 then follows from the script's own formula. *Repeated 2026-12-31.* |
| `null_verdict_stats.py` | Null size of the bootstrap Sharpe interval's lower bound and of PSR on 500 independent daily returns, normal and t with 3 degrees of freedom (not of the upper bound) | `null_verdict_stats.out`: within one standard error of their nominal rates (300 replications). *Repeated 2026-12-31.* |
| `known_recheck.py` | Known findings BH-2026-11-18-2 and BH-2026-11-18-3 | They reproduce. *Repeated 2026-12-31 and 2027-01-02* (`known_recheck.repeat.out`). |
| [`history/scan_history.py`](history/scan_history.py) `<full clone>` (2026-12-31, changed 2027-01-01) | Known credential formats and private addresses in every file version and message of the 69 commits up to `eb64ad8`, including the 19 before `d750df0` that the review missed. It also lists every path in those commits except `.py`, `.sh`, `.md`, `.yml`, `.yaml` and `.toml` files | `history/scan_history.repeat.out`: one match, the made-up proxy login of a test (`user:NOT_A_SECRET`). Of the 30 listed paths, four are in the 19 earlier commits: `.gitignore`, `uv.lock`, the example config `quantile_long_short.json` and `scripts/sp100_members.txt`, a list of S&P 100 tickers. None of the four holds prices or volumes. The scan does not look for data written inside a file of the six suffixes it leaves out. |

### Leak test: commands and scope

The index did not record the arguments of the 2026-11-18 runs. The two cut dates below are recovered from the row counts in the saved outputs, and the commands give `perturb/compare.out` and `yahoo/compare_y.out` again, line for line.

#### Synthetic

After the `$OUT/syn` setup:

```sh
(set -e
cd "$OUT"
bash "$E/research/perturb/run_cli.sh" syn outO
"$PY" "$E/research/perturb/make_perturbed.py" syn P 2021-06-15
bash "$E/research/perturb/run_cli.sh" P outP
bash "$E/research/perturb/run_cli.sh" P outPO outO/sig1   # changed bars, original signals
"$PY" "$E/research/perturb/compare.py" outO outP 2021-06-15 outPO
"$PY" "$E/research/compare_keyed.py" outO outP 2021-06-15
"$PY" "$E/research/compare_keyed.py" outO outPO 2021-06-15
"$PY" "$E/research/compare_keyed.py" outO outP 2021-06-16 || true   # control: one session later, 14 of 16 tables differ
)
```

#### Yahoo replay

This needs the saved snapshot of 2026-10-07, which may not be published (vendor terms), so only someone who holds it can repeat this part. The first script stops before it runs anything unless `$SNAPSHOT` holds the `snapshot.json` of that day, compared with the copy the repository keeps. Without that check the workflow would download from Yahoo when the file is missing.

```sh
export SNAPSHOT=<folder of the saved snapshot, the one with snapshot.json>
(set -e
bash "$E/research/yahoo/replay_snapshot.sh"   # writes $OUT/hist
export EVAL_CONFIG="$OUT/hist/eval-config.json"
Y="$OUT/Y"; mkdir "$Y" "$Y/YO"
ln -s "$OUT/hist/data/market" "$Y/YO/market"; cp "$E/research/yahoo/exprs.txt" "$Y/"
"$PY" "$E/research/yahoo/make_yahoo.py" "$Y/YO/market" "$Y" 2017-06-30
for t in YO Y1 Y2; do bash "$E/research/yahoo/run_cli_y.sh" "$Y/$t" "$Y/out_$t"; done
"$PY" "$E/research/yahoo/compare_y.py" "$Y" 2017-06-30
"$PY" "$E/research/compare_keyed.py" "$Y/out_YO" "$Y/out_Y1" 2017-06-30
"$PY" "$E/research/compare_keyed.py" "$Y/out_YO" "$Y/out_Y2" 2017-06-30 --rtol 1e-9 --atol 1e-12 --rescaled-prices
)
```

#### What each comparison covers

| | Synthetic | Yahoo Y1 | Yahoo Y2 |
|---|---|---|---|
| Changed | After the cut: prices, volume, 5% of the bars removed, universe intervals, fundamentals | After the cut: prices, volume, 3% of the bars removed | Up to the cut: prices × and volume ÷ one factor per instrument |
| Inputs the tools read | Market, universe, fundamentals | Market only | Market only |
| `compare.py`, `compare_y.py` (2026-11-18) | Signals, diagnostics, daily rows, trades, memberships and bucket returns. Every column, within 1e-12 relative. Rows matched by position | The same tables, but 12 of 22 daily columns and 5 of 10 trade columns (not the status, reason, decision date, shares or price). Signals exact and matched by key; the rest by position, within 1e-12 relative or up to 1e-6 absolute | As Y1, within 1e-9 relative or up to 1e-6 absolute |
| `compare_keyed.py` (2026-12-31) | The same tables plus closed episodes, for both runs on the changed data. Every column, no tolerance. Rows matched by key | The same, for the one run | The same, within 1e-9 relative or 1e-12 absolute; trade prices and shares checked for one factor per instrument and an equal product |

Neither comparison covers whole-sample summaries (metrics, statistics, verdicts, reports), episodes still open at the cut, or what the runs do not use (`search`, `confirm`, stress scenarios, delisting settlements, an external benchmark).

## REVIEW-62 to REVIEW-64: mutation sample ([mutation/](mutation/))

`mutants.py`, `mutants2.py` and `mutants3.py` define each mutant as an exact edit (file, original text, replacement), the test named for the behavior, and a wider test set to try when the named test passes. `run_mutants.py` applies one mutant at a time to a throwaway copy of the checkout, runs the named test with `pytest -x`, runs the wider set if it survives, and restores the file. Without arguments it takes all three batches, otherwise the mutants named. Run it with `MUTATION_REPO=<throwaway copy of eb64ad8, not $INVEST>`, `INVEST` and `MUTATION_OUT=<folder without earlier results>` set. `results*_all.json` hold the reviewer's outcomes, one record per mutant with the tail of each pytest run.

Mutants M1 to M18, M21, M22, M23 and M25 are 22 distinct mutants. Each changes one line, except M18, which changes one line in each of two files (`diagnostics.py` and `strategies.py`). In batch 3, M1e, M3q, M3p and M2p rerun M1, M3 and M2 against other tests: `tests/test_pipeline.py`, the quantile causality test and `causality_variant_probe.py`, the release-gate causality test with `rebalance_every` 1 as well as 5. Like that test, the probe compares equity up to the cut and nothing else.

- The named test kills 14 of the 22. The wider sets kill six more, so the whole suite kills 20.
- M16 (no missing-mark warning) and M17 (a no-op `capital_x10`) survive the whole suite: REVIEW-64.
- M1e (`min_price` on the adjusted close) and M25 (no price-level scale check) survive `tests/test_pipeline.py`, which unit tests catch: REVIEW-62.
- M3 (scores one session ahead) survives the release-gate causality test at `rebalance_every` 5 and fails it at 1. M2 (liquidity one session ahead) survives both: REVIEW-63.
- `causality_decisions_probe.py` (2026-12-31; `"$PY" "$E/mutation/run_decisions_probe.py"` runs it and the variant probe on the checkout and on copies with M2 and M3) compares the decisions up to the cut (eligibility, score and weight, by key) and the liquidity estimate behind each order. M3 fails its decision test at both settings. M2 passes that test and fails only the liquidity test (`causality_decisions_probe.repeat.out`), so comparing decisions alone would not catch M2 at the default `min_adv_dollar` of 0 when only later prices change, as here. Removing a name's bar in the session after the cut would show it, because a name without a liquidity estimate cannot be traded.
- `stale_mark_warning.py` shows the warning exists on the checkout (`stale_mark_warning.repeat.out`), so M16's survival is a missing test, not missing code.

*Repeated:* the checkpoint session reran all three batches on a clean copy of `eb64ad8` on 2026-11-19 (`repeat/`). All 26 outcomes matched the reviewer's. It also ran the test trees outside M16's and M17's wider set (the data and mining tests, `tests/test_quantile_consistency.py` and `tests/test_check_coverage_floors.py`) with each mutant applied, and both passed. On 2027-01-01 it ran the remaining test files (`tests/test_save_run.py`, `tests/test_markdown_links.py` and `audits/gpt/runner/`) as well. Two runner tests about a linked Git object store failed, and they fail in the same way without a mutant, because that session's tools refuse to run Git in such a folder. So no test kills either of the two.
