#### Reviewer 2 crossover · 28 December 2026

Pinned `main` `9857a9fb7d7b2c2172e67af9125c373f62426757`, tree `409cc845bc06cf34e3ba9cfad6597a0bd334b303`. `reviewer2/initial.md` was saved before I opened Reviewer 1's notes, the reference projections, or the prior findings. This crossover is static and hand-derived.

| Decision | Confidence and basis |
| --- | --- |
| Pass with existing disposition | High for the static writer/reader discrepancy. `publish_signals` refuses actual null using canonical non-null `score`; a correctly typed external bundle declaring this float nullable can carry a physical null into both CLI routes. This is the signal case under GA-2026-12-07-1 / OPEN-DATA-NULL-SIGNAL-SCORE-001. The prior findings already include the typed reader root and a signal scope extension. No new root or independent acceptance incident. |
| Pass with scope | High for the valid-input comparison at the engine. With unique, non-null, known and otherwise admitted keys, valid optional metadata, and the same finite score cells and other inputs, removing typed-null rows yields an identical full-calendar panel. The window, due/wait logic, eligible scores, orders, warnings, quantile membership and derived statistics therefore agree. A bundle hash, if supplied, identifies schema and rows independently of that panel. |
| Drop | General row-inert wording, any measured runtime finding, and any claimed change in portfolio or P&L between the valid-key typed-null and omitted-row controls. A present null row can still fail duplicate/key validation or the optional search-date lower bound before the panel exists. A finite zero is a different counterfactual. |
| Keep as scoped correction | Reject populated null `signals.score` in the shared typed `read_signals` path feeding both evaluation commands. A broader `nullable` declaration with all finite values can remain readable; broad declarations and actual missing values are separate compatibility cases. Preserve the generic per-manifest rules and the legitimate open-ended universe `end_date`. |

##### Reference projection review

- The first two cases hand-check as decisions at 0 and 3, with scheduled next-open opportunities at 1 and 4. In the zero and mixed cases, a finite zero at 2 causes decisions at 0 and 2, with scheduled next opens at 1 and 3. Day 3 then precedes the next due day 4. I found no arithmetic error in the pairs under the stated delay and interval. The output supplies those pairs as literals and checks projections, so matching JSON verifies representation and expected data, with no simulation or independent schedule computation.
- Label the pairs as decision/session of a scheduled order opportunity. Each scored cross-section in the reference has only one finite name. At default base sizing `min_names=10` all targets are zero, and quantiles require at least two eligible names even at the smallest allowed bucket count. The phrase “nullable held name” assumes an unstated holding. A base-only holdings control could explicitly make the strategy long-only with `min_names=1`, `long_fraction=1`, `short_fraction=0`, use complete warm-up bars before the six evaluated sessions and allow uncapped fills. Then it holds A after session 1 and the finite B score at session 2 can switch it to B on session 3, with or without A's null. Keep the 51-name actual-default hand control in the blind pass for positive holdings on both routes.
- `normalized_events` filters only `None`. Its labelling as a finite projection is accurate on the fixture's finite-or-None domain. It says nothing about CSV blanks, source NaN, infinity, `pd.NA`, timestamps or hash failures. Preserve the static product trace for those cases. The generic bundle reader rejects duplicate primary keys before the CLI engine; an unknown instrument or off-calendar date triggers a distinct engine precheck. Combining those two errors as “unknown key” is fine for a schematic reduction.
- The search date control is underspecified as a derivative of `REFERENCE`. With confirmation start 2, that literal has a finite score on day 0 and would reject in both present/absent cases. As a standalone control set retained finite rows on day 3 or later and place the null on known session 1. Only then does dropping it change the `_check_signal_window` result. Moving the null to session 2 provides an equality boundary; `source=confirm` with valid fixed-formula metadata gives the separate compatible branch.
- All-null input with a valid key and a truly empty typed bundle take the same default `no signals fall on market sessions` route. With a configured valid multi-session interval they take the `no signal falls in the evaluation window` route. A configured interval of fewer than two market sessions fails the length guard first in both. The distinction does not depend on the signal hash or schema metadata when validation has already passed.
- The optional price floor branch does not count a null `score` as a missing `close_as_traded` exclusion. The counter starts from the finite-score tradable mask. The optional universe uses `end_date` null for open membership directly, and the CSV/Parquet row round-trip fixture checks null ends. A blanket missing-value sweep would therefore change a valid universe contract. [Engine mask](https://github.com/sasasqt/invest/blob/9857a9fb7d7b2c2172e67af9125c373f62426757/strategy-evaluation/src/invest_evaluation/engine.py#L682-L728) [Open-ended universe](https://github.com/sasasqt/invest/blob/9857a9fb7d7b2c2172e67af9125c373f62426757/data-pipeline/data-preparation/src/invest_data/pit.py#L12-L38)

##### Counterfactual and closing answer

In the same finite-scored sample and storage formats, a populated null under `nullable: true` should produce a specific `--signals` early rejection after a typed reader correction, while physically absent rows and a broad score declaration carrying finite values should continue as before. Keep a well-formed open-ended universe and finite-zero score as controls. A present, otherwise valid typed null would falsify the proposed distinction if it still reached the engine after the correction; equal accepted score panels leading to different scheduled dates, holdings or numerical reports would falsify the equivalence claim. Current evidence checks neither proposition in the running product. The observed source boundary and hand controls support preserving the existing signal scope, with no separate result-impact finding.

Three untested places remain `invest_data.cli` generic command paths, full `invest_evaluation.stats` and `validation` numerical internals, and actual product execution for an external bundle in each storage format. The artifact and parser expectations are static; the reference schedules were checked by hand. In the blind document, the bracketed field order `[type, name]` is a wording slip; the actual expression is `(name, type)` in `schemas.py:133–134`.

##### Exact checked ranges

| Pinned repository path | Inclusive ranges |
| --- | --- |
| `data-pipeline/data-preparation/src/invest_data/bundle.py` | 36–52, 75–192, 195–198, 287–449, 495–629, 645–691, 699–804, 844–954 |
| `data-pipeline/data-preparation/src/invest_data/schemas.py` | 24–35, 61–151, 199–219, 236–306, 310–396, 399–538 |
| `data-pipeline/data-preparation/src/invest_data/pit.py` | 1–43 |
| `data-mining-framework/src/invest_mining/inference.py` | 12–70 |
| `strategy-evaluation/pyproject.toml` | 12 |
| `strategy-evaluation/src/invest_evaluation/cli.py` | 13–73, 76–127, 130–375 |
| `strategy-evaluation/src/invest_evaluation/engine.py` | 42–123, 193–384, 400–500, 551–618, 620–846 |
| `strategy-evaluation/src/invest_evaluation/config.py` | 15–119, 138–178 |
| `strategy-evaluation/src/invest_evaluation/strategies.py` | 23–113, 165–216 |
| `strategy-evaluation/src/invest_evaluation/robustness.py` | 14–79 |
| `strategy-evaluation/src/invest_evaluation/quantiles.py` | 15–345, 395–438 |
| `strategy-evaluation/src/invest_evaluation/reporting.py` | 1–79 |
| `strategy-evaluation/README.md` | 3–28 |
| `docs/DATA_CONTRACT.md` | 36–47, 63–72 |
| `docs/REPORTING.md` | 1–45 |
| `data-pipeline/data-preparation/tests/test_bundle.py` | 15–130, 196–227, 643–677 |
| `data-pipeline/data-preparation/tests/test_coverage_schemas.py` | 28–128 |
| `data-pipeline/data-preparation/tests/test_dataset_keys.py` | 22–115 |
| `data-pipeline/data-preparation/tests/test_signal_metadata.py` | 14–96, 171–224, 279–330 |
| `data-pipeline/data-preparation/tests/test_point_in_time.py` | 17–67 |
| `strategy-evaluation/tests/test_sparse_signals.py` | 1–266 |
| `strategy-evaluation/tests/test_engine.py` | 351–371 |
| `strategy-evaluation/tests/test_quantiles.py` | 207–328 |
| `strategy-evaluation/tests/test_stats_and_cli.py` | 70–119, 667–720 |

Crossover-only audit inputs `reviewer1-initial.md` lines 1–7, `null-model.json` lines 1–274, `nullable_score_reference.py` lines 1–56, and `remote/findings.md` lines 124–126 and 157. The audit inputs were read as text.
