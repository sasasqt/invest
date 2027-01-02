# Maintained findings

Scope: [90b5ca038155b97833b120baa57dfecd05d6f641](https://github.com/sasasqt/invest/commit/90b5ca038155b97833b120baa57dfecd05d6f641),31October2026. One verified **static contract/code contradiction**, one **plausible** benchmark concern; zero locally runtime-confirmed defects. Findings preserve these evidence scopes.

| ID | Consequence / priority | Status and evidence | Action |
|---|---|---|---|
| GA-2026-10-31-1 | Medium / P2 | New, corroborated static contradiction; runtime plausible | [Contract](https://github.com/sasasqt/invest/blob/90b5ca038155b97833b120baa57dfecd05d6f641/data-mining-framework/src/invest_mining/expressions.py#L290) compared with [unary mask](https://github.com/sasasqt/invest/blob/90b5ca038155b97833b120baa57dfecd05d6f641/data-mining-framework/src/invest_mining/expressions.py#L337); derive entrant13 vs missing; reproduce twice plus controls after isolation |
| GA-2026-10-31-2 | Medium / P2 | Known/open; confirmed static contract mismatch; local runtime pending | [Settlement application](https://github.com/sasasqt/invest/blob/9913f94b9b795bd9633a6a683e9f420301e400b3/strategy-evaluation/src/invest_evaluation/engine.py#L427) compared with [close-only universe benchmark](https://github.com/sasasqt/invest/blob/9913f94b9b795bd9633a6a683e9f420301e400b3/strategy-evaluation/src/invest_evaluation/engine.py#L568); settlement-inclusive -37.5% versus source 0% |

Known/open: [PR26](https://github.com/sasasqt/invest/pull/26), BH-2026-10-15-1/REVIEW-19 proposes the gross-cost correction; main still contains the old path. INV-COMMON-001/REVIEW-22 remains a known test lead from accessible PR discussions, not newly reproduced here. No main fix was performed or certified.

Full triggering inputs, controls, confidence, fingerprints, locations, acceptance checks, status history and estimates: [findings.json](findings.json). Blind independent review and proposed-drop reasoning: [Verifier A](2026-10-31-repro/verifier-a.md), [comparison](2026-10-31-repro/verifier-a-comparison.md). No substantive disagreement required Verifier B.

## 2026-11-02 continuation

No new runtime-verified product defect. New-to-GPT static confirmation retains the peer's discovery identity.

| ID | Scope and status | Evidence |
|---|---|---|
| GA-2026-11-02-1 / RA-2026-11-01-4 | Medium; confirmed static report/contract omission, runtime unexecuted | reporting.py173â179,248,300; METRICS109; independent verifier |
| GA-2026-11-02-2 / RA-2026-11-01-5 | Low optional summary consistency recommendation | METRICS166â173 versus picks239â276 |

GA-2026-10-31-1 remains open and now has independent static corroboration from RA-2026-11-01-2. GA-2026-10-31-2 is now confirmed at static contract/dataflow scope. A fresh independent reviewer agreed, and the current peer cross-check records a same-SHA runtime failure under alias BH-2026-10-21-2. Local untouched-runtime and verdict-flip acceptance remain pending. All previous entries and histories retained. See findings.json and dated report for current limits.

Delivery reconciliation: existing **INV-PR32-001 P1/high** remains unresolved at runner a73149d3. Safe host-output collection must be verified before new execution. The CSVGZ correction review closure does not certify whole-runner isolation. [Primary maintained review](https://github.com/sasasqt/invest/pull/32#issuecomment-6548582767). No new GA ID/yield for this known root.



## 2026-11-02 Monday data slice

GA-2026-11-02-3: **known K14 / REVIEW-16**, fundamentals reader required-key validation omission independently corroborated on `9913f94b9b795bd9633a6a683e9f420301e400b3`. Static omission confirmed; actual product read/control and financial impact unverified. No newly discovered defect or product execution. [Evidence](2026-11-02-data-rotation/reviewer2/independent-verdict.json).


## 2026-11-03 Tuesday mining slice

GA-2026-10-31-1 / RA-2026-11-01-2 remains **known/open, medium/P2**, independently revalidated on `9913f94b9b795bd9633a6a683e9f420301e400b3`: all four pointwise unary operators lose pre-membership history before a surrounding time-series operation. Search/confirmation/export inherit the evaluator; final eligibility masking is separately correct. Entry/re-entry contract arithmetic gives13/61; premature-mask trace model gives missing. These are not product runtime reproductions.

No new root cause, new optional recommendation or locally runtime-confirmed product defect. Additional future-membership/purge concern dropped at traced scope; runtime fixtures remain queued. [Independent record](2026-11-03-mining/reviewer2/independent-verdict.json). Earlier findings above remain historical at their stated SHAs; today's visit does not revalidate unrelated fields.

## 2026-11-04 evaluation visit

No new defect, runtime-confirmed defect or optional recommendation. GA-2026-11-02-1 / RA-2026-11-01-4 remains a known medium static report omission at `9913f94b9b795bd9633a6a683e9f420301e400b3`. Its censor flag can legitimately describe uncertainty in the eventual maximum even when the earlier longest observed episode recovered. Do not label that recovered episode open. GA-2026-11-02-2 remains optional. [Independent record](2026-11-04-evaluation/reviewer2/independent-verdict.json).


## 5 November 2026 integration visit

No newly discovered verified defect or optional recommendation. Known REVIEW-17/K3 is independently corroborated at static scope: tracked inspection-ledger mutation makes evaluator provenance dirty and recorder refuses. Runtime repetition/control remain pending. [Verification](2026-11-05-integration/reviewer2/independent-verdict.json). C1 ordinary cleanup concern dropped; C2 material recovery concern dropped under the documented gzip recovery contract.


## Engineering update â 6 November 2026

**OPEN-RUNNER-GRAPH-FAILSTOP-001** (alias **INV-PR36-001**) is independently confirmed as a **high / P1 audit-execution blocker** on runner base `cd4d43b48a8c86fc58299aa50cac88b28c508b5e` and PR #36 head `e0181fcbfda9814c53bccec4d0f1d5294487ec2d`. Workspace wheels are built and installed before `installed-graph`; a nonzero graph result is retained but does not stop later format/lint/type/test/CLI/independent-install/synthetic-workflow commands. Two static methods and guarded/vulnerable controls agree; exact-head CI covers only the matching-graph success path. No runtime mismatch or credential exposure is claimed. This is a carried root, so no new GA ID or discovery yield is allocated. [Evidence](2026-11-06-engineering/oracle-results.json) Â· [Independent review](2026-11-06-engineering/reviewer2/independent-verdict.json).

The earlier host-output traversal **INV-PR32-001** remains resolved at reviewed `cd4d43b48a8c86fc58299aa50cac88b28c508b5e`/`e0181fcbfda9814c53bccec4d0f1d5294487ec2d` collection bytes; historical runner `a73149d3` remains blocked. The separate graph fail-stop defect prevents adopting either current runner revision for new product execution.

## 10 November 2026 mining visit

**GA-2026-11-10-1 â medium / P2 â Search and confirm can record hashes from inputs they did not score.** Status: new, independently verified source-level defect at `9913f94b9b795bd9633a6a683e9f420301e400b3`; untouched product runtime unavailable. `_optional_inputs` supplies the universe/fundamentals rows used to build the panel, while `_input_hashes` reopens those paths later for the experiment identity. An AâB alias transition can therefore score A and record B. This can misstate experiment identity, confirmation-use history and downstream evidence binding. A trusted synthetic two-read oracle reproduced the mechanism twice and a stable-A control passed. Fresh Reviewer 2 agreed on the root, medium consequence and correction boundary. Aliases: **BF-2026-11-09-1 / REVIEW-45**; open PR #41 records but does not fix this recording-side root, and PR #38 overlaps the natural fix area.

Required correction: read each optional bundle once and retain manifest/hash with rows for both `search` and fixed-formula `confirm`. Acceptance requires untouched AâB controls twice for universe and fundamentals on both routes, stable A/B controls, and downstream export binding, after runner qualification. [Evidence](2026-11-10-mining/reviewer-comparison.json) Â· [Independent review](2026-11-10-mining/reviewer2/independent-verdict.json).



## 2026-11-11 evaluation update

GA-2026-10-31-2 remains the same root-cause ID and is now **known/open, medium/P2, confirmed static contract mismatch** at 9913f94b9b795bd9633a6a683e9f420301e400b3. Supplied settlements change portfolio holdings, cash and P&L, but the universe equal-weight benchmark ignores them and can feed an optional information-ratio verdict gate. The trusted arithmetic case repeated twice gives settlement-inclusive -37.5% versus current close-only 0%, with no-event/equal-close control 0%. Fresh Reviewer 2 agreed. Same-SHA peer runtime evidence corroborates the wrong event-day benchmark. This run did not execute product code. Acceptance and remaining edge cases are in findings.json and the dated report.

## 2026-11-12 integration

K3 / REVIEW-17 remains open on main `9e7dd61a679cc567d059ce3ded626f9dec10f3e8`. INV-PR40-001 source-verified in unmerged #40 at `e131918c35f6f3fca58dc7800b28c4f088a80efb`. BH-2026-10-12-3 independently corroborated at static scope, exact duplicate. No new ID. [Evidence](2026-11-12-integration/evidence.json).

## 14 November performance update

**GA-2026-11-14-1 · Low · Open.** A zero-byte .csv.gz passes the invalid-compressed-output check. Verified in source and independent standard-library controls. Untouched runner execution pending. [Finding](2026-11-14.md#finding) · [Evidence](2026-11-14-performance/evidence.json)

GA-2026-11-02-3 / K14, 2026-11-16: **resolved for typed bundle ingress on current main** at `2edd7ae1168eda1192ff73698ba5d42a7c034a41`. Independent static review confirmed the reader guard. Exact-source standard CI passed for the committed CSV regression scope. Extended malformed SQLite/Parquet controls remain queued. [Verification](2026-11-16-data/evidence.json)

GA-2026-11-10-1 / REVIEW-45, 2026-11-17: **known/open on current main; independently corroborated source trace** at `2edd7ae1168eda1192ff73698ba5d42a7c034a41`. The still-open #51 retains the split read. Merged #41 protects only export-side pairing. [Verification and next checks](2026-11-17-mining/evidence.json)

### 2026-11-18 evaluation

GA-2026-10-31-2 remains open on main at `2edd7ae1168eda1192ff73698ba5d42a7c034a41`. PR #58 proposes the correction and its exact merge preview passed the new benchmark tests. Two reviewers agreed on the static scope and retained the pre-window reference choice as a documented policy sensitivity. No new root was confirmed. [Evidence](2026-11-18-evaluation/evidence.json)

### 2026-11-19 integration

GA-2026-11-19-1 (low) is a new independently verified textual mismatch: README180 calls REVIEW-17 open while README115 and TODO47 describe the merged fix. BH-2026-10-12-3 remains a known current recorder provenance defect at static scope. REVIEW-17/K3 and INV-PR40-001 are corrected in merged source and covered by narrower normal CI assertions; genuine tracked-ledger acceptance remains pending. BF-2026-11-14-5 has bounded three-flag malformed UTF-8 acceptance on current main normal CI. [Evidence](2026-11-19-integration/evidence.json)

### 2026-11-21 performance

No new defect confirmed in the bounded static acceptance review at `eb64ad8f317fdb81d652a0c2ac1bbcbedd4b63f2`. GA-2026-11-14-1 remains low/P3 and open: current source still trusts decoded gzip bytes without a member-presence check. Historical standalone controls remain historical; no untouched runner execution today. Two reviewers agree. OPEN-EXPECTED-ARTIFACT-GATE-001 remains a validation prerequisite, while a new W5/schema-correctness defect interpretation was dropped against the explicit repeatability contract. [Evidence](2026-11-21-performance/evidence.json) · [Control specification](2026-11-21-performance/expected-artifacts.json).

## 25 November 2026 · Evaluation status

- **GA-2026-10-31-2 / BH-2026-10-21-2 / REVIEW-24.** Merged #58 verified on current main for direct settlement benchmark fixtures. Coupled qualified CLI acceptance through information ratio, the optional verdict check and saved report remains pending. [Evidence](2026-11-25-evaluation/evidence.json)
- **INV-PR58-O1.** Previously acknowledged low README settlement exception remains omitted after both prerequisites merged. The detailed metrics contract is current. [Evidence](2026-11-25-evaluation/reviewer2.md)

## 2026-11-28 performance

**GA-2026-11-28-1 · Low/P3 · Open.** Matching nonstandard nonfinite JSON/JSONL can pass benchmark equality, confirmed by code and independent standard-library controls. No product workload or existing artifact was shown affected. [Evidence](2026-11-28-performance/evidence.json) · [Report](2026-11-28.md).

## 2026-12-01 mining

**GA-2026-12-01-1 · Low/P3 · Open.** A rounded normal CDF subtracted from one collapses representable small HAC p-values to zero. Verified at source and standalone arithmetic scope; ordinary 0.05 CLI disposition was unaffected in the control. **GA-2026-11-24-1** retains its ID and gains an independent same-values, different-spacing threshold contrast. **OPEN-MINING-HAC-CONSTANT-001** remains plausible. [Evidence](2026-12-01-mining/evidence.json) · [Independent review](2026-12-01-mining/reviewer2.md)

## 2026-12-02 evaluation

**GA-2026-12-02-1 · Medium/P2 · Open.** The delisting-event contract and provenance do not identify the nonzero settlement's price basis. Both adjusted-unit strategy cash accounting and the benchmark consume the same number unchanged. Independent source and arithmetic controls confirmed conditional sign reversals. Route to the existing evaluation/bug-fix queue. Preserve the directly fixed scope of REVIEW-24. [Evidence](2026-12-02-evaluation/evidence.json) · [Independent check](2026-12-02-evaluation/reviewer2.md).

## 2026-12-03 integration

**GA-2026-12-03-1 · Medium/P2 · Open.** A historical run record can preserve a copied factor or diagnostics inconsistent with its signal provenance. Equal factor ID does not imply equal horizon. Independent static review confirmed the archive gate; untouched runtime is pending. [Evidence](2026-12-03-integration/evidence.json).

## 2026-12-04 engineering

**GA-2026-12-04-1 · Medium/P2 · Open.** The three fresh Python 3.11 component-test environments lack their own installed-lock gate. The primary fail-stop ordering is corrected in source. No actual package drift observed. [Evidence](2026-12-04-engineering/evidence.json).

## 2026-12-05 performance

**GA-2026-12-05-1 · Low/P3 · Open.** Output-root replacement can erase or invent a report difference. Paired standalone controls and two static traces corroborate the comparator mechanism. Default workload occurrence and affected timings remain unverified. [Evidence](2026-12-05-performance/evidence.json).

- **GA-2026-12-05-2.** README says every invocation saves a manifest. Nonzero process exit and errors before the manifest write record an unsuccessful raw row without a manifest. A valid digest mismatch is still written.
- **PR #36.** Known JSONL comparison label omits applied output-root normalization. Changing the label alters the manifest hash.

## 7 December 2026 · GA-2026-12-07-1 — Reject null-valued fundamental revisions at typed ingress

**Medium / P2, new and open.** Independently verified source contract mismatch at `c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6`. A producer can supply a correctly keyed external revision with a null payload by declaring `value` nullable. The generic bundle honors that declaration and the typed reader omits a corresponding check. The PIT consumer treats the malformed newer revision as known and its missing value replaces the usable earlier feature. Scope is the feature input. Actual metric or saved-run changes remain unverified. [Typed reader](https://github.com/sasasqt/invest/blob/c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6/data-pipeline/data-preparation/src/invest_data/schemas.py#L524-L562) · [PIT selection](https://github.com/sasasqt/invest/blob/c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6/data-pipeline/data-preparation/src/invest_data/pit.py#L53-L72) · [Acceptance packet](2026-12-07-data/acceptance.json).

REVIEW-26 / BH-2026-10-23-1 retains its ID. Universal newline translation can also change the instrument key in a hashless fundamentals CSV. REVIEW-59 and the extended K14 matrix remain open within their established scopes. [Independent evidence](2026-12-07-data/reviewer2.md).

## 8 December 2026 · Mining

- **GA-2026-12-08-1 · Low/P3.** A fixed Pearson denominator floor drops a date under exact positive score scaling, so `pearson_mean_ic` can be missing or calculated over a different cohort. The paired Spearman control is unchanged. [Source and arithmetic](2026-12-08-mining/oracle.json).
- **GA-2026-12-08-2 · Medium/P2, conditional on overflow.** A bare derived score can retain infinity from finite bars and be ranked as a valid pair, changing the same statistic used in confirmation. No frequency or verdict-level effect was measured. [Rank arithmetic](2026-12-08-mining/finite-pairs.json).

Both independently corroborated in source at `c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6`. Targeted execution remains blocked. [Independent evidence](2026-12-08-mining/reviewer2.md) · [Acceptance packet](2026-12-08-mining/acceptance.json). REVIEW-73 / BF-2026-11-21-1 remains the known no-bar-member policy edge, separate from the endpoint-membership control.

## 9 December 2026 · Evaluation

No new confirmed defect. RA-2026-11-29-4 remains an optional model-convention clarification. GA-2026-12-02-1 remains open with targeted acceptance pending. See [evidence](2026-12-09-evaluation/evidence.json).

## 10 December 2026 · Integration

**GA-2026-12-10-1 · Medium · Open.** Independently confirmed at static contract scope, conditional runtime incidence unverified. The RECORD handoff can qualify or summarize a different generation than the bytes it publishes. Independently traced; untouched CLI acceptance pending. [Evidence](2026-12-10-integration/evidence.json).

## 11 December 2026 · Engineering

No new verified defect. GA-2026-12-04-1 remains open after independent recheck. The reviewed launcher chains select the intended Linux interpreters in source; direct positive origin measurements and native Windows byte assertions remain outstanding. [Evidence](2026-12-11-engineering/evidence.json).

## 12 December 2026 · Performance

No new verified defect and no measured slowdown. **OPEN-PERF-NET-SIZING-SCALE-001** (P3) tracks the REVIEW-27 loop's independently corroborated repeated full scans and analytical quadratic upper bound. **OPEN-PERF-DISCARDED-TAIL-SORT-001** (P3) tracks the discarded gross-return tail computation. Both are performance leads, with runtime impact unmeasured. Existing comparator findings retain their original IDs and qualified acceptance prerequisites. [Evidence](2026-12-12-performance/evidence.json).

## 14 December 2026

**GA-2026-12-14-1 · Low/P2 · New, confirmed static storage-class contract mismatch.** [Source](https://github.com/sasasqt/invest/blob/0753558f9d44fe24db73518d8e2138267da9ebce/data-pipeline/data-preparation/src/invest_data/bundle.py#L388-L429) and [SQLite ingress](https://github.com/sasasqt/invest/blob/0753558f9d44fe24db73518d8e2138267da9ebce/data-pipeline/data-preparation/src/invest_data/bundle.py#L864-L882) admit numeric BLOB bytes such as b"1" / b"2.5" as finite logical numbers before canonical validation. Independent actual stdlib SQLite probes repeated the class/conversion contrast; logical row hashes can match native numeric values. Not a cryptographic collision or evidence of changed valid numeric result. Native product acceptance pending. Fix storage-specific validation; preserve native and CSV/Parquet controls, distinguish boolean TEXT compatibility. [Acceptance](2026-12-14-data/acceptance.json) · [Verification](2026-12-14-data/verification.json).

**GA-2026-12-07-1 · Medium/P2 · Known/open, current scope extended.** Current signal and fundamental typed readers share the non-null payload enforcement omission. Admitted explicit null scores are mapped to sparse/partial cross-section semantics, which can distinguish hold versus switch or liquidation. Preserve legitimate absent rows; refuse actual malformed typed rows before product consumers. The synthetic model does not establish actual product results. [Scope and controls](2026-12-14-data/verification.json). Original root ID, evidence, and history retained. No second root counted.

## 15 December 2026 · Factor mining

No new distinct defect or recommendation. **REVIEW-67 / BH-2026-11-11-4**: merged #62, exact-tie ordering and versioned identity confirmed in current source with exact aggregate CI. Known **BH-2026-10-14-2**, **BH-2026-10-20-4**, **GA-2026-11-10-1/REVIEW-45**, **REVIEW-35/36** remain in respective queues: references and independent synthetic controls in [2026-12-15-mining/verification.json](2026-12-15-mining/verification.json). No fresh actual product runs. GA-2026-10-31-1 remains on main; #73 proposed only. GA-2026-11-24-1, GA-2026-12-01-1 and GA-2026-12-08-1/2 remain open and runtime/calibration pending.

## 16 December 2026 · Strategy evaluation

No new distinct root. **BF-2026-10-26-1 / REVIEW-27** merged in #64 and supported at current static and aggregate CI scope. The dated mirrors preserve earlier dispositions. **RA-2026-11-15-1 / REVIEW-55** remains open in the current planner's priced zero-volume case. **GA-2026-10-31-2** retains its verified direct settlement benchmark fix and pending coupled CLI verdict acceptance. **GA-2026-12-02-1** remains open on settlement price basis. [Verification](2026-12-16-evaluation/verification.json)

## 17 December 2026 · Integration

**GA-2026-12-17-1 · Low/P3 · Open.** A compressed report is reachable as `report.md.gz`, while the generated README only links to `report.md`. This is a new static archive-link defect with independent corroboration and repeated synthetic checks. Untouched product execution and default incidence remain unverified. #40 and tracked-ledger retry evidence advanced at static/Git-reference scope. [Verification](2026-12-17-integration/verification.json)

#### 2026-12-18 engineering

- **GA-2026-12-18-1 · Low · Open.** Both consumer packages use `invest_data.pit` at runtime. The Python guidelines and README omit it from the documented public module list, and both consumer manifests describe the dependency as bundle-only. Both reviewers confirmed the contradiction. Document the actual APIs and PIT compatibility guarantees. [Audit](2026-12-18.md) · [Verification](2026-12-18-engineering/verification.json)
- **INV-PR81-DOC-01 · Known.** The current CI job table omits the source archive build and license check. Open draft [#82](https://github.com/sasasqt/invest/pull/82/files) proposes the correction. Current main still has the omission.

#### 2026-12-19 performance

No new confirmed defect. **OPEN-EXPECTED-ARTIFACT-GATE-001** gained a producer-anchored list of 33 fixed default artifacts plus declared factors, a five-location 27-proposal contract and a repeatable synthetic admission control. W5 continues to establish relative repeatability. Untouched runtime remains pending. Earlier gzip, JSON, output-root and manifest-label findings retain their scopes. [Report](2026-12-19.md) · [Verification](2026-12-19-performance/verification.json)

#### 21 December 2026 · Current-source follow-up

**REVIEW-43 / BF-2026-11-08-2 · Low/P2 · Existing, open.** Fresh independent static trace and standalone controls distinguish true omission from a supplied legacy input that has no digest. Both producer commands record the same null and both evidence export routes accept null when their option is omitted. A supplied hashless export is refused separately. Universe output membership can differ. The fundamentals provenance problem shares the root, with publication conditional on whether scoring needs the missing field. Counts and ledger-use claims retain their original scope. Product acceptance remains pending under mining. [Evidence](2026-12-21-data/verification.json)

#### 22 December 2026 · Mining evidence follow-up

**REVIEW-43 / BF-2026-11-08-2 · Low/P2 · Known, open.** Both confirmation producers record the same null for true omission and supplied hashless inputs; both evidence-export routes accept an omitted flag against that null. Same-window ledger classification stays exploratory once tested. A typed signal's valid evidence shape cannot resolve missing input provenance. Preserve valid omission and matching digest controls, ambiguous legacy history, and evidence-free export. Product acceptance is queued. [Verification](2026-12-22-mining/verification.json)

#### 23 December 2026 · Benchmark gate and settlement price basis

**GA-2026-10-31-2 / REVIEW-24** remains verified fixed in #58's direct scope. The paired CLI benchmark information-ratio and report gate acceptance is queued. **GA-2026-12-02-1** stays open: the settlement's unit is not declared or checked, and a 252-session synthetic reference with unchanged portfolio returns isolates a pass/fail change in the optional universe benchmark check. This is a new bounded consequence of the known issue, not a product test or overall verdict. **INV-PR58-O1** remains an existing low documentation clarification. [Verification](2026-12-23-evaluation/verification.json)

#### 24 December 2026 · GA-2026-12-24-1 · Low · Open

On POSIX the saver makes an empty final directory visible before moving in a complete staged record. A process stop in that interval can leave a destination that neither the wrapper nor direct recorder will reuse. Both reviews and Verifier B agreed on the narrow recovery effect. Existing outputs allow direct saving to a fresh destination. Evidence is an independently corroborated source trace and repeated standalone Linux controls. Untouched product runtime remains pending. [Pinned code](https://github.com/sasasqt/invest/blob/1d06cd49704ccb706a9994dae0589154694de1bc/scripts/save_run.py#L251-L265) · [Verification](2026-12-24-integration/verification.json)

#### 25 December 2026 · Engineering delivery and RECORD evidence

**GA-2026-12-25-1 · Low · Open.** A historical RECORD integration fixture checks the missing/dirty provenance refusal only after a nonzero exit, permitting a hypothetical success with a record. The separate direct saver guard and negative tests remain in place. Both reviewers found the narrow assertion gap. No product acceptance defect was observed. [Test branch](https://github.com/sasasqt/invest/blob/1d06cd49704ccb706a9994dae0589154694de1bc/tests/test_pipeline.py#L453-L465) · [Verification](2026-12-25-engineering/verification.json)

**REVIEW-65** remains a known standard-CI lock gap proposed in open #61. Exact-source Windows/Linux scope is kept separate. The four Linux packaging jobs resolved pandas 3.1.2, PyArrow 26.0.1, packaging 26.4 and pytest 9.2.0, versus the 3.0.6, 25.0.1, 26.3 and 9.1.1 in the pinned lock and frozen lanes. **GA-2026-12-18-1** remains open, now with the independent-install policy claim checked directly. The whole data package is installed, and the explicit guard only verifies evaluation cannot discover mining. [Existing queue](https://github.com/sasasqt/invest/blob/a547a793ec90aea87692d549671909d627ea8fbf/TODO.md#L94) · [Scope evidence](2026-12-25-engineering/evidence.json)

#### 26 December 2026 · Comparator and factor lineage

**OPEN-EXPECTED-ARTIFACT-GATE-001 remains open.** Both reviewers traced ordered factor selection and the 27-proposal count through signal export and evaluation. Seven equal-but-inconsistent projections passed warm-up equality and failed the lineage checks. A coherent wrong rank still passed both projections. Genuine outputs and an independent exact-fixture reference remain pending. The existing gzip, JSON and output-root findings retain their scopes. [Verification](2026-12-26-performance/verification.json) · [W5 contract](https://github.com/sasasqt/invest/blob/9857a9fb7d7b2c2172e67af9125c373f62426757/audits/gpt/runner/CONTRACT.md#L139-L152)

#### 28 December 2026 · Typed signal null scope

**OPEN-DATA-NULL-SIGNAL-SCORE-001**, sibling of **GA-2026-12-07-1**. The mismatch between the typed writer and reader is confirmed from source. On valid admitted keys, null and omitted rows agree after alignment. Earlier market-key and search-date checks can distinguish a present null, and input digest provenance differs. Finite zero is a distinct scored control. No new root or verified portfolio regression. [Verification](2026-12-28-data/verification.json) · [Untouched-product acceptance](2026-12-28-data/acceptance.json).

#### 29 December 2026 · Pairless fixed confirmation

**REVIEW-36 / BF-2026-11-03-2 · Low · Open.** A fixed formula with 65 sufficiently labelled dates and no usable pairs can pass the label preflight. The source appends a one-factor attempt with a statically traced inconclusive outcome. The ledger counts the holdout as used. Export and evaluator reporting preserve the warning signs of the inconclusive outcome. Current evidence extends the existing root and does not establish a new defect or a runtime reproduction. [Pinned policy](https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/docs/audits/bug-fix-decisions.md#L26-L36) · [Verification](2026-12-29-mining/verification.json) · [Queued matrix](2026-12-29-mining/acceptance.json)

#### 30 December 2026 · Raw-return HAC export

**GA-2026-12-01-1 · Low/P3 · Open.** The evaluation sibling projects `p_two_sided: 0.0` to `statistics.json` at ±9 where independent reference arithmetic gives 2.257e−19. This extends the existing root to evaluation artifacts. The checked portfolio and factor verdicts do not depend on this field. The pinned product has not been executed for this case. [Verification](2026-12-30-evaluation/verification.json)

#### 31 December 2026 · Archive replay

**BH-2026-11-03-3 · Low/P3 · Open.** The original date and benchmark omission remains. The generated recipe also omits the effective evaluation configuration and a disposable ledger override, and a direct save without a snapshot still promises a missing manifest. This is a static contract finding. A change to published historical results remains unverified. [Original finding](https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/docs/audits/open-bugs.md#L72) · [Verification](2026-12-31-integration/verification.json)

#### 1 January 2027 · Ledger line endings

**BF-2026-11-07-2 / REVIEW-40 · Low/P3 · Open.** The writer shared by the five append call sites uses the platform newline. Successful creation and replay compare decoded content. Negative cases compare the previously saved bytes and check immutability only. The standalone control shows why these oracles can all pass with a CRLF append. Keep native product acceptance pending and preserve REVIEW-41 as a separate captured-date control. [Original finding](https://github.com/sasasqt/invest/blob/649f1820fbf97cdfc98632ea06022b988300f5df/docs/audits/open-bugs.md#L82) · [Verification](2027-01-01-engineering/verification.json)

#### 2 January 2027 · Semantic benchmark comparator

**GA-2027-01-02-1 · Low/P3 · Open.** Duplicate decoded member names in JSON or JSONL can erase an earlier substantive trial-count value before W5 compares the sample with its warm-up. Independently corroborated static and standalone-parser scope. Maintained producer APIs emit structured mappings. No affected runtime sample was observed. [Verification](2027-01-02-performance/verification.json) · [Acceptance](2027-01-02-performance/acceptance.json)
