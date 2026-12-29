#### Part 1: Blind review of fixed confirmation

Pinned source: `sasasqt/invest` main commit `649f1820fbf97cdfc98632ea06022b988300f5df`, tree `876b8d2e72d910ec9e3b195f8d769e5986e6b4fc`. This is a source review with standalone synthetic arithmetic. Product code and tests were never run. Reviewed local blobs matched the pinned tree. The artifact and report sources were also read through the connector at the exact commit.

**Tentative finding.** Fixed confirmation can consume a fresh reservation despite zero usable score–return pairs. `confirmatory` describes freshness. The terminal factor verdict is `inconclusive`, with the lower-level test marked `insufficient_data`. The real effect is on future use of the dates. [Fixed confirmation and persistence][confirm] · [Rank IC and mean test][ic] · [Reservation accounting][used]

##### Synthetic check

I modeled 12 prior sessions, 62 reserved sessions and five instruments numbered `j=1…5`, with no optional bundles. I set `open(t,j)=100+j*t`, volume to 100 and close to twice open on the prior dates and equal to open in the reservation. High and low are the larger and smaller of open and close. A fixed formula `dollar_volume / intraday_return`, oriented +1 at horizon 1, has zero lookback and passes the scale check. Its holdout denominator is exactly zero and the operator produces missing scores. The first 60 holdout dates each have five finite, distinct open-to-open returns. The last two sessions are right-censored because entry and exit need `t+1` and `t+2`. On the first holdout date those returns are about 0.885%, 1.587%, 2.158%, 2.632% and 3.030%. [Freeze][freeze] · [Lookback][lookback] · [Scale][scale] · [Panel and score][panel] · [Division][div] · [Market frame][bars] · [Labels][label]

| Synthetic check | Dates with five labels | Dates with five score–return pairs | Dates with a defined rank correlation |
|---|---:|---:|---:|
| 62-session holdout, division by zero | 60 | 0 | 0 |
| 61-session holdout, division by zero | 59 | 0 | 0 |
| 62-session holdout, constant score `close / open` | 60 | 60 | 0 |

The 59-date control stops before recording. The constant-score control passes the readiness check and still has undefined daily rank correlations because the scores have no cross-sectional variation. A check of pair counts alone would miss this case. In the 62-session pairless case `_require_labels` passes because it counts eligible labels and masks source cells only for `close_as_traded`. The actual rank correlation uses the evaluated and restricted score, intersects it with the labels, and drops undefined dates. [Label guard][guard] · [Actual test][test] · [Rank IC][ic]

For a fresh ledger with a reservation starting on the first holdout session and a writable output, the predicted result is exit zero, one experiment row with the fixed factor ID in `family`, and `confirmation_use=confirmatory`. The CSV has `n_dates=0`, `hac_lags=1`, `test_status=insufficient_data`, `status=test_outcome=inconclusive`, and `family_size=1`. Mean rank IC, test statistic and one-sided p-value are missing. `p_holm=1` is the multiple-testing fallback for an unusable test. [Fixed confirmation and persistence][confirm] · [Mean test][ic] · [Holm][holm] · [Outcome and freshness][outcome]

#### Part 2: What the recorded state permits

- **Ledger.** Any overlap with a used window removes the reservation from the unused list. The one-element family therefore counts the entire recorded confirmation span, including the two right-censored dates. Ledger checks or inspections can subsequently pass for these dates if there is no other unused reservation in the way. A new reservation overlapping that span is refused. Repeating the identity is classified exploratory, and a different identity that overlaps is also classified exploratory. `--require-confirmatory` refuses both. A permitted repeat retains the raw inconclusive outcome under an exploratory display status. [Reservation accounting][used] · [Repeat and overlap][reuse] · [Ledger CLI][ledgercli] · [Fixed output][confirm] · [Outcome and freshness][outcome]
- **Export.** A valid fixed artifact and matching optional inputs can carry this CSV outcome as evidence with `export --factor … --confirmation …`. The evidence binds factor ID and tested horizon, checks the CSV and config confirmation-use values, matches recorded optional-bundle hashes and validates the status/window/statistics shape. No passing outcome is required. Fixed-source evidence has no confirmation-start filter, so omitting `--start` on this synthetic fixture can export 60 valid scores from the 12 prior dates with the inconclusive evidence attached. The holdout itself produces zero scores. The export path does not compare the confirmation's market hash to the export's market hash. The documented `n_trials` metadata for the fixed artifact is 1. [Evidence reader][evidence] · [Fixed export path][export] · [Scores and metadata][signals] · [Evidence contract][schema] · [Signal date rule][window]
- **Evaluator and report.** With an otherwise valid backtest, evaluator reads the bundle and copies its factor evidence to `verdict.json` and the Factor confirmation section of `report.md`. The report shows **inconclusive** as both factor status and outcome, **confirmatory** as the use, `n_dates=0`, `p_holm=1`, and `n/a` for the null statistics. The low-level `insufficient_data` reason is only in the confirmation CSV, because evidence omits `test_status`. The Portfolio validation section uses the run's metrics and rules, independently of this factor result. [Evidence statistics][stats] · [Evaluator entry point][eval] · [Verdict calculation][verdict] · [Report format][report]

##### What else could be wrong

1. Confirm reads optional-bundle rows and reads their hashes separately. A path changing between those reads could mislabel the experiment's inputs. I traced the two reads. I did not verify bundle alias behavior. [Optional input reads][inputs] · [Confirm identity][confirm]
2. Ledger classification and append are separate, and result publication follows append. I did not check simultaneous processes or interruption between the two output writes. [Confirm ordering][confirm] · [Append][append]
3. I traced the evaluator/report contract. I did not validate the backtest configuration or execution constraints for an actual synthetic evaluation.

[inputs]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L71-L99
[guard]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L181-L200
[freeze]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L792-L817
[confirm]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L509-L616
[evidence]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L694-L789
[export]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L820-L885
[ledgercli]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/cli.py#L888-L912
[lookback]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/expressions.py#L321-L332
[scale]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/expressions.py#L373-L394
[panel]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/expressions.py#L707-L777
[div]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/expressions.py#L153-L164
[label]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/diagnostics.py#L38-L48
[ic]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/diagnostics.py#L51-L124
[holm]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/diagnostics.py#L351-L360
[test]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/search.py#L305-L363
[outcome]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/search.py#L349-L384
[append]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/ledger.py#L161-L191
[used]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/ledger.py#L194-L253
[reuse]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/ledger.py#L264-L327
[signals]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-mining-framework/src/invest_mining/inference.py#L16-L77
[schema]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-pipeline/data-preparation/src/invest_data/schemas.py#L310-L390
[window]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-pipeline/data-preparation/src/invest_data/schemas.py#L272-L286
[bars]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-pipeline/data-preparation/src/invest_data/schemas.py#L425-L451
[stats]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/data-pipeline/data-preparation/src/invest_data/schemas.py#L110-L129
[eval]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/strategy-evaluation/src/invest_evaluation/cli.py#L195-L305
[verdict]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/strategy-evaluation/src/invest_evaluation/validation.py#L205-L249
[report]: https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/strategy-evaluation/src/invest_evaluation/reporting.py#L200-L256
