# Data mining framework

Component folder: `data-mining-framework/`. Development branches follow the shared [Git guidelines](../GIT_GUIDELINES.md).

Implementation progress is tracked in the shared [roadmap](../ROADMAP.md) and [TODO list](../TODO.md). A known causal formula and frozen signals come first; automated search and learned models follow verified evaluation and robustness checks.

Package `invest_mining` consumes datasets described by [the dataset contract](../docs/DATA_CONTRACT.md). Implemented: typed causal expressions with a safe parser and versioned operator semantics, point-in-time fundamentals as `fund_<field>` features, the as-traded close as `close_as_traded`, cross-sectional operators restricted to the point-in-time universe, and a scale check that refuses formulas a later split or dividend could change (`expressions.py`); IC/rank IC, HAC tests, quantile and tail diagnostics with small-sample statuses (`evaluate --min-tail-names`, default 5, and `--min-cross-section`), Holm/BH adjustments (`diagnostics.py`); a random-search baseline with a full trial ledger, purged chronological split, redundancy filter and one-shot Holm-adjusted confirmation (`search.py`); frozen factor artifacts (`artifact.py`); signal export (`inference.py`); and saved-result reports (`reporting.py`). `export --from-search` follows the frozen family's development order (HAC rank-IC t-statistic with redundancy filtering; `--rank` chooses a position) and exports from the first confirmation date, refusing an earlier `--start`. It never filters or ranks on confirmation outcomes, including rejected and inconclusive candidates. Signals record the number of search proposals as a validated positive integer `n_trials`. `search --ledger <file>` records the experiment in a [confirmation-use ledger](../README.md#confirmation-use-ledger) (`ledger.py`) and reports reused confirmation data as `exploratory`; `--confirm-start` starts confirmation on a date, such as a reserved window. `freeze` writes a frozen artifact for one formula specified before looking at the data (no fitting, `--orientation` given explicitly), with `n_trials = 1` and an empty training window; use it for a fixed baseline such as the 5-day reversal. `confirm` tests such a fixed formula once on a confirmation window, such as a reserved one, and records the use in a required ledger; it refuses search-selected factors, which must be confirmed with their family. `export` attaches the factor's confirmation evidence to the signals (`metadata.factor_evidence`: experiment id, confirmation use, outcome, window and statistics) after the factor is chosen: automatically with `--from-search`, and with `--confirmation <search or confirm output>` for `--factor`. It refuses evidence for another factor, experiment or horizon, and never uses it to choose the factor. Search evidence, with either option, starts the export at the confirmation period and refuses an earlier `--start`, because earlier decisions selected the factor. Only the search's own factor file, tagged with its experiment id, can take that evidence; a `freeze` artifact of the same formula would publish `n_trials = 1` for a searched formula. `--start` must be a `YYYY-MM-DD` date. A formula frozen after it appeared in a search, then exported without evidence or tested with `confirm`, still claims one trial: only each search's own `ledger.csv` lists the formulas it proposed, not the confirmation-use ledger that `confirm` checks, so `freeze` is only valid for formulas chosen in advance. Evidence v2 includes the tested horizon; v1 signals with evidence must be [re-exported from original results](../docs/DATA_CONTRACT.md#signal-confirmation-evidence) without rerunning confirmation or changing the ledger. Learned models (fitted transforms, ML predictors) and GP/MCTS/RL search are not implemented yet.

Every command that reads market bars refuses bars whose `price_adjustment` is not `total_return_adjusted`, before recording any ledger inspection: features and forward returns from unadjusted closes treat a split as a crash, and split-adjusted ones drop dividends. `evaluate` also checks its settings, the expression, any reserved window and that `--out` can take its outputs (its folders take new files where an output is missing, and earlier outputs open for replacing) before computing, and records its inspection only once the diagnostics exist; an undefined statistic, such as `rank_autocorrelation_1d` with fewer than five names, is written as null. `search` and `confirm` make the same `--out` check before the ledger records their experiment. A `search` rerun into the same `--out` replaces the earlier factor files, so `factors/` holds only the new family.

Every command that scores a formula (`evaluate`, `search`, `freeze`, `confirm`, `export`) refuses, with the reason and the form to use instead, a formula whose value a later split or dividend could change, before reading data or recording anything in the ledger (`check_scale_free`; BH-2026-11-10-1, the rule the user chose on 2026-11-11). Bars are adjusted backwards: a corporate action after date T multiplies an instrument's earlier open, high, low and close by one constant and its volume by the inverse, so a level such as `cs_rank(-close)` ranks names by splits they have not made yet. Allowed: ratios and returns (`close / delay(close, 5) - 1`, `(high - low) / close`, `close / ts_max(close, 252)`), log differences (`delta(log(close), 5)`), `ts_rank` and `ts_corr` of levels, `sign(delta(close, 5))`, `volume / ts_mean(volume, 20)`, `dollar_volume` and `log(dollar_volume)`, `fund_<field>` alone, and the as-traded close `close_as_traded` with `log`, arithmetic, constants (`sign(close_as_traded - 5)`) and cross-sectional operators; the as-traded open is `open * close_as_traded / close` (likewise high and low) and shares traded are `volume * close / close_as_traded`. Refused: adjusted levels as the formula's value or under `cs_rank`, `cs_zscore` or `cs_demean`, with or without `log` (`cs_rank(log(close))`, `cs_rank(volume)`, `fund_eps / close`); price changes in adjusted units (`delta(close, 5)`; use `delta(close, 5) / close`); any time-series operator over `close_as_traded`, where a split shows as a jump; and `close / close_as_traded`, the adjustment factor itself. A formula that reads `close_as_traded` is refused where that column has no value for any name it scores: a bundle without the column or with an empty one (Yahoo bundles never have it), a `confirm` window without values (values before the window do not count; with values on too few dates for the test, `confirm` refuses like any window too short), an `export` from a `--start` without values, and names outside `--universe`, which are never scored. With `--ledger`, `evaluate` and `confirm` check this only after the ledger allows the run, so a run the ledger refuses gets the ledger's message whether or not reserved rows hold values. Where the column has gaps, the formula is missing on those cells, so fewer names are scored there. Per-share fundamentals over the as-traded close (`fund_eps / close_as_traded`) are allowed; they must be as reported at the time, which the data contract does not declare, so the check cannot tell. `search` draws again whenever its grammar produces a refused formula and never reads `close_as_traded`. The library function `evaluate` still computes any formula. The check covers price and volume levels only: rounding residue that `ts_std`, `ts_corr` and `cs_zscore` leave on windows of equal values (a flat fundamental or `ts_max`, or `ts_corr(x, x)`) can still move earlier values after a later dividend, and their absolute threshold of 1e-12 can drop or keep values of very small scaled quantities, as in `ts_std(close / volume, 5) / (close / volume)`, even after an exact split (REVIEW-47, REVIEW-48). Factors, signals and reports made before this check from formulas it now refuses keep their old values; check each formula with `freeze --expr '<formula>' --horizon 1 --out <scratch file>`, which reads no data and records nothing (delete the scratch file afterwards; `evaluate` of an allowed formula reads the data and, with `--ledger`, records an inspection), and re-export from an allowed formula. The parser takes formulas nested at most 150 operators deep (`MAX_DEPTH`; a sum of n terms nests n - 1 deep), so that every command, the factor file and Python 3.11's stack can take any formula it accepts.

Inspect confirmation evidence separately from portfolio results. Choose the replay rank and trading rule before examining confirmation results; choosing them afterward requires a separate untouched period for final portfolio validation.

`confirm` permits a zero-lookback formula such as `close / open` to start on the dataset's first session; its ledger history is explicitly null. A formula with a positive lookback requires preceding sessions. Empty history never bypasses checks for previously inspected or confirmed dates.

```sh
uv run invest-mine evaluate --data <market bundle> [--universe <bundle>] [--fundamentals <bundle>] \
  --expr "cs_rank(-delta(close, 5) / close)" [--orientation 1] [--horizon 1] --out <dir>
uv run invest-mine search --data <market bundle> --trials 200 --seed 0 [--horizon 1] \
  [--dev-fraction 0.6] [--embargo 0] [--top-k 5] [--ledger <ledger.jsonl>] \
  [--confirm-start <date>] [--require-confirmatory] --out <dir>
uv run invest-mine ledger reserve|inspect|check --ledger <ledger.jsonl> --start <date> [--end <date>]
uv run invest-mine export --data <market bundle> --from-search <dir> [--rank 1] --out <signals>
uv run invest-mine export --data <market bundle> --factor <dir>/factors/<id>.json [--start <date>] \
  [--confirmation <search or confirm output>] --out <signals>
uv run invest-mine freeze --expr "close / delay(close, 5) - 1" --horizon 5 --orientation -1 --out <factor.json>
uv run invest-mine confirm --data <market bundle> --factor <factor.json> --confirm-start <date> \
  --ledger <ledger.jsonl> [--require-confirmatory] --out <dir>
uv run pytest data-mining-framework
```

`export` attaches evidence (`--from-search`, or `--confirmation`) only when its `--universe` and `--fundamentals` are the bundles the confirmation used, compared by content hash (a confirmation on a bundle without a content hash recorded none, so its evidence also passes an export without that option); to score the factor on other inputs, export its factor file without `--confirmation` (see [factor and portfolio verdicts](../README.md#factor-and-portfolio-verdicts)).

`evaluate --orientation {-1,1}` applies the direction frozen before diagnostics and records it in `config.json` and `metrics.json`; the default is 1. Use the frozen factor's orientation when comparing its diagnostic buckets with exported-score portfolios. Tail tables keep assigned-name counts separate from observed-outcome coverage. A tail needs at least `--min-tail-names` assigned and observed names (default 5) on each date with any observable labels among scored names; otherwise its status is `insufficient_data` and its mean is withheld. Dates with no observable labels, including an unfinished horizon at the sample's end, are excluded from the coverage check and counted separately. A tail with no usable outcome dates is always insufficient. Deciles follow the same rule: `tables/quantile_summary.csv` gives each decile's counts, coverage, mean forward return, `status` and `reason`, `tables/quantile_returns.csv` leaves a decile's daily mean empty on a date with fewer than `--min-tail-names` observed outcomes, and the figure draws a bar only for `ok` deciles. The figure's top-minus-bottom line splits capital over `h` staggered cohorts, each holding the overlapping `h`-day spread from every `h`-th date, so no day is compounded twice; undefined dates are gaps. The line is indexed by decision date: each point already includes the `h`-day outcome of the spread decided that day (a hold from the open of `t + 1` to the open of `t + 1 + h`, known only then), so it is a forward-outcome diagnostic, not wealth realised by that date. Bottom `f` holds average-rank percentiles `p ≤ f` and top `f` holds `q ≤ f`, with `q` counted from the highest score, so both tails hold the same names a reversed score would put in the other. Deciles follow the same mirrored rule (names with `p ≤ q` get `ceil(p × n)`, the others `n + 1 − ceil(q × n)`), so q1 and q10 equal the 10% tails; `config.json` records `bucket_rule` and `tail_rule`. `--min-cross-section` (recorded as `max(buckets, value)` in `config.json`) skips dates with fewer scored names in deciles and tails; pass the evaluation config's `strategy.min_names` to use the bucket portfolios' threshold. Portfolios count only decision-time eligible names, so dates can still differ when eligibility filters remove names.

Read the [factor-mining literature review](LITERATURE_REVIEW.md) for industry-oriented papers, AST and gradient-based methods, exploration versus exploitation, evaluation requirements, and a staged implementation roadmap.

The [primary-source catalog](PRIMARY_SOURCE_CATALOG.md) records the expanded arXiv search, with versioned paper links and evidence limits.

Every mined alpha must follow the [robustness and statistical validation protocol](ALPHA_VALIDATION.md) before promotion. It specifies temporal holdouts, dependence-aware uncertainty, multiple-testing control, stress scenarios, redundancy checks, and report requirements.

Use the shared [quantile analysis](../docs/QUANTILE_ANALYSIS.md) and [reporting/visualization](../docs/REPORTING.md) specifications. Factor diagnostics and portfolio backtests have different meanings even when they display the same signal buckets.

## Responsibilities

- Load CSV, SQLite and Parquet bundles through the `invest_data` contract readers and validate their manifests and data.
- Discover factors and fit models through analysis, feature engineering, training, tuning, and reproducible result export.
- Apply frozen models and preprocessing in inference to publish timestamped signals.
- Evaluate factor and prediction quality; consume separately produced strategy reports when portfolio feedback is needed.
- Fit learned preprocessing on training data only, using the same fitted transformations for validation, testing, and inference.
- Record dataset identity, configuration, random seeds, model settings, and metrics with each result.

## Suggested structure

```text
data-mining-framework/src/invest_mining/
  domain/        # Dataset, experiment, and result models
  readers/       # Thin wrappers over the invest_data contract readers
  expressions/   # Typed factor ASTs and operators
  search/        # Factor-search strategies: GP, RL, MCTS, etc.
  features/      # Shared training/inference feature semantics
  models/        # Model definitions and fitted-artifact loading
  training/      # Fitting, tuning, and model selection
  inference/     # Apply frozen artifacts and publish signals
  diagnostics/   # Factor and prediction quality
  reporting/     # Saved-result reports and plots
  cli.py         # Thin command entry point
data-mining-framework/tests/
  unit/
  integration/
  fixtures/
```

Start with a dataset-reader interface and one representative analysis workflow. Introduce algorithm extension points when a second implementation needs them. Keep algorithm dependencies within this component. No downloader, source credentials, or pipeline imports are required to read a published bundle.

Trading rules, portfolio accounting, and execution simulation belong in [strategy evaluation](../strategy-evaluation/README.md). Search policies belong here. See the [architecture guide](../docs/ARCHITECTURE.md) for artifact boundaries and the distinction between factor diagnostics and strategy evaluation.

Each component has its own `pyproject.toml` and tests and installs independently; it depends on `invest-data` only for the public bundle contract. The tree above is the target layout. Today the package is flat modules (`expressions.py`, `diagnostics.py`, `search.py`, `ledger.py`, `artifact.py`, `inference.py`, `reporting.py`, `cli.py`) with tests directly under `tests/`; `domain/`, `features/`, `models/` and `training/` do not exist yet.

## Acceptance checks

Test the storage formats against independent contract fixtures, invalid-input errors, deterministic analysis, and training/evaluation separation. A smoke test must read a bundle and produce meaningful results. Follow [Python guidelines](../PYTHON_GUIDELINES.md) for linting, typing, packaging, and test quality.

Implement statistical calibration, causality, and robustness tests from the validation protocol. Factor confirmation and execution-aware strategy validation are separate outcomes; neither may be inferred from training scores alone.

## License

`AGPL-3.0-only`, like the rest of invest. [LICENSE](LICENSE) is a copy of the [root license](../LICENSE) so the package carries it; see the [README](../README.md#license) for who decides on later versions and for the additional term on the "AI-assisted work" line.
