# Research ideas and preserved history

| ID | Discovery bucket | Status / tier | Next falsifying check |
|---|---|---|---|
| GA-2026-10-31-3 | exploitation | specified; literature-only; execution blocked | Six explicit public weight-interface cases compared with independent Decimal ledger, actual event counts and fee-base negative control |
| GA-2026-10-31-4 | exploration | specified_with_gaps / blocked; literature-only | Resolve exact calendar-month scheduling, tie/comparator specification and>=17years of licensed already-inspected pre2025 data; then causal synthetic checks before exploratory folds |

No prototype, historical backtest or validated investment edge. Novelty means new explicit specifications in this audit's published queue; main recommends generic momentum/reversal/independent tests already, and other audit ledgers are unavailable. Detailed signals, timing, costs, controls, acceptance criteria, failure conditions, effort and touchpoints are in candidate-specifications.json. Version1 had fixed-share/warmup/API gaps in method and unsupported monthly scheduling in strategy; independent review retained these shortcomings. Version2 fixes method fixture definition and keeps monthly strategy blocked. No production implementation authorized.

Prior unpublished28October scratch ideas are preserved as leads, not fabricated published history: immutable proposal cohorts, lineage-balanced alpha search, VIX-gated reversal. No stable GA ID had been published. Do not rediscover these unchanged as new on resume; retrieve their primary sources before qualification. CSCV-as-chronological-holdout replacement is dropped: PBO cannot replace temporal independence. Direct AlphaPilot implementation remains deferred (abstract-only source, compute/provenance unverified). MinervaScore adoption deferred pending method and calibration review. These are not failed experiments.

## 2026-11-02: screened cost-mitigation lead, not a qualified candidate

P7 supports examining separate entry and hold thresholds; P8 supplies contrary out-of-sample/post-publication cost evidence. P6 cautions that costs depend on trade and stock context. No exact rule, replicated benefit or new GA strategy ID promoted. Current Strategy.target_weights sees eligible scores, not realized holdings/fills; a stateful buy/hold rule must distinguish desired from actual holdings after caps/rejections. Missing full P7 method/newer revision and executed-holdings protocol are concrete qualification gaps. Cheapest alternative: retain current strategy and cost/delay stress scenarios.

Zero experiments declared or attempted today; no real data accessed. Existing GA3 oracle and GA4 monthly-overlay tiers unchanged.

## 15 November 2026

- **GA-2026-11-15-1** · Fingerprint `research:strategy:executed-holdings-entry-retention-buffer` · Exploitation · Literature-only, specified with execution gap. The 10/20 synthetic rule distinguishes a rejected order from a partial fill under the same next ranks. [Specification](scouting-2026-11-15.md)
- Fixed-b rank-IC calibration remains attached to **IS-2026-10-24-1**. Standalone ID dropped as overlapping scope. Keep the method lead with matching kernel and critical values, and the size/power and missing-session checks. [Source trace](scouting-2026-11-15.md#deterministic-exploration-draw)

## 2026-11-22

- **GA-2026-11-22-1** · Fingerprint `research:commodity-carry:point-in-time-curve-and-contract-return-accounting` · Exploration · Literature-only, specified with gaps. Same-front counterexamples and separate roll/collateral controls define a feasible synthetic acceptance packet. [Specification](scouting-2026-11-22.md)
- Dropped front-bar and adjusted-bar dividend substitutions as faithful carry inputs. Retain the external score path with a separately validated PIT producer and return series. [Decisions](../2026-11-22-research/verification-comparison.json)

## 2026-11-29

- **GA-2026-11-29-1**, fingerprint `research:equities:vix-conditional-reversal-explicit-zero-target`, exploration. First explicit specification of the unnumbered October 28 lead. Literature-only. P15/P16, signed position/cost controls declared. Omitted scores as cash switch and direct return transfer dropped. [Specification](scouting-2026-11-29.md).
- **GA-2026-11-15-1** retained with a fully enumerated warmup and share/cash control. Status unchanged. [Refinement](scouting-2026-11-29.md#exploitation--ga-2026-11-15-1--warmed-1020-buffer).

## 6 December 2026

- **GA-2026-11-15-1** retains its original discovery and ID. Revision 2 adds a matched per-session net-Sharpe contrast, explicit exposure checks and joint uncertainty controls. Literature and hand calculation only. [Specification](../2026-12-06-research/paired-specification.json)
- Dropped overlap of marginal intervals or PSR/DSR as evidence of superiority between arms. Keep movement in net equity, fill state and calendar pairing in the test contract. See the [independent review](../2026-12-06-research/reviewer2.md).

## 13 December 2026

- **GA-2026-10-31-3**, revision 3: six-case oracle retained. The old partial-fill case clips both sides on switching dates and cannot discriminate the new residual-equity sizing rule. Add a fee-bearing asymmetric-cap control rather than duplicating the zero-cost REVIEW-27 tests. Formula and counts only; execution still blocked. [Spec](../2026-12-13-research/specification.json) · [Arithmetic](../2026-12-13-research/arithmetic.json).
- **GA-2026-12-13-1**, fingerprint `research:allocation:bounded-minimum-variance-target-vs-realized-risk`, exploration, new explicit method specification, literature and independent synthetic arithmetic only. Cap-constrained minimum variance is a target optimizer, not an actual-fill concentration guarantee. Simple 1/N comparator and distribution-shift counterexample required. No claim of market benefit or implemented capability. [Specification](../2026-12-13-research/specification.json) · [Refinement](../2026-12-13-research/refinement.json).
- Dropped as sufficient discriminators: symmetric clipping-only acceptance of reserve sizing; clip-then-renormalize as a constrained optimum; universal out-of-sample risk benefit. Retained their counterfactuals and reasons. Neural covariance learner (P22) deferred: establish simple comparator and point-in-time allocation transport first; no code/lock/license reviewed. [Verification](../2026-12-13-research/verification.json).

#### 20 December 2026

**GA-2026-11-15-1 revision 3** adds a same-marginal joint-order drawdown stress and descriptive paired loss contrast. The policy and its earlier guardrails remain the baseline. P23/P24 inform design only. No prototype or historical data check ran. [Scouting](scouting-2026-12-20.md) · [Definition](../2026-12-20-research/paired-drawdown-specification.json)

#### 27 December 2026

**GA-2026-12-27-1** · Signed fixed-intent implementation shortfall under capped or rejected orders. **Specified, unexecuted.** P25 isolates the signed opportunity term. P26 excludes it from its empirical executed-only estimator. Two equally clipped fills can produce different shortfalls with the same fill record and booked charges. No published or repository trading effect inferred. [Scouting](scouting-2026-12-27.md) · [Definition](../2026-12-27-research/shortfall-specification.json)
