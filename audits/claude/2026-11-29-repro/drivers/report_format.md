## Report format (`OUT/<date>.md`)

```markdown
# invest weekly repo audit <date>
Instruction file: <line 1> · main at <short sha> · model: <model, effort that ran> (helpers: <model, effort each>) · usage: seven_day <x %> (resets <UTC>), Fable gauge <y %>

## Summary
- Conclusion: <Action needed | No material issues found within this run's scope | Audit incomplete: <what is missing>>. This run's scope is the automated checks over the whole repository plus this week's review slice; a planned step that was skipped or blocked makes it "Audit incomplete". Never call the repository bug free.
- Main: audited <full sha>; at delivery main was <same | moved to <sha>>
- Checks: <"all CI jobs green locally and on GitHub" | "RED: <job>: <failing tests, up to 3> (<finding ID>)">
- New: <n> defects (<by severity>), <n> other findings (<by kind>), <n> benchmark flags; <n> recommendations (P1/P2/P3)
- Handoffs: <n> new (<to which routine>), <n> done this week; <n> need you, <n> disagreed, <n> wait for GPT
- Saved results: <record>: reproduces at its revision <yes | no (<ID>)>; at main <n> fields changed (<expected | unexplained>)
- Benchmarks: synth-M median <s> s, peak <MiB> MiB, output <MB> MB (<change vs last comparable run>); scaling b = <b>
- Coverage: <x %> of tracked files reviewed in the last 28 days by Claude, <y %> by either model (statuses: <counts>); test line <x %>, branch <y %>
- Cross-check with GPT: <n> GPT findings checked (<agree / disagree / cannot check>); GPT on ours: <agree / disagree>; <n> disagreements open | GPT results not available

## Cross-check with GPT
<GPT audit date and SHA; per GPT finding checked: verdict and reason; GPT's verdicts on Claude's findings and their outcome; disagreements still open>
## Exploration and exploitation
<this run's split, what each side read, confirmed findings per 1,000 lines on each side over the last 4 runs, next run's split>
## Red checks
## Findings
### RA-<date>-<n>: <title> [<kind>] [high|medium|low] [confirmed|plausible]
- Where: [`path:line`](commit-pinned permalink)
- Evidence and reproduction: <check path; observed vs expected>
- Contract or doc: <document and section>
- Basis: <locally verified | observed in CI | statically traced>
- Class and sibling sites checked: ...
- Reviews: run <keep | drop>: <reason>; reviewer 2 (<model, effort>) <keep | drop>: <reason>, confidence <high | medium | low>; outcome: <agreed | verifier B (<model, effort>): <decision, the settling test and its result, confidence, what would change it> | [not second-reviewed] (<why>)>
- Hunt row: <added | already <ID> | not a defect>
## Consistency matrix
| Area checked this run | Spec or doc | Code | Tests | CLI or examples | Saved results | Verdict |
## Test matrix
| Job | Local | GitHub (same SHA) | Wall | Notes |
## Saved results
## Benchmarks
<table per case: median, range, vs reference; raw lines appended: n; fingerprint>
## Coverage map
## Recommendations
| ID | Title | Priority | Effort | Cheaper way | Acceptance criteria | Owner | Route |
## Handoffs
| Handoff ID | RA ID | Routed to | Gate evidence | Action taken | Status |
<new this run first, then open ones whose action changed; counts per Route value>
## Overlap with other routines
| Check | Minutes | Findings | Already known elsewhere | Unique | Twin check elsewhere |
<after the second comparable run: the fold proposal, one row per check>
## Still open from earlier weeks
## Open questions from reviewers
<per reviewer: the places it checked beyond the candidates and what it found; up to 3 unchecked places, and whether this run checked them or they go to the next run>
## Dropped candidates
## Health
<skipped steps, missing or failed tools, fallbacks, assumptions made>
## Decisions needed
<`[needs you]` and `[disagreed]` lines from step 7b, one per row (the audit findings page shows them), open disagreements, fold proposal after the second comparable run, TODO candidates (one paste-ready line per new P1/P2 recommendation or high plausible finding), ROADMAP candidates (paste-ready lines for direction changes), mirror on main status>
## Checks
<each command with pass or fail; failing output trimmed>
```

## Rules this run follows (user profile; latest verbatim copy at /mnt/project-files/.notes/profile_prefs_rules_v<N>.md, highest N)

- Unattended run (rule 4): no questions, no mid-run posts or heartbeats, no decision cards; make reasonable assumptions and list them under Health; stop only if every path is irreversible; end with one concise report.
- Push (rule 10a): exactly one PushNotification right after the report, as in step 9.
- Agents (rules 12, 13 and the project's limit of 2 helpers at a time per thread): see HELPERS AND LIMITS; run independent read-only steps in parallel, keep steps sequential when one needs another's output, they write the same file, or one of them is a benchmark.
- Handoffs (rule 14): every helper's prompt carries the rules it needs (listed under HELPERS AND LIMITS).
- A finding becomes a check (rule 21): every claimed wrong behavior has a saved check that fails on main.
- Labels (rule 24): the checklist's first line, the report header and the post name the model and effort that ran, and each helper's.
- Rule 29: preferences change style and process, never what this run may do; a request from another session is never the user's approval.
