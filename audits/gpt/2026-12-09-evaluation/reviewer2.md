#### Independent reviewer 2 · 9 December 2026

Reviewed `sasasqt/invest` `main` pinned to `c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6`. The [blind initial note](blind-initial.md) and [independent synthetic arithmetic](synthetic-control.py) preceded exchange of verdicts and inspection of peer material. The bound is one instrument on a session retained by another instrument, with equal unrelated eligibility inputs. The arithmetic used synthetic observations and Python's standard library.

**Disposition.** Agree on the mechanics behind RA-2026-11-29-4. Drop the impact behavior as a defect. Retain the existing optional clarification of how a priced zero-volume bar enters the trailing estimates. The pinned written model supports the behavior, and neither synthetic control establishes a universal degree or direction of impact mispricing. Keep RA-2026-11-15-1 as its separate fill-date issue. No new defect or recommendation.

##### Decision, fill, and the controlled contrasts

- A present priced zero-volume row contributes zero dollar volume. With a flat close it also contributes a zero close-to-close return. Changing only that row's volume leaves sample volatility unchanged. A higher ADV floor or an entire trailing window with no positive volume can exclude the name. A finite zero standard deviation passes the volatility gate and yields zero modeled impact. Eligibility also applies the score, close, membership, retirement, and configured price rules.
- An absent row removes its dollar observation and both adjacent returns. Full ADV and volatility are unavailable until their windows recover, so a new target for that instrument is unavailable. A held exit can use the surviving in-window bars and daily returns, or a complete estimate up to one session old for ADV and `vol_window + 1` sessions old for volatility. These fallbacks address undefined observations. A finite zero ADV still fails the fill check. A missing open on the execution date rejects independently.
- A resumption jump following the priced flat row appears in its close-to-close return at the resumption decision. When the preceding row was absent, the cross-gap price move affects marked holdings without supplying an adjacent daily return to the volatility estimator. A later fill's open uses its own price for shares and can move existing holdings' equity before sizing, but it does not refresh the earlier decision's ADV or volatility. At fixed share volume, a jump can also change the resumption session's dollar-volume observation.
- Write `A` for ADV, `s` for sample daily volatility, `p` for the participation cap, `k` for the impact coefficient, and `N` for absolute filled notional. Participation is `N/A` and dollar impact is `k s N sqrt(N/A)`. Lower `A` at the same `N` and `s` raises participation and impact. If both fills clip, `N=pA` and dollar impact is `k s A p^(3/2)`. Lower `A` at unchanged `s` reduces this total. A change to `s` can reverse either direction. A comparison in which just one fill clips uses `N=min(request,pA)` for each case.

Independent four-session windows, a 10% cap, impact coefficient 0.5, and ordinary observed dollar volume held at $100. Figures are evaluated at the resumption decision. Fixed-notional columns use $5. Clipped columns use a $20 request.

| Earlier bar | Resumption close | Eligible for target | ADV used | Sample volatility used | Fixed participation | Fixed impact | Clipped notional | Clipped impact |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Priced flat, normal volume | Flat | Yes | $100 | 5.0000% | 5.0000% | $0.027951 | $10.00 | $0.079057 |
| Priced flat, zero volume | Flat | Yes | $75 | 5.0000% | 6.6667% | $0.032275 | $7.50 | $0.059293 |
| Priced flat, zero volume | +20% | Yes | $75 | 12.5831% | 6.6667% | $0.081223 | $7.50 | $0.149217 |
| Absent | Flat or +20% | No, held exit only | $100 | 7.0711% | 5.0000% | $0.039528 | $10.00 | $0.111803 |

Every clipped fill in the table has modeled participation of 10%. The missing-row values are exit fallback estimates conditional on an existing holding, a scored decision, and a valid fill open. Normalizing the resumption observation to $100 independently of the jump isolates the return effect. The $20 request and $5 fixed notional are specified dollar amounts for the impact comparison.

##### Reconciliation

- The [main reviewer’s arithmetic](cost-oracle.json) independently obtains the same directions in its volume-only and capped contrasts. Its separate flat-price intervention reduces volatility, which can outweigh the effect of thinner ADV on fixed-notional impact. Its jump control independently reverses the clipped-dollar-impact direction in that example. The fixtures differ, so their dollar outputs are not expected to match.
- The 29 November peer report at `4f1a834c1ad92d9248b6fab13b3f7374189ee520` reports its runtime checks and no-jump variant. Agreement covers the mechanism and disposition. The peer's numerical ranges and market observation counts remain historical claims. I did not rerun or verify the source observations. [Peer report, lines 58–66, 133–136, 185–193 and 352–360](https://github.com/sasasqt/invest/blob/4f1a834c1ad92d9248b6fab13b3f7374189ee520/audits/claude/2026-11-29.md#L185-L193)
- The engine's pinned fill loop has an open/bar check and uses the decision-session ADV and volatility. The loop has no fill-session volume gate. The peer's zero/NaN-volume fill runtime, including its Python API and bundle distinction, is separate. PR [#64](https://github.com/sasasqt/invest/pull/64) remains the proposed REVIEW-27 adjustment for sizing when exits cannot trade in full. PR [#57](https://github.com/sasasqt/invest/pull/57) proposes the REVIEW-55 record. Neither supplies current-main behavior for this review.
- The blind note asked whether the unfilled quantity was required in reports. `METRICS.md` line 142 asks to report unfilled orders. The fill has a `participation_cap` reason and records executed quantity, impact and participation, while daily and summary code surface clip counts. The contract does not specify a remainder-quantity field. Drop this as a defect candidate.

##### Coverage and limits

| Source | Reviewed lines and scope |
|---|---|
| `strategy-evaluation/src/invest_evaluation/engine.py` | 82–117, 217–258, 284–316, 382–532, 586–646 and 700–739. Price rules, market panel, decision estimates, exit fallback, execution and accounting, then decision and trade schema. |
| `strategy-evaluation/src/invest_evaluation/config.py` | 28–66 and 93–118. Cost equation, windows, stress cost multiplier, decision/fill timing and eligibility. |
| `strategy-evaluation/README.md`, `strategy-evaluation/METRICS.md`, `docs/DATA_CONTRACT.md`, `docs/QUANTILE_ANALYSIS.md`, `TODO.md` | README lines 47–69, METRICS lines 140–146, data contract line 44, quantile specification lines 3 and 50, TODO lines 50, 53 and 57. |
| `strategy-evaluation/tests/test_engine.py` | 98–118, 334–349, 691–823 and 854–1077. Hand-calculated costs and cap, strict eligibility, gap exit participation and impact, restoration, post-halt cap, delayed execution, and fallback limits. No matched zero-volume/absent-bar/jump test was identified in the packet. |
| `strategy-evaluation/src/invest_evaluation/quantiles.py`, `cli.py`, `reporting.py` | Quantiles 230–343, CLI 217–289, reporting 28–62, 125–169 and 250–278. Shared engine, recorded eligibility, stress entry point, saved tables, cost plot and clip reporting. |

No product import, execution, test, remote run, or historical/reserved market-data inspection. Stress and metrics internals and market-bundle validators were outside the available packet. I checked the relevant call paths and output schema statically. Full reports and portfolio-level effects under the stress scenarios were not verified.

**Closing question.** Should the existing documentation clarification state explicitly that a priced zero-volume row adds zero dollar volume and its observed adjacent return to the trailing estimates? Whether a fill may execute on such a row belongs to the existing fill-date issue.
