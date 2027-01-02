# GPT / OpenAI routines

This guide records the GPT/OpenAI automation inventory verified on **11 November 2026**. It covers nine ChatGPT tasks across repository work, job search, equity research, and market monitoring. Two tasks are enabled and seven are paused. The schedule column gives the configured cadence for each task.

| ChatGPT task | Status | Schedule | Result |
| --- | --- | --- | --- |
| Audit invest repository | Enabled | Daily, **03:00 Europe/Berlin** | Dated report, evidence, and cumulative state on [`gpt/repo-audits`](https://github.com/sasasqt/invest/tree/gpt/repo-audits/audits/gpt), plus a chat result |
| Review open invest PRs | Enabled | Daily, **21:00 Europe/Berlin** | PR Conversation comments and a daily chat summary |
| Daily Technical Job Alert | Paused | Weekdays | Recent graduate or entry-level technical engineering vacancies |
| Daily Software Job Alert | Paused | Weekdays | Recent graduate or entry-level software and infrastructure vacancies |
| Software Job Alert | Paused | Weekdays, flexible | General software job opportunities |
| S&P 500 Mispricing Research (Sunday) | Paused | Weekly, Sunday 05:00 Europe/Berlin | Full-universe screen and up to six company deep dives |
| S&P 500 Mispricing Research (Monday) | Paused | Weekly, Monday, flexible | Company-level research across the requested universe, with coverage gaps recorded |
| BTC Pionex Action Plan | Paused | Daily, 20:15 Europe/Berlin | Timestamped market analysis and a written action plan |
| ZEC Short Setup | Paused | Hourly condition check | Alert when the configured setup is met |

## Invest repository routines

### 03:00 · Rotating repository audit

| Berlin day | Primary field |
| --- | --- |
| Monday | Data integrity and point-in-time correctness |
| Tuesday | Factor mining and statistical validity |
| Wednesday | Strategy evaluation and financial accounting |
| Thursday | Integration, artifacts, reporting, and recovery |
| Friday | Engineering, interfaces, and delivery |
| Saturday | Software performance, scaling, and comparator integrity |
| Sunday | Primary research scouting and falsifiable hypotheses |

```mermaid
flowchart TD
    A["Resolve scheduled date and field"] --> B["Pin main, protocol, and runner if selected"]
    B --> C["Reconcile state and save a start checkpoint"]
    C --> D["Choose one question and stopping condition"]
    D --> E{"Isolation and locked dependencies verified?"}
    E -->|Yes| F["Run applicable checks with permitted inputs"]
    E -->|Blocked| G["Trace code and record missing runtime evidence"]
    F --> H["Verify findings and update coverage"]
    G --> H
    H --> I["Publish and verify audit files"]
    I --> J["Carry unfinished work to the owning field"]
    I --> K["Aggregate the seven fields once per Berlin week"]
```

- A fresh run pins `main`. A retry keeps the scheduled date, field, and source commit. The audit loads the pinned method index and the applicable modules, verifies their digests, and reconciles the current output head before work and before publication. A missing prior report is recorded as unknown unless there is evidence of an interruption.
- The planning budget is **120 minutes**: roughly 20 for setup, 70 for the field, and 30 for verification, checkpointing, and reporting. The starting discretionary reading split is 60% on carried or changed behavior and 40% on exploration, with per-field adjustments based on comparable visits. The run tracks unique coverage ranges, stable finding IDs, deferred work, and evidence freshness. A missed visit leaves work in its owning field's queue.
- Before importing, building, or testing repository code, preflight verifies the source, proves that executed code cannot access credentials, and checks the exact installed dependency graph against the lockfile. Matching-commit GitHub CI and peer results can be cited as existing evidence, with their original scope. Execution uses synthetic inputs or permitted, already-inspected pre-cutoff data. Real market or vendor observations from 1 January 2025 onward and other reserved windows are excluded.
- Preflight checks runner readiness on every visit. Friday engineering owns deeper runner investigation. On 11 November, preflight recorded both credential isolation and the exact installed locked dependency graph as unverified, so the audit completed its bounded static question and recorded zero product executions. PR [#36](https://github.com/sasasqt/invest/pull/36) had merged into the runner branch for draft PR [#32](https://github.com/sasasqt/invest/pull/32). The 10 November PR review reported no blocking issues at `44aa875` and disclosed that a full Windows-host Docker run was still unverified. The audit still needed to qualify its own execution route. [Preflight record](https://github.com/sasasqt/invest/blob/0c9863e95ab38b93fa22093e6cfdc2149b77bacc/audits/gpt/2026-11-11-evaluation/preflight.json) · [Runner review notice](https://github.com/sasasqt/invest/pull/32#issuecomment-6777952225).
- Publication is confined to `audits/gpt/` on `gpt/repo-audits`. The audit verifies the remote diff and preserves newer concurrent updates. It retains unpublished evidence if publication fails. The dated result records both the status of today's question and overall audit completion. The seven-field summary goes in Sunday's report when available, or the first subsequent report.

[Pinned audit method index](https://github.com/sasasqt/invest/blob/bab6ba12399787496ba1108a9a368e00f8643441/audits/gpt/protocol/rotation-v3-2026-11-02/index.json) · [Continuity state](https://github.com/sasasqt/invest/blob/gpt/repo-audits/audits/gpt/state.json) · [11 November report](https://github.com/sasasqt/invest/blob/0c9863e95ab38b93fa22093e6cfdc2149b77bacc/audits/gpt/2026-11-11.md) · [Publication receipt](https://github.com/sasasqt/invest/blob/0c9863e95ab38b93fa22093e6cfdc2149b77bacc/audits/gpt/2026-11-11-evaluation/publication.json)

### 21:00 · Open pull-request review

```mermaid
flowchart TD
    A["List open PRs including drafts"] --> B["Refresh head and current revision counters"]
    B --> C{"Either verified counter at five?"}
    C -->|Yes| D["Record capped revision and count evidence"]
    C -->|No| E["Prioritize revisions with fewer rounds"]
    E --> F["Review claimed fixes, regressions, and integration"]
    F --> G{"Still open and revisions current?"}
    G -->|Closed| J["Report outcomes and remaining work"]
    G -->|Revisions moved| H["Reassess or report exact incomplete scope"]
    H -->|Can reassess| B
    H -->|Cannot finish| J
    G -->|Current| K{"Completed clean review?"}
    K -->|Yes| L["Summary exists: update it and add a clean notice.<br/>No summary yet: create it, without a separate notice"]
    K -->|No| I["Publish or update detailed review"]
    L --> M["Verify comments on GitHub"]
    I --> M
    M --> J
    D --> J
```

**Eligibility and order.** Keep two separate counts for the period since the PR's most recent head change: published review comments and substantive review rounds that resulted in a published comment or update. Either count reaching **five** caps that revision. Count only verifiably ChatGPT/OpenAI work, using retained comment IDs or run history for attribution. An uncertain origin is excluded and reported. A head change resets both counts, including a force-push back to an older SHA. Comment activity and CI changes leave the counts in place. Eligible revisions with zero rounds go first, then one, then two to four. Within each group, use least recently reviewed first, breaking ties by oldest PR creation time.

**Review.** Pin the head and target commits. Read the full diff in context, relevant contracts, earlier findings, author replies, and overlapping PRs. Check the claimed failure and its fix on base and head where feasible, plus integration against the target branch. Record which checks actually ran, which CI results match the reviewed revision, and what evidence is missing. Check the latest author or maintainer response before reporting that a user decision is needed.

| Conclusion | When it applies |
| --- | --- |
| Changes needed | Verified blocking findings remain. |
| No blocking issues found | The completed review supports technical readiness within its stated validation limits. |
| Review incomplete | Material evidence is missing or the relevant revisions moved before validation finished. |

**Publication.** The routine maintains one detailed top-level Conversation comment per PR, with stable finding IDs, dated history, commit-linked locations, and acceptance checks. Every eligible revisit is a fresh, independent review, also when the head has not changed since the last one; it may cite established CI results, but it reuses no earlier verdict. Every completed clean review (result "No blocking issues found" with no finding open, not even a low or optional one; [fixed form](CLAUDE_WORKFLOW.md#chatgpt-review)) also adds a brief new timeline notice, a comment of its own with its own marker (`invest-pr-clean-notice`, as ChatGPT reported on 2027-01-01) and none of the maintained comment's four markers, also after a review that was not clean, after an incomplete entry and on an unchanged head. The one exception is a clean review that creates the maintained comment, when the PR had none before, not even one that holds only an incomplete entry: the new comment itself is then the notice. A new qualifying notice adds one published comment. An entry that only refreshes the status adds zero substantive rounds and never takes the place of a revisit that is due. Before posting, the routine rechecks open status, revisions, and caps, deduplicates by PR, head, target, and run, then verifies the comment on GitHub. If revisions move and the routine cannot finish, any incomplete review names exactly what was examined. The daily summary records reviewed, capped, deferred, and blocked PRs. The routine may write only its own PR Conversation comments. Maintainers own approvals and merges; the one exception is the bug fix's gated merge during its trial ([merge gate](CLAUDE_WORKFLOW.md#merge-gate)).

[Repository review guidelines](../GIT_GUIDELINES.md#when-reviewing) · Examples from November 2026, before the [fixed form](CLAUDE_WORKFLOW.md#chatgpt-review): [detailed review](https://github.com/sasasqt/invest/pull/41#issuecomment-6726530636) · [clean timeline notice](https://github.com/sasasqt/invest/pull/41#issuecomment-6777953452)

### Independent verification

Both routines apply this path to new or changed candidates, including proposed drops, within the review budget. A PR status refresh that only repeats unchanged evidence needs no fresh candidate review, because it is not a review: it adds no round and never takes the place of a revisit that is due.

```mermaid
flowchart TD
    A["Primary reviewer records candidate and evidence"] --> B{"Fresh independent reviewer available?"}
    B -->|No| C["Record single-reviewed or pending evidence"]
    B -->|Yes| D["Reviewer 2 tests the claim independently"]
    D --> E{"Substantive disagreement?"}
    E -->|No| F["Record evidence label and remaining checks"]
    E -->|Yes| G["Fresh Verifier B tests the deciding question"]
    G -->|Evidence settles it| F
    G -->|Still unresolved| H["Keep plausible with evidence gap"]
```

Reviewer 2 starts with the pinned source and evidence before seeing the primary reviewer's verdict. The checks cover source identity, expected and actual behavior, negative controls where feasible, impact, related code and docs, and duplicate findings. Verifier B weighs both positions and runs a decisive check if it is permitted and takes under a minute. A run can use at most two active helpers. The primary reviewer owns the final evidence labels and publication. [Pinned audit review method](https://github.com/sasasqt/invest/blob/bab6ba12399787496ba1108a9a368e00f8643441/audits/gpt/protocol/rotation-v3-2026-11-02/methods/11-findings-review.md).

### Repository handoffs and peer routines

```mermaid
flowchart TD
    A["Bug hunt and docs audit findings"] --> B["Daily bug fix selects work"]
    B --> C["Fix PRs"]
    C --> D["GitHub CI and ChatGPT PR review"]
    D --> E["Maintainer decision and merge,<br/>or the bug fix's gated merge during its trial"]
    E --> F["New main revision"]
    F --> G["Next rotating audit pins main"]
    H["Peer repo audit evidence"] --> G
    G --> I["Reports and state on gpt/repo-audits"]
```

GitHub Actions runs on PRs and pushes to `main`. The six jobs cover two Python versions, wheel installs, and three independent component installs. Both ChatGPT routines can use matching-revision CI evidence. A proposed fix becomes part of `main` after merge and can be checked against the newly pinned source. [CI workflow](../.github/workflows/ci.yml) · [CI/CD guidelines](../CI_CD_GUIDELINES.md#what-ci-checks-today).

| Peer routine | Handoff visible in the repository |
| --- | --- |
| Bug hunt | Reports defects in `main` on weekdays, according to the [repository README](../README.md). The [open bug mirror](audits/open-bugs.md) lists known items. The repository's author guidelines route new medium/high findings into `TODO.md` through a subsequent PR. |
| Weekly docs audit | Reports stale or inconsistent material; [open and plausible rows](audits/docs-audit.md) identify source, area, and resolution status. The bug-fix routine can act on repository rows. |
| Daily bug fix | Proposes changes through PRs and records decisions in its [status](audits/bug-fix.md) and [decisions](audits/bug-fix-decisions.md) mirrors. The mirrors PR, or the docs-only PR that carries the mirrors when no mirrors PR is open, refreshes the repository copies. |
| Weekly Claude repository audit | Publishes to `claude/repo-audits`; its [mirror](audits/claude/README.md) summarizes findings, coverage, and recommendations. The rotating audit can independently check relevant peer evidence. |
| Idea scout | Records research and engineering proposals. The [ideas mirror](audits/ideas.md) lists proposals marked for adoption that are absent from `TODO.md` and `ROADMAP.md`. |

The [mirror index](audits/README.md) identifies each authoritative source. Files under `docs/audits/` are generated snapshots, refreshed when the mirrors PR, or the docs-only PR that carries them, merges. Check the source date and the current code or PR before relying on a snapshot's status.

## Job alerts

The technical alert covers AI and machine learning, robotics, research software, and related engineering roles. The software alert focuses on backend, platform, DevOps, cloud, and adjacent software roles. Both dedicated alerts look for graduate or entry-level openings originally posted or materially refreshed within seven days. They prefer direct employer pages, confirm whether applications are open, avoid repeating unchanged listings, and report the publication date and application link. Suitable unsolicited application opportunities and optional older active listings appear separately. The general Software Job Alert has a shorter prompt to find relevant opportunities.

```mermaid
flowchart TD
    A["Search for relevant openings"] --> B["Check employer listing and application status"]
    B --> C{"Open and within seven days?"}
    C -->|Yes| D["Deduplicate and add to verified results"]
    C -->|Older and open| E["Consider for older fallback"]
    C -->|Closed or unverified| F["Exclude from verified results"]
    D --> G["Publish dated alert"]
    E --> G
    F --> G
    H["Check for unsolicited applications"] --> G
```

The diagram describes the two dedicated alerts. If the recent search yields zero verified matches, the result states that explicitly.

## S&P 500 mispricing research

The Sunday and Monday tasks share the same evidence workflow. They reconcile index membership and share classes, retain ticker-level coverage, verify filings and timestamped prices, and use metrics suited to each business. The Sunday task screens the full universe and prioritizes up to six evidence-backed deep dives. The Monday task calls for company-level deep dives across the requested universe and reports complete, partial, and unresearched coverage if it runs out of time or access. The outputs are a dated Markdown report, calculation code, an input table, and the ticker coverage ledger, delivered in chat.

```mermaid
flowchart TD
    A["Reconcile constituents and share classes"] --> B["Retrieve filings and timestamped prices"]
    B --> C{"Material evidence sufficient?"}
    C -->|No| D["Record missing inputs and coverage gaps"]
    C -->|Yes| E["Assess business quality and valuation"]
    E --> F{"Which scheduled research task?"}
    F -->|Sunday| G["Screen the universe and select up to six deep dives"]
    F -->|Monday| H["Run company-level deep dives across the universe"]
    D --> I["Deliver research report and coverage ledger"]
    G --> I
    H --> I
```

Material evidence gaps suspend the affected valuation. The report distinguishes verified inputs, derived values, and estimates, and records the research cutoff.

## Crypto market monitoring

The BTC task checks timestamped market and product data, computes indicators from completed candles, and reports the resulting market regime and written plan. It reports unavailable metrics when fresh values cannot be verified. The ZEC task checks price action, funding, open interest, and key levels. It sends an alert only when the configured setup is sufficiently clear. The alert includes the observed trigger, current price, a nearby invalidation level, and downside levels to watch.

```mermaid
flowchart TD
    A["BTC daily schedule"] --> B["Verify data freshness and calculate indicators"]
    B --> C{"Current input verified?"}
    C -->|Yes| D["Assess regime and write plan"]
    C -->|No| E["Flag unavailable inputs in report"]
    F["ZEC hourly check"] --> G["Check price action and derivatives data"]
    G --> H{"Configured setup clear?"}
    H -->|Yes| I["Send alert with trigger and levels"]
    H -->|No| J["Wait for next check"]
```
