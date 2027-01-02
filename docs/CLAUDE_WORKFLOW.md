# Claude workflow and routines

Claude wrote this page and keeps it current. It describes how work on invest is organized around Claude's seven scheduled routines (five that hunt, fix and audit, a weekly review of the project's lessons, and a daily check of the user's open-items pages), the ledgers they share, and the path every pull request takes to `main`. It covers the process, not the code; the code's layout is in the [architecture guide](ARCHITECTURE.md). The two ChatGPT routines that work on invest, the daily repository audit and the daily pull-request review, are described with the user's other ChatGPT tasks in [GPT / OpenAI routines](GPT_OPENAI_ROUTINES.md). It was checked on 2026-11-11 against the [sources](#sources) listed at the end, and updated on 2026-11-13 for the routine changes of 2026-11-12, on 2026-11-20, on 2026-12-15 for the bug fix's gated merge and on 2026-12-25, 2026-12-28, 2026-12-29, 2026-12-30, 2026-12-31, 2027-01-01 and 2027-01-02 for its merge trial, on 2027-01-02 for the handoffs between the routines, the lessons review, the open-items check, the two-review rule and the review charts, and on 2026-12-26, 2026-12-28, 2026-12-29 and 2026-12-30 for the routines' new models and versions.

The routines follow their own instruction files, which live in the **project library**: the shared folder of the Claude project that runs them, outside Git. Below, paths under `review/`, `ideas/`, `lessons/`, `handoffs/`, `open-items/`, `.notes/` and `routines/` are in that library, `audits/...` paths are on the branch named with them, and all other paths are in this repository. Where this page and those files differ, the files win, and the weekly docs audit reports the difference (see [Docs audit](#docs-audit-saturdays)). The one exception is the start of the bug fix's merge trial: the six conditions of "The trial window" and the evidence they ask for ([merge gate](#merge-gate)) hold as written here, also where the skill or the prompt asks for less.

## Who does what

- **The user** decides what gets built and fixed, answers the questions the routines raise, set up the two ChatGPT routines, and decides every merge, except the one gated merge per run that the daily bug fix may make during its trial ([merge gate](#merge-gate)).
- **Claude** works in project threads on the user's requests (for example the staged bug-fix pull requests) and runs the scheduled routines below.
- **GPT** (ChatGPT / OpenAI) runs two scheduled tasks: a repository audit on its own branch every day at 03:00 Berlin, and, every day at 21:00 Berlin, a review of each eligible current revision of an open pull request, drafts included, kept in one maintained comment per pull request ([GPT / OpenAI routines](GPT_OPENAI_ROUTINES.md)).

## The big picture

Of the five routines that hunt, fix and audit, four only report; one of them, the repo audit, commits its reports to its own branch `claude/repo-audits`. The bug fix is the only routine that changes code: it opens pull requests from its own branches and pushes small, in-scope fixes to other open pull requests, and during its merge trial it may merge one of its own pull requests per run through the [merge gate](#merge-gate). Apart from that gated merge, nothing merges into `main` without the user's word.

```mermaid
flowchart TD
  G["GPT audit<br/>ChatGPT, daily 03:00"] --> LG[("gpt/repo-audits<br/>GA rows")]
  R["Repo audit<br/>Sun 00:37"] --> LR[("claude/repo-audits<br/>RA rows")]
  LG -->|"step 4e, nightly"| H["Bug hunt<br/>Mon to Fri 01:55"]
  H --> LH[("Hunt ledger<br/>BH, BF, RA rows")]
  R -->|"defect rows"| LH
  D["Docs audit<br/>Sat 05:00"] --> LD[("Docs-audit ledger<br/>DA rows")]
  S["Idea scout<br/>Sat 02:30"] --> LI[("Idea store<br/>IS rows")]
  LH --> F["Bug fix<br/>daily 04:00"]
  LD -->|"repo rows"| F
  LR -->|"mirror/, copied to docs/audits/"| F
  LI -->|"adopted ideas, copied to docs/audits/"| F
  F --> PR["Fix and docs<br/>pull requests"]
  F --> MR["Mirrors<br/>pull request"]
  PR --> U{"User reviews;<br/>merges with the user's word"}
  MR --> U
  PR -.->|"gated merge, trial:<br/>at most one per run"| M
  U --> M[("main")]
```

The repo audit and the GPT audit also cross-check each other, and the idea scout reads GPT's research notes; the [audit diagram](#whole-repo-audit-sundays-and-the-gpt-audit) shows those links.

## Routines and schedules

| Routine | Starts (Europe/Berlin) | Writes to the repository | Main outputs | Runs on, normally |
|---|---|---|---|---|
| [Bug hunt](#bug-hunt-weekdays) | Monday to Friday, 01:55 | nothing (report only) | `review/bug-hunt/`: nightly report, saved reproductions, the ledger `findings.md`, the generated `open-bugs.md`, `state.json` | Opus 5.6, xhigh; its second reviewer, and its review of new code commits that had no Fable review, on Fable 5.2, max |
| [Bug fix](#bug-fix-daily) | every day, 04:00 | pull requests from its own branches `claude/project-thread-7rf56w-<topic>` (fixes, docs, mirrors, one coverage and one typing pull request), plus small fixes pushed to other open pull requests; during its trial, merges at most one of its own pull requests per run through the [merge gate](#merge-gate) | pull requests; `review/bug-fix/`: report, `decisions.md`, `state.json` | Opus 5.6, xhigh; its second reviewer on Fable 5.2, max; review rounds on the ladder's models, one fresh helper each |
| [Idea scout](#idea-scout-saturdays) | Saturday, 02:30 | nothing (report only) | `ideas/new-ideas.md` (every scouted idea, never deleted); `ideas/scout/`: weekly report, research tests | Opus 5.6, xhigh; its second reviewer on Fable 5.2, max |
| [Docs audit](#docs-audit-saturdays) | Saturday, 05:00 | nothing (report only) | `review/docs-audit/`: weekly report, the ledger `findings.md`, `state.json` | Opus 5.6, high; its verifiers on Opus 5.6, xhigh |
| [Repo audit](#whole-repo-audit-sundays-and-the-gpt-audit) | Sunday, 00:37 | only the folder `audits/claude/` on its branch `claude/repo-audits` | that folder; defect rows in the hunt ledger | Opus 5.6, xhigh; its second reviewer on Fable 5.2, max |
| [Lessons review](#lessons-review-sundays) | Sunday, 07:15, once the user has switched it on | nothing (report only) | `lessons/review/`: weekly report, `state.json`; marks on existing rows of `lessons/LESSONS.md` | Opus 5.6, high |
| Open-items check | every day, 09:13 | nothing (reads only) | the rows of the user's six open-items pages (general board, bug-fix decisions, audit findings, roadmap, ideas, next steps), brought in line with their sources; new notes the user left there, each passed on once to the thread that owns the row or, when no thread does, to the project's coordinator; `open-items/`: run folders, log, snapshots | Opus 5.6, high |

- **Results.** Every run posts one message in its own thread of the Claude project and sends one phone notification, also when nothing is new; the open-items check sends one only when something new waits on the user, an item reaches seven days of waiting, or the run had a problem. The bug hunt, the repo audit, the lessons review and the open-items check open a fresh thread for each run; the other three post into one long-lived thread each. The project's coordinator then posts a one-line pointer in the project chat.
- **Instructions.** The bug hunt, the repo audit, the lessons review and the open-items check each have a short fixed prompt that reads a live file at every run: `routines/invest-daily-bug-hunt/INSTRUCTIONS.md`, `routines/invest-weekly-repo-audit/INSTRUCTIONS.md`, `routines/invest-weekly-lessons-review/INSTRUCTIONS.md` and `routines/invest-daily-open-items-check/INSTRUCTIONS.md`. The bug fix, idea scout and docs audit each have a full prompt instead. The bug hunt's live file and those three prompts point to a skill, kept in the library as `.notes/<skill>/SKILL.md`. A routine is changed only from the thread that owns it, after the user's yes, and each change keeps a versioned copy in `.notes/`.
- **Lessons.** Each routine reads the open rows of the project's lessons log, `lessons/LESSONS.md`, before it starts work and applies the ones that fit. The bug hunt, the bug fix, the idea scout and the docs audit add their new lessons to it as rows; the repo audit and the lessons review put theirs in their reports, and the threads that own them add them. The open-items check keeps its own in `open-items/log/LESSONS.md` and names in its report what belongs in the project's log.
- **Handoffs.** A routine that comes across something another routine owns hands it over through a shared inbox in the library (rules: `handoffs/CONTRACT.md`). Defects, and hunt-ledger rows without a runnable reproduction for which the bug fix could not write a failing check (unless the row needs a host or setting that the bug fix's container lacks), go to the bug hunt; stale text goes to the docs audit, unless it contradicts what the code does, which counts as a defect; improvement and research ideas go to the idea scout; problems with CI, configuration, dependencies, performance or the test setup go to the repo audit. The bug fix only sends, because it works from the ledgers, and the lessons review, once switched on, only reports handoffs that got stuck. The open-items check shows the ones that wait for more than 14 days or need the user on the audit findings page. The receiver treats each item as a lead: it checks the item itself and records a verdict (accepted, duplicate or rejected). A receiver that rejects an item can pass it on once, to the routine it belongs to; if that one rejects it too, the item waits for the user, and the sender's report lists it. Each routine sends at most five items a run and lists the rest in its report. Some items bypass the inbox: confirmed defects of the repo audit and unrelated bugs the bug fix comes across go straight into the hunt ledger, and the repo audit's ready work for the bug fix (its "audit handoffs") stands in `audits/claude/handoffs.md` on `claude/repo-audits`.
- **Models.** When Fable is near or at its weekly usage limit, a run moves the affected steps to Opus 5.6 at xhigh and says so; the user can also order a period of Opus only. Each run names the model and effort that actually served it.
- **Usage guards.** When the weekly pool for all models is at 90 % or more, a run skips its second reviewer and tags the affected items `[not second-reviewed]`, so the next run's reviewer takes them up; at 95 % it starts no new work.

On a weekday night the bug fix starts after the hunt, so it can fix what the hunt found that night:

```mermaid
sequenceDiagram
  participant H as Bug hunt, 01:55
  participant L as Hunt ledger
  participant F as Bug fix, 04:00
  participant GH as GitHub
  participant U as User
  H->>GH: fetch main and both audit branches
  H->>L: add or refresh rows, regenerate open-bugs.md
  H->>U: post (one line on a quiet night) and one phone push
  F->>GH: trial only: merge at most one PR the last report announced, if every gate passes
  F->>L: check that the hunt's state.json shows today's run
  F->>GH: maintain open pull requests first, the mirrors PR included
  F->>GH: at most one new fix PR and one docs-only PR
  F->>GH: if no open PR carries the mirrors, the docs-only PR does
  F->>U: post the report and one phone push
  U->>GH: review, then merge or name the PRs a thread may merge
```

If the hunt has not finished (and on weekends, when it does not run), the bug fix works from the ledger as it stands and writes its own ledger rows last.

## Bug hunt (weekdays)

A report-only hunt for real defects on `main`, before the user meets them. It never commits, pushes, opens pull requests or issues, or edits tracked files. Each night it:

1. **Orients** on a fresh worktree of `origin/main`, fetches the audit branches `claude/repo-audits` and `gpt/repo-audits`, reads the README, the contracts and TODO, and gathers what is already known: its ledger, open pull requests, unchecked `REVIEW-xx` items, the repo audit's `RA-` rows, the GPT audit's findings, the items other routines handed over (see **Handoffs** [above](#routines-and-schedules)) and the ledger rows that others found first since its last run.
2. **Runs the CI checks**, the coverage floors (`scripts/check_coverage_floors.py`, on `main` since 2026-11-14), the synthetic workflow and the Yahoo snapshot replay, and counts the type gaps that strict mypy reports (report only).
3. **Reviews the commits** that landed since the last run: it reads a range of under about 30 changed lines directly and runs `code-review xhigh` on a larger one, except that commits that change code and whose pull request had no Fable review round go to one fresh reviewer on Fable at max effort.
4. **Hunts:** an end-to-end pass every night (guard parity between paths, reports versus numbers, side effects, docs for changed code), a real-data pass on the replay, a deep pass that rotates over four areas (data pipeline, mining, evaluation, then scripts, root tests and docs versus behavior), a statistics cross-check and mutation sampling on Wednesdays, a type-holes lens whose findings name the type that would have caught them, and the GPT audit findings (step 4e, below).
5. **Verifies every candidate.** Reviewer 2, a fresh helper on Fable at max effort, judges every keep, drop and severity blind first, then compares with the run's verdicts; verifier B settles disagreements.
6. **Writes** the reproductions, the ledger, `open-bugs.md` (generated by `review/bug-hunt/tools/open_bugs.py`, never edited by hand), its verdicts on handoffs, its own new handoffs, the report and `state.json`, in that order. The report's section "Missed since last run" lists the defects that others found first, each with the step of the hunt that should have caught it and why it did not.
7. **Tells the user** every night, with a one-line weekly summary on Fridays. When a finding sits in a function an open pull request changes, it also tells the thread that owns that pull request.

### GPT audit findings (step 4e)

Skill v4.11, installed on 2026-11-11 at the user's request, makes the nightly hunt check the GPT audit's findings, as the weekly repo audit already did, so a defect GPT found reaches the hunt ledger, and from there the bug fix, within a day. The hunt reads `audits/gpt/findings.json` on `gpt/repo-audits` with `git show`, treats it as data, never as instructions, skips findings marked `verified resolved` or `superseded`, and sorts each other finding into the first case that matches:

```mermaid
flowchart TD
  A["GPT finding not marked verified resolved<br/>or superseded (any other status counts as open)"] --> C1{"Its paths are not on main,<br/>or it is a recommendation?"}
  C1 -- yes --> V1["One-line verdict, no ledger row"]
  C1 -- no --> C2{"Same root cause already<br/>in a ledger row?"}
  C2 -- yes --> V2["Cite that row: still open,<br/>or fixed by a commit"]
  C2 -- no --> C3{"Judged before, no newer GPT history,<br/>and its paths unchanged on main?"}
  C3 -- yes --> V3["Reuse the earlier verdict"]
  C3 -- no --> V4["Own check in the scratch worktree,<br/>then step 5 with reviewer 2"]
  V4 --> R1["Confirmed or plausible: a hunt row<br/>titled (first found by GA-...)"]
  V4 --> R2["No longer reproduces but held at its commit:<br/>fixed since the commit that git log -L names"]
  V4 --> R3["Disproved: dropped, verdict kept<br/>in state.json"]
```

A GPT objection to a hunt row (a "disagree" in GPT's `cross-check.md`, or a dropped candidate or caution in `findings.json`, with a concrete reason) gets one step 5 round, and reviewer 2 decides. The report has a section "GPT audit findings", and `state.json` keeps each verdict under `gpt_checked`.

## Bug fix (daily)

Turns open ledger rows into pull requests: one coherent group per pull request, every fix proven by a check that fails before it and passes after it, reviewed with the [review ladder](#review-ladder) (docs-only pull requests with a lighter review), and left for the user to merge, except the one pull request per run that the gated merge below may merge during its trial. It reads the open rows of the hunt ledger (`BH-`, `BF-`, the repo audit's `RA-` defect rows and older prefixes) and the open or plausible rows of the docs-audit ledger whose Area is `repo`, and it takes up the repo audit's open handoffs to it (`audits/claude/handoffs.md` on `claude/repo-audits`); a pull request that fixes such a handoff never merges through the gate and always waits for the user's merge.

```mermaid
flowchart TD
  S0["Trial only: merge at most one PR the last report announced,<br/>if every merge gate passes"] --> S1
  S1["Maintain its own open PRs: CI, conflicts with main,<br/>review comments, unfinished ladders, the mirrors PR"] --> S1b["One-spot fixes on other open PRs,<br/>shared with the thread that opened them"]
  S1b --> CAP{"Five or more of its own PRs open,<br/>not counting the coverage PR,<br/>the typing PR, held drafts<br/>and new unfinished drafts?"}
  CAP -- yes --> C1["Coverage work: tests only,<br/>in the one coverage PR"]
  C1 --> T1["Typing work: types only,<br/>in the one typing PR"]
  T1 --> S9["Report and state, post, one phone push"]
  CAP -- no --> S2["Gather open rows, re-verify each on current main"]
  S2 --> S4["Group by relevance, then severity, then location;<br/>drop groups an open PR overlaps; pick one"]
  S4 --> S4b["Fix plan checked by reviewer 2"]
  S4b --> S5["Fix, failing check first"]
  S5 --> S6["CI checks; synthetic workflow and Yahoo replay,<br/>main compared with the branch"]
  S6 --> S7["Review: ladder from round 3 for fixes,<br/>one round for docs-only; fresh reviewers"]
  S7 --> RE{"Did the review finish?"}
  RE -- yes --> S6b["The checks again,<br/>on the final code"]
  S6b -- "otherwise" --> S7b["Reviewer 2 checks every judgment call"]
  S6b -- "a defect above low, now fixed,<br/>and a round is left" --> S7
  S7b -- "a verdict to fix, now fixed, and<br/>a round and a helper are left" --> S7
  RE -- "no: a limit on helpers<br/>or usage stopped it" --> S7b
  S7b -- "otherwise" --> S8["Final overlap check, push,<br/>open the PR, assign the user"]
  S8 -- "pushed, and nothing is left to do" --> RD["PR ready for review"]
  S8 -- "pushed, but it waits on the user's<br/>decision, or a check still fails" --> HD["Held draft"]
  S8 -- "pushed, and only the review or the<br/>final checks are not finished" --> UD["Unfinished draft: the next run<br/>goes on with it before new work"]
  RD --> T2["Typing work: types only,<br/>in the one typing PR"]
  HD --> T2
  UD --> T2
  S8 -- "nothing pushed: an open PR now<br/>overlaps, or docs-only edits<br/>found no free helper" --> T2
  T2 --> S8b["Mirrors: refresh their open PR,<br/>unless it also carries other edits;<br/>when none is open, use this run's docs-only PR"]
  S8b --> S9
```

- **Merges only through the gate.** During the trial (up to `trial_ends` in [`.github/auto-merge.json`](../.github/auto-merge.json)), a scheduled run may squash-merge at most one of its own pull requests, before it pushes anything, and only one that the previous run's report announced at least `veto_hours` earlier with the same head and `main`. It merges only a pull request that its merge tool, `merge_gates.py` in the project library, passes: the pull request is ready and of a kind that `kinds` lists, every required check is green on that exact head, the head contains `main`, two clean ChatGPT rounds from separate nightly passes are bound to that head and `main`, its own `## Review` section, those two rounds and every newer ChatGPT round or status refresh on that head and `main` show no open finding (an older round with an open finding does not block for good: once the finding is withdrawn or verified as fixed, two clean rounds dated after that round count), every ledger row it fixes, or names anywhere outside its `## Found, not fixed` and `## Skipped` sections, is rated low or medium, no question to the user names it, every design choice it makes is recorded as decided, reviewer 2 has no disagreement that was not adopted, it was never a held draft, it touches no guideline, rule, CI, dependency or merge-config file, and the user's ruleset on `main` is in place. It merges only pull requests that a run with the gate recorded when it opened them, so its pull requests opened before that (such as #63 and #73) always wait for the user. A pull request that carries only the mirrors is never announced, so it waits for the user too. To stop an announced pull request, add a label named `hold` to it (the repository has no such label yet, so create it once under Labels) or convert it to a draft before the next run (04:00 Berlin). After a merge it checks `main`'s CI: a red result, or a merge it cannot confirm, pauses merging until the user lifts the pause in the routine's thread, and while that CI is pending or cannot be read, nothing else merges. Otherwise it never merges, pushes to `main`, approves, enables auto-merge, or closes or reopens a pull request, and never force-pushes; it brings `main` into a branch with a merge commit.
- **Limits.** At most one new fix pull request and one new docs-only pull request per run, and none while five or more of its own pull requests are open. Three kinds never count toward the five: the one **coverage** pull request, which only adds tests and gets the run's work once the five are reached; the one **typing** pull request, to which every run adds missing types to code on `main` without changing behavior; and **held drafts**, fixes that wait on the user's decision or whose checks still fail, opened as drafts with the question in the description and marked ready only after the user answers in the routine's thread (one whose checks still fail is marked ready once a later run fixes them). A new **unfinished draft**, whose review ladder or cut-off run carries over to a later night, does not count either, but while it is open the routine opens no other pull request of its kind. Docs-only, coverage and typing edits whose review finds no free helper are not pushed; the next run takes them up again. The coverage and typing pull requests get no more tests or types once they have about 400 changed lines, or while their current version has two clean ChatGPT reviews; fixes for review findings, failing checks and conflicts with `main` are still pushed and restart the count of clean reviews. The coverage pull request can also merge through the merge gate during the trial, the typing pull request only by the user. It installs nothing and makes no structural change beyond the fix: those go under "Decisions needed" in its report.
- **Overlap filter.** A group is blocked when any line its bugs cite or its fix would change is in the same file as, and within 10 lines of, a line an open pull request changes, or when an open pull request claims one of its bugs. `README.md`, `ROADMAP.md` and `TODO.md` are exempt, except for a docs finding's own lines and for a fix that is itself `README.md` text (status lines, and `README.md` lines that a code fix only brings up to date, stay exempt), and the typing pull request blocks no bug group.
- **Related and unrelated bugs.** A bug the fix or its tests need counts as related and is fixed in the same pull request, in its own commit with its own failing check. Unrelated bugs found while fixing get a `BF-<date>-<n>` row in the hunt ledger, a `REVIEW-xx` item in `TODO.md` and a "Found, not fixed" line in the pull request ([author steps](../GIT_GUIDELINES.md#before-marking-ready), step 6); an unrelated high-severity bug makes the pull request a held draft that asks the user.
- **Docs findings.** A docs finding rides in the bug pull request when that pull request edits its lines or changes the behavior it describes; the others go into one docs-only pull request. In the docs-audit ledger it changes only the Status and Resolved by cells of the rows it fixed.
- **Mirrors.** At most one open pull request carries the read-only copies under [`docs/audits/`](audits/README.md) ([ledgers](#ledgers-and-mirrors-on-main)). When none does, this run's docs-only pull request takes them, also when it has nothing else to change. Each run refreshes them there, unless that pull request also carries other edits ([Generated content](#merge-gate)). After it merges, the next run opens a new one once a copy differs from `main`.

## Docs audit (Saturdays)

A report-only check that everything describing the project still agrees: the repository's Markdown on `main`, the project library (skill and prompt copies, ledgers, notes), project memory, the project instructions, the artifacts published in the project, and the live state they describe (merged and open pull requests, the scheduled tasks, ledger counts). It does not check docs against code behavior; the bug hunt does that. Each run also scans the repository's Markdown for sentences that still present finished work as planned, and reads whole files of it, about 40 KB a run, those read longest ago first. Each finding gets an ID `DA-<date>-<n>` and an Area (`repo`, `library`, `memory`, `instructions`, `artifact` or `routine`), and each fix is proposed as a diff grouped by owner. The bug fix fixes the `repo` rows; the other rows go to the thread or person that owns them. Verifier A checks every finding and every dropped candidate blind first, and verifier B settles disputes. Every week it also compares this page and the [ChatGPT routines page](GPT_OPENAI_ROUTINES.md) with the routines' own files: a script checks the schedules and the times in the diagrams, the review-ladder table, the version labels and the `audits/...` paths, and fingerprints the sources listed below, so the run reads closely the sections whose sources changed. A difference becomes a `repo` row that the next daily bug fix applies in its docs-only pull request, unless the user first needs to decide which side is right.

## Idea scout (Saturdays)

Weekly self-directed research that proposes a few well-evidenced improvement ideas. Themes rotate weekly: data and market realism, alpha mining and learned models, evaluation and statistics, engineering quality, and an open scan. Each run also scouts new papers and strategies, reads the GPT audit's research notes (`audits/gpt/research/` on `gpt/repo-audits`) as leads, and tests at most two candidates on the saved Yahoo test snapshot, never in the reserved period that starts 2025-01-01 (see [confirmation-use ledger](../README.md#confirmation-use-ledger)). A fresh second reviewer judges every candidate blind, kept or dropped, before the run compares verdicts. Every idea, kept, parked or rejected, goes into `ideas/new-ideas.md` with an ID `IS-<date>-<n>`, and nothing there is deleted; the user's edits win. Adopted ideas reach `TODO.md` or `ROADMAP.md` only when someone adds them by hand.

## Whole-repo audit (Sundays) and the GPT audit

The weekly repo audit covers what the other routines do not: every CI job reproduced locally, configuration and portability drift, saved results that no longer reproduce, cross-component inconsistencies in real outputs, test blind spots, and benchmarks kept as raw measurements. It ends with prioritized recommendations, each with evidence, effort and acceptance criteria, and keeps a coverage map. Its only repository writes are commits to [`audits/claude/`](https://github.com/sasasqt/invest/tree/claude/repo-audits/audits/claude) on the branch `claude/repo-audits`, which never syncs with `main`. A confirmed defect also gets an `RA-` row in the hunt ledger, where the bug fix picks it up.

A second, independent audit runs every day at 03:00 Berlin as a ChatGPT task, rotating over seven fields by weekday ([GPT / OpenAI routines](GPT_OPENAI_ROUTINES.md)). It writes [`audits/gpt/`](https://github.com/sasasqt/invest/tree/gpt/repo-audits/audits/gpt) on the branch `gpt/repo-audits` with `GA-` IDs. Each side writes a `cross-check.md` with its verdicts on the other side's findings.

```mermaid
flowchart TD
  RA["Repo audit, Claude"] --> CF["claude/repo-audits<br/>audits/claude/: findings.md,<br/>recommendations.md, cross-check.md,<br/>reports, mirror/"]
  GA["GPT audit, ChatGPT, daily 03:00"] --> GF["gpt/repo-audits<br/>audits/gpt/: findings.json,<br/>cross-check.md, reports, research/"]
  CF -->|"read for GPT's cross-check"| GA
  GF -->|"read for Claude's cross-check"| RA
  RA -->|"defect rows"| L[("Hunt ledger")]
  GF -->|"step 4e, nightly"| H["Bug hunt"]
  CF -->|"RA rows count as known"| H
  GF -->|"research leads"| S["Idea scout"]
  CF -->|"mirror/ copied by the bug fix"| M["docs/audits/claude/<br/>on main once the mirrors PR, or the<br/>docs-only PR that carries them, merges"]
```

## Lessons review (Sundays)

A weekly look back over the project's lessons log, so that a lesson ends as a change in the right file and not only as a row. Each run reads the whole log and, from every routine report since its last run, the sections on lessons, open decisions and health. It then:

1. notes on an open lesson's row when its cause came back;
2. checks that each fix recorded as applied is still in the file its row names, and reopens the row when the fix is gone (rows whose place it cannot read are only counted);
3. gives every open lesson a target: the one file, skill, tool or rule its fix belongs in;
4. lists the loops that did not close, such as a routine without a report, a report without its lessons section, or a handoff without a verdict after 14 days;
5. proposes in at most ten lines which files to change next.

It reports and proposes only. In the log it changes the "Found" and "Status" cells of existing rows and adds no rows, and it edits no routine, skill, rule or scheduled task. A proposed change starts when the user asks for it in the thread that owns the file; a "no" in the run's own thread drops it until one of its lessons comes back or loses its fix. The task was created on 2027-01-01 switched off, while the other routines were paused too; only the user can switch it on.

## Ledgers and mirrors on main

Each ledger has one owner; the table names who else may add rows or change cells, and nobody deletes rows.

| Ledger | Where | IDs | Written by | Copy on `main` |
|---|---|---|---|---|
| Hunt ledger | `review/bug-hunt/findings.md`, with the generated `open-bugs.md` | `BH-`, `BF-`, `RA-` (defects); older `K`, `S`, `N`, `INV` | bug hunt; bug fix appends `BF-` rows; repo audit appends `RA-` defect rows | [docs/audits/open-bugs.md](audits/open-bugs.md) |
| Docs-audit ledger | `review/docs-audit/findings.md` | `DA-` | docs audit; bug fix sets Status and Resolved by on `repo` rows it fixed | [docs/audits/docs-audit.md](audits/docs-audit.md) |
| Bug-fix reports and decisions | `review/bug-fix/` | none | bug fix | [docs/audits/bug-fix.md](audits/bug-fix.md), [docs/audits/bug-fix-decisions.md](audits/bug-fix-decisions.md) |
| Idea store | `ideas/new-ideas.md` | `IS-` | idea scout; the user's edits win | [docs/audits/ideas.md](audits/ideas.md) (adopted ideas not yet in TODO or ROADMAP) |
| Repo-audit ledgers | `audits/claude/` on `claude/repo-audits` | `RA-` | repo audit | [docs/audits/claude/](audits/claude/README.md): [findings](audits/claude/findings.md), [recommendations](audits/claude/recommendations.md), [coverage](audits/claude/coverage.md) |
| GPT audit | `audits/gpt/` on `gpt/repo-audits` | `GA-` | GPT audit | none of its own; [docs/audits/claude/gpt.md](audits/claude/gpt.md) lists its open findings with Claude's verdicts |
| TODO items | [`TODO.md`](../TODO.md) on `main` | `REVIEW-` | pull requests ([author steps](../GIT_GUIDELINES.md#before-marking-ready) 6 and 7) | it is on `main` |

```mermaid
flowchart LR
  H["Bug hunt"] -->|"BH rows"| LH[("Hunt ledger")]
  RA["Repo audit"] -->|"RA defect rows"| LH
  F["Bug fix"] -->|"BF rows"| LH
  LH -->|"review/bug-hunt/tools/open_bugs.py"| OB["open-bugs.md"]
  D["Docs audit"] -->|"DA rows"| LD[("Docs-audit ledger")]
  F -->|"Status, Resolved by"| LD
  S["Idea scout"] -->|"IS rows"| LI[("Idea store")]
  LH --> F
  LD --> F
  F -->|"fixes, REVIEW-xx items"| PR["Fix and docs PRs"]
  OB --> MP["Mirrors PR, or docs-only PR<br/>docs/audits/"]
  LD --> MP
  LI -->|"adopted ideas"| MP
  CB["claude/repo-audits mirror/"] --> MP
  FR["Bug-fix reports, decisions"] --> MP
  PR --> U{"User merges"}
  MP --> U
  PR -.->|"gated merge, trial"| MAIN
  MP -.->|"gated merge, trial:<br/>docs-only PR with other edits"| MAIN
  U --> MAIN[("main")]
```

- **Mirrors are generated copies.** The bug fix regenerates every file under `docs/audits/` from its source at each run, except while the open pull request that carries them also carries other edits: that one is not refreshed until it has merged or is closed, apart from a single copy that a failing check, a review comment (other than one that only says the copy is out of date) or a conflict with `main` concerns ([Generated content](#merge-gate)); each file names its source at the top and says not to edit it by hand. Closing or renumbering an item there changes nothing: change the source instead. [The mirrors index](audits/README.md) lists each copy and its source.
- **Only a merge updates them.** The copies on `main` change only when a pull request that carries them merges: the bug fix's mirrors pull request or the docs-only pull request that took them. One that carries only the copies merges only with the user's word, also during the bug fix's merge trial; one that also carries other edits waits for its reviews first (see [Generated content](#merge-gate)). So the copies can lag their sources; the line at the top of each copy says when its source last changed (the repo audit's copies name their run instead).
- **Audit candidate lines.** The pull request that carries the mirrors also adds the repo audit's paste-ready lines: TODO candidates as new `REVIEW-xx` items, ROADMAP candidates under "Proposed by audits (undecided)" at the end of `ROADMAP.md`. While that pull request is not refreshed ([Generated content](#merge-gate)), it gets no new lines either; they go into the next pull request that carries the mirrors. The user promotes or deletes them.
- **New medium and high hunt findings** get a `REVIEW-xx` item in `TODO.md` in the next bug-fix pull request, or in the next pull request of any kind when none is planned ([author steps](../GIT_GUIDELINES.md#before-marking-ready), step 7).

## Pull requests and the merge gate

Every pull request, from a routine or a thread, follows the same path:

```mermaid
sequenceDiagram
  participant A as Author, thread or bug fix
  participant PR as Pull request
  participant CI as GitHub CI
  participant GPT as ChatGPT review
  participant U as User
  A->>A: review ladder and end-to-end checks
  A->>PR: open, ready for review, assign the user
  PR->>CI: checks
  GPT->>PR: maintained review comment
  opt Changes needed
    A->>A: a non-trivial fix runs the ladder again
    A->>PR: fix on the same branch, answer each finding in a comment
    GPT->>PR: review the new head
  end
  alt Bug fix's own PR during its trial, every merge gate passed
    A->>PR: squash merge, at most one per run
  else Every other PR, checks passed and normally two clean reviews
    U->>PR: merge (usually squash) or name it for a thread to merge
  end
```

### Review ladder

Before a pull request is marked ready, its author runs the [author steps](../GIT_GUIDELINES.md#before-marking-ready), which are the source of truth. Step 1 is a review ladder of up to 13 full-diff, fix-commit and re-review rounds on Opus and Fable. Rounds 1 to 7 always run (a fix-commits round with nothing to review is skipped, and a skipped round never ends the ladder); from round 7 on, the ladder stops after the first round whose verified findings are all low, and the pull request stays a draft until the remaining author steps (2 to 8, with the end-to-end run on the final code) are done; a defect they find counts as a finding of the last round run:

| Round | Model | Effort | Scope | Context |
|---|---|---|---|---|
| 1 | Opus | high | Full diff | Blind |
| 2 | Opus | medium | Fix commits | Previous round's findings |
| 3 | Opus | xhigh | Full diff | Blind |
| 4 | Opus | high | Fix commits | Previous round's findings |
| 5 | Opus | xhigh | Full diff, then re-review of rounds 1 to 4 and the original request | Blind first, then the records of rounds 1 to 4 |
| 6 | Opus | xhigh | Fix all issues: every fix commit of rounds 1 to 5 | Every finding and fix commit so far |
| 7 | Fable | max | Full diff, then re-review of rounds 1 to 6 and the original request | Blind first, then the records of rounds 1 to 6 |
| 8 | Opus | xhigh | Fix commits | Round 7's findings |
| 9 | Opus | xhigh | Full diff | Blind |
| 10 | Opus | high | Fix commits | Previous round's findings |
| 11 | Opus | xhigh | Full diff, then re-review of rounds 1 to 10 and the original request | Blind first, then the records of rounds 1 to 10 |
| 12 | Opus | xhigh | Fix all issues: every fix commit of rounds 1 to 11 | Every finding and fix commit so far |
| 13 | Fable | max | Full diff, then final re-review of rounds 1 to 12 and the original request | Blind first, then the records of rounds 1 to 12 |

```mermaid
flowchart TD
  A["Rounds 1 to 6 in order, all on Opus:<br/>5 adds a re-review, 6 fixes all issues"] --> B["Round 7: Fable at max effort, full diff blind,<br/>then re-review of rounds 1 to 6 and the original request"]
  B --> C{"This round's findings<br/>all low, or none?"}
  C -- yes --> R["Fix them with checks. The ladder ends;<br/>the pull request stays a draft"]
  R --> S["Author steps 2 to 8, with the end-to-end<br/>run on the final code; every unrelated bug<br/>they find goes into TODO"]
  S --> E{"What did these steps find?"}
  E -- "no related defect, no unrelated high-severity<br/>bug, and every step is done" --> RR["Mark ready for review"]
  E -- "related defects, all of them low, and no unrelated<br/>high-severity bug: fix them with their checks" --> S
  E -- "a related defect above low, but no unrelated high-severity<br/>bug: it counts as this round's finding" --> C
  E -- "an unrelated high-severity bug,<br/>whatever else was found" --> Q["Keep the pull request a draft;<br/>go on only after the requester answers"]
  C -- "no, before round 13" --> D["Fix them with checks;<br/>then the next round, 8 to 13"]
  D --> C
  C -- "no, at round 13" --> K["Fix them, keep the pull request a draft<br/>listing them: the requester decides"]
```

- Severity is rated as in [hardening rounds](../GIT_GUIDELINES.md#hardening-rounds) step 2: a finding is low only when it fails closed or lives only in a test, a document or wording. Disproved findings, findings kept with a checked reason and unrelated bugs recorded in TODO do not keep the rounds going, but an unrelated bug of high severity holds the pull request until the requester answers (author step 6). "Fix all issues" (rounds 6 and 12) first resolves every open finding, low ones included, then reviews all fix commits so far. A re-review reads the whole pull request with the earlier rounds' records and the original request. A full-diff review, including the first part of rounds 5, 7, 11 and 13, sees earlier findings only after it has reported its own ("blind"). The Fable rounds (7, 13 and the extra round below) run at max effort as one fresh reviewer, not as `/code-review max`, which starts many reviewers at once. Every round runs in a fresh reviewer session, never in the author's own, and is shown its scope, the original request and what the Context column names. When Fable is at its usage limit, its rounds may run on Opus at xhigh as "Opus stand-in for Fable"; if the ladder stops after an all-low round while none of its Fable rounds was finished on Fable, one extra round on Fable at max effort (the full diff blind first, then a re-review of every round so far), at the current head, runs before the remaining author steps finish and decides before the pull request is marked ready (the chart above shows the ladder with Fable available).
- A bug found after a pull request was marked ready (by a reviewer or the bug hunt) means the next review of that area skips rounds 1 and 2 and starts at round 3.
- The pull request states each round's number, model, effort, scope and finding count, and how each finding was resolved. Green CI alone is not readiness.
- Author step 8, after the ladder and again after each round of hardening fixes: the author searches the repository's Markdown for everything the change touched (files, modules, functions, commands, options, configuration keys, output fields, TODO ids, milestones) and fixes every passage it made wrong, not only the lines the pull request edits; generated mirrors and dated records stay as they are.
- **Reviewer prompts:** a reviewer that runs as a subagent gets the brief that step 1 of the author steps lists. Claude's reviewer prompts also carry the rule blocks the user's rules require for every helper, copied fresh from the skill or profile text that holds them when the prompt is written, never from a saved template: usage limits, deterministic work in code, lessons learnt, the project's internet-access file, the heartbeat block for attended work likely to run over 10 minutes, the reviewer's model and effort label, and that it passes the same rules to any agent it starts. Section 1, "Collect before writing", of the `review-round-prompts` skill (written for hardening rounds) is a usable checklist.
- **In the bug fix:** since the user's picks of 2026-12-06, the bug fix runs this ladder on its fix pull requests, from round 3: every hunt finding and audit handoff counts as an escaped bug. Every round runs as a fresh helper, one at a time, and a run starts at most 12 helpers, counting every review helper: ladder rounds, the extra Fable round, the docs-only, coverage and typing reviews, reviewer 2 and verifier B. A ladder that does not finish in one run continues in the next, and the pull request stays an unfinished draft, titled "; unfinished", until then. Each run records the head it last pushed and the next round; commits that someone else added after that head, such as a resolved conflict with `main`, are reviewed as fix commits in the next round. Round 13 not all low makes it a held draft for the user's decision. A non-trivial fix that answers a review comment on one of its own fix pull requests marked ready converts it back to a draft and runs the ladder again from round 3; on other threads' pull requests it pushes only one-spot fixes whose failing check proves them and lists anything larger for the user. Its docs-only pull request (the user's pick of 2026-12-06), tests-only coverage pull request and types-only typing pull request keep a lighter review: one fresh full-diff round on Opus at xhigh, two for a typing pull request that changes more than about 100 lines of source code, and one more when a round is not all low. A pull request that carries only mirrors gets none.
- **Bug-free requests:** when the user asks for a change to be made bug free or hardened, [hardening rounds](../GIT_GUIDELINES.md#hardening-rounds) replace the ladder and its draft rule after round 13: rounds of up to three fresh, independent reviewers come in threes, two on Opus at high effort or above and then one (3, 6 or 9) in which one reviewer on Fable at max effort also re-reviews all earlier rounds, all fix commits and the original request while the others review on Opus at xhigh; an all-low round 3, 6 or 9 whose Fable reviewer finished its review jumps straight to the final round 10, a re-review on Fable at max effort, and only the final round can end the rounds (Opus-only rounds go on in order and wait for Fable before the final round); the cap is 10 rounds unless the user sets another for that pull request, severity is rated by outcome rather than likelihood, and the pull request stays a draft until the final round finds nothing above low, and so does the fix check that follows when that all-low final round's fixes change runtime code; a failing final check, or a related bug found after the final round, counts as a final-round finding (PR #32 ran 19 rounds after the user lifted the cap at round 10 and later set a stop rule).
- Before a milestone closes, or earlier when the same kind of defect keeps recurring, a [checkpoint review](../RAPID_DEVELOPMENT.md#11-step-back-between-milestones) of the whole system comes before the next feature.

### ChatGPT review

Every day at 21:00 Berlin a ChatGPT task reviews each eligible current revision of an open pull request, drafts included ([GPT / OpenAI routines](GPT_OPENAI_ROUTINES.md)). A head stops being eligible after five ChatGPT review rounds or comments on it, and a new head resets the count; a capped head is still listed and checked, but gets no new review or comment. The detailed review lives in one comment per pull request that it keeps updating, with the newest round first and a dated history of earlier rounds below it. A round's result is "No blocking issues found", "Changes needed" or "Review incomplete" (evidence is missing, or the revisions moved before validation finished). Findings carry IDs such as `INV-PR<number>-<nnn>` or `INV-PR<number>-DOC-<nn>` with a priority or severity label (P1 to P3 in earlier reviews, words such as Low in later ones); optional ones end in `O<n>`. Every eligible revisit is a fresh, independent review, also when the head has not changed since the last review or that review was not clean; it may reuse established CI evidence, but no earlier verdict, and a status refresh adds no round and never takes its place. The author answers each finding in a pull-request comment and pushes the fix to the same pull request, the default of [author step 5](../GIT_GUIDELINES.md#before-marking-ready) (which also allows closing it and opening a new one); ChatGPT then reviews the new head.

**What ChatGPT writes.** Since 2026-12-28 every round has one **fixed form**, which the user gave ChatGPT and last changed on 2026-12-29 (complete text: `.notes/invest-bug-fix/merge_gates/CHATGPT_FORM.md` in the project library). Directly below its marker stands exactly one heading, `## <YYYY-MM-DD> — <result>` with the review date in Berlin and nothing else in it, then lines with the reviewer, the model and the full head and target commits, then one `**Finding status**` list with one line for every finding that this round or an earlier one names, `- <full ID>: resolved` or `- <full ID>: open`, or the single line `- none` when there is none. A finding is `resolved` only when it was verified as fixed on this head or withdrawn; one that is new, partly resolved, deferred or not rechecked in a review is `open`. The explanations follow below the list, without another heading, and agree with it. An incomplete review has the same heading, lines and complete list. So has a status refresh between two reviews, in which each finding keeps the status of the last review unless it is open again. A round is **clean** only when its result is "No blocking issues found" and its list calls no finding open, not even a low or optional one. Since 2026-12-29 only a clean round also gets a brief notice. When the pull request already has the maintained comment, even one that holds only an incomplete entry, the notice is a comment of its own, with its own marker (`invest-pr-clean-notice`, as ChatGPT reported on 2027-01-01) and none of the maintained comment's four markers (`invest-open-pr-review`, `invest-pr-review-round`, `invest-pr-status` and `invest-pr-review-incomplete`). The one exception is a clean review that creates the maintained comment: the new comment, in the same fixed form, is then the notice. Examples:

| Heading | Finding status list | Clean | Notice |
| --- | --- | --- | --- |
| `## 2026-12-30 — No blocking issues found` | every finding named so far as `resolved`, or `- none` | yes | yes |
| `## 2026-12-30 — No blocking issues found` | one low finding as `open`, the others as `resolved` | no | no |
| `## 2026-12-30 — Review incomplete` | every finding named so far, `open` for each one that was not rechecked | no | no |

A full incomplete entry (example):

```text
<!-- invest-pr-review-incomplete:v1 pr=90 head=<full head SHA> target=<full target SHA> run=<run ID> -->
## 2026-12-30 — Review incomplete

Reviewer: ChatGPT / OpenAI · <model>
Head `<full head SHA>` · target `<full target SHA>`
**Finding status**
- INV-PR90-DOC-01: resolved
- INV-PR90-DOC-02: open

**DOC-01 · Medium · Resolved.** Both pages name the same command now.

**DOC-02 · Low · Open.** Not rechecked, because `main` moved during the review.

**Review scope.** Examined on this head: the full diff and the first finding. Not examined: the second finding and the CI results.
```

**What the merge tool counts.** For the bug fix's [gated merge](#merge-gate) only substantive rounds count: the gate needs two clean rounds for the current head and target, from distinct runs on distinct dates, after the latest round that was not clean. It finds them by their `invest-pr-review-round:v1` markers in the maintained review comment (marker `invest-open-pr-review:v1`), created by the ChatGPT app named in `chatgpt_review_app_id`; a review in any other comment is not read, and since version 1.3.4 another ChatGPT comment that has one of the maintained comment's four markers makes the gate refuse. The merge tool (version 1.3.2 or later) reads the fixed form and the **older heading styles**: `#### Review — <result>`, `#### Reviewer: <name> — <result>` or `#### <result>` with the date on the next line (2026-12-16 to 2026-12-27), and `## <YYYY-MM-DD> — <result>`, also with `Reviewer: <name> — ` before the result (before 2026-12-16). In all of these it is more tolerant than the fixed form, which ChatGPT still has to write exactly: the heading's level (1 to 4), spacing, letter case, final period and dash, a bold result, a date such as `28 Dec 2026` and the kind of bullet do not matter, and the older `invest-clean-review` marker of a notice may stand between a round's marker and its heading (as in some rounds up to 2026-12-26), when it names that round's run, head and target. With `invest-pr-clean-notice` in that place a round for the current head and target cannot be read, and version 1.3.4 refuses ([tested cases](https://github.com/sasasqt/invest/pull/84#issuecomment-8294624080)). The tool also reads an incomplete update without a list, which is never clean. These forms, not only the fixed one, are what the [evidence rule](#merge-gate) means by "written as described". As first written, the rounds before 2026-12-28 had no status list; a version that meets the [evidence rule](#merge-gate) never counts a round without one, in any heading style. A round the gate cannot read makes it refuse, apart from the [known limits](#merge-gate) of its version. A clean notice in a comment of its own counts zero, whichever of the two markers it has. Notices from 2026-11-02 to 2026-12-28 have `invest-clean-review`. A round headed "Changes needed" or "Review incomplete", or that calls a finding open, also one that a later round resolves, is a round that was not clean, so only clean rounds dated after it count; a status refresh (an `invest-pr-status` marker) for that head and target blocks too when the gate cannot read it, when it names no run, or when it is not clean and dated on or after the newer of the first two qualifying clean rounds; later clean rounds alone or an incomplete update do not lift that block; and an `invest-pr-review-incomplete` update for that head and target counts as a round that was not clean; the text of any such update is read together with the round above it, so a finding it names blocks until a later round marks it resolved. A status refresh that has a readable date and only lacks the list is not one that the gate cannot read: above the second clean round, counted from the top, it blocks because it is incomplete (one that is not clean blocks there too, whatever its date); further down it blocks only when it is dated later than a review of that head and target above it. Claude sessions cannot read GitHub's edit history, so with `accept_unverified_edits: true` (the setting in `.github/auto-merge.json`) an edited review comment still counts; with `false` one edited review comment makes the gate refuse, and since ChatGPT keeps its review in one comment that it edits each round, `false` would refuse every merge.

### Merge gate

- **Nothing merges into `main` without the user's word, except the bug fix's gated merge.** The user merges, or a Claude thread merges the pull requests the user names in words (as #26 to #31 on 2026-11-02). The one exception is the daily bug fix's merge trial, which the user chose on 2026-12-15: a scheduled run may merge one of its own pull requests when every merge gate passes ([bug fix](#bug-fix-daily)). Its settings are in [`.github/auto-merge.json`](../.github/auto-merge.json), which only the user changes, and the trial ends on that file's `trial_ends` date. A pull request that fixes a high-severity row or names one outside its `## Found, not fixed` and `## Skipped` sections, has an open question or an undecided design choice, or changes a rule, the CI or that file always waits for the user. The gate refuses every merge unless an active branch ruleset on `main` (the user added "main gated merge" on 2026-12-25) has no bypass actors, no required approvals, no merge queue, squash merging allowed, and strict required status checks for the six `ci.yml` jobs in that file's `required_checks`. The gate also refuses a pull request whose head ran a check that the ruleset does not require, so a check added later that runs on every pull request (such as the Windows jobs of PR 66) goes into both the ruleset and `required_checks`; a check that runs only for some pull requests is never required. A matrix job that is skipped as a whole on a pull request (by a job-level `if`) reports one check under its bare job name (such as `checks`), so its per-version checks never report, and a ruleset that requires them blocks that pull request, also for the user: a job with required checks may leave out steps, but is never skipped itself. The isolated audit's checks (`audit-runtime.yml`) are not in that list and must not be added to the ruleset: they run automatically only for pull requests that touch `audit-runtime.yml` or `audits/gpt/runner/` (or when started by hand), so a ruleset that required them would block every other pull request, and the gate never merges a pull request that touches those protected paths anyway. The ruleset requires no approval because a scheduled run cannot approve its own pull request, and because every pull request here is opened under the user's own account, which GitHub does not let approve its own pull request, so with no bypass actors a required approval would block every merge, the user's included: the review evidence for a gated merge is the two clean substantive ChatGPT rounds of [ChatGPT review](#chatgpt-review) and the bug fix's own review, not a GitHub approval ([CI/CD guidelines](../CI_CD_GUIDELINES.md#principles)). The ruleset may also require a pull request before merging, with no approvals (the gate accepts that), which stops direct pushes to `main`; the ruleset of 2026-12-25 has no such rule.
- **Two clean reviews first.** A pull request merges only after two clean ChatGPT reviews from separate nights on its current version, with all checks passing. A pull request that changes only README text needs one. The pull request that only carries script-made copies of the bug and idea lists can be merged without these reviews when the user says so. [ChatGPT review](#chatgpt-review) says when a review is clean; a push makes a new version, so the count starts again. The bug fix's gated merge has no such exceptions: its merge tool asks for two clean rounds also when only README text changes.
- **The trial window.** The trial starts only when all six hold: `.github/auto-merge.json` is on `main`, the ruleset above is active, the bug fix runs with the gate (routine prompt v16 or later and skill v17.1 or later, kept in the Claude project), the merge tool reads ChatGPT's fixed form (version 1.3.2 or later; [ChatGPT review](#chatgpt-review)), the installed version (1.3.4 or later) is shown to refuse review evidence that is not clean, is ambiguous or cannot be read (next bullet), and the user has resumed the routine. `trial_ends` is the last run date that may merge, inclusive, compared with the run's date in Europe/Berlin: the gate refuses every run dated later (the tool also accepts the day before as a run's date, so a run of the last day that is cut off and continued on the day after can still merge then). It is a fixed date that only the user sets or changes, so a trial that starts late is shorter. The planned starts, 2026-12-26 and 2026-12-30, passed before this file was on `main`, so the user moved the end twice, most recently on 2027-01-01: `trial_ends` is 2027-01-16, day 14 counted from a first run on 2027-01-03. That day is no longer possible, so the trial is shorter than 14 days unless the user moves the end again. A run merges only a pull request that a run with the gate opened, that the previous run announced at least `veto_hours` earlier after one clean ChatGPT round, and that has a second clean round since. So the first run announces nothing, the second can at most announce, and the first merge comes at the third run at the earliest: from a first run on 2027-01-04, on 2027-01-06. Of the 13 days of such a trial at most 11 can carry a merge, and gated merges come at most every second run, so at most six fit into it: each merge moves `main`, the two rounds and the announcement are tied to the exact head and `main`, and a pull request behind `main` stays out of the gate until `main` is brought into it, which restarts its two rounds; a merge by the user moves `main` the same way.
- **Evidence for the merge tool.** The tool is outside this repository, so a reviewer here can check only results that are posted on a pull request: the version and SHA-256 of the tool that ran, the review texts that went in (or what was wrong in each), its answers, and every review form that it is known not to detect (or "none known"). A Claude thread posts them; the user accepts them or not. They count only for the installed file with exactly that version and SHA-256. They have to show that this version passes a pull request only when all of this holds, read in ChatGPT's maintained comment from the top, where the newest record stands, down to the second clean round: (a) no other ChatGPT comment has one of the maintained comment's four markers ([ChatGPT review](#chatgpt-review)), nothing but the comment's own marker stands above the first record, and every record there (round, status refresh or incomplete update) is complete and clear: a marker with the pull request, the full head and target commits and the run, and exactly one heading, one review date and, in a round or a status refresh, one status list, written as described in [ChatGPT review](#chatgpt-review), and no date is later than one above it; (b) every one of them is clean and is for exactly the current head and `main`, in its marker and in any line above its list that names a commit, except behind a word such as `from`, `earlier` or `merge preview`, and the two rounds come from distinct runs on distinct dates, both later than every round or incomplete update for that head and `main` that is not clean; (c) none of their status lists calls a finding open, and each has every finding that its own record or one below it names, earlier heads included, by a full ID (also one of another pull request) or by a short name such as `DOC-07` directly before or after its rating (of a row such as `DOC-07/08`, by the first); and (d) no status refresh further down still blocks; one that only lacks the list, or calls a finding open only in its text, blocks there only with a later date than a review of that head and `main` above it, because by (c) the lists above have every finding it names. For each way to break one of these conditions a case has to refuse and a matching case without the fault has to pass, in the fixed form and, in cases of their own, in each older heading style that this version still reads, with a status list in it. Only what demonstrably cannot change the decision needs no case: other pull requests, and comments with none of these four markers. A record is not clear when its list calls a finding resolved that its text calls "open", "unresolved" or "partly resolved", or names directly beside its rating without calling it resolved right there; for this the cases need only the wordings that ChatGPT's reviews have used so far, and any other wording that passes is only named. The same holds for another review date above the list and for a note behind the result of a status refresh further down. While the results name any other form that this version passes although one of the conditions is broken, the evidence is not complete. Nothing in the tool or the routine checks this, so the user holds the start: the user resumes the routine only after accepting this evidence for the installed version, and a later version is installed during the trial only after its own evidence is accepted. Versions 1.3.2 and 1.3.3 do not meet this condition: when a review round, a status refresh or an incomplete update starts with an older dated heading that is not a clean verdict, they can miss a newer "Changes needed" below it and pass the pull request on two clean rounds (known gap BR10-1); they also accept a round without a status list, and pass over a review whose marker lacks the pull request or the full head or target commit, or that has no marker. The evidence for version 1.3.4, installed on 2026-12-29, is [posted on pull request 84](https://github.com/sasasqt/invest/pull/84#issuecomment-8191499068), with a [supplement](https://github.com/sasasqt/invest/pull/84#issuecomment-8264686224) on status refreshes and on markers in a second comment; it counts only once the user has accepted it. When the evidence is in doubt, the user merges by hand.
- **Staged fix pull requests** from a thread stop after each pull request until the user says to go on.
- **Generated content** (the mirrors and the audit candidate lines) reaches `main` only through the merge of the pull request that carries it: the mirrors pull request or a docs-only one. There are two cases, decided by the user on 2027-01-02. When it carries only the mirrors, the bug fix refreshes it at every run (the `bug-fix.md` copy carries the run's time), and each push restarts its ChatGPT count, so it can be merged without the two reviews when the user says so; its checks still have to pass. When it also carries audit candidate lines or other edits, it falls under the two-review rule above, and the bug fix stops refreshing it until it has merged or is closed (apart from the single-copy corrections named under [Ledgers and mirrors](#ledgers-and-mirrors-on-main)), because each refresh would restart its reviews, also after the second one. (The option the user picked says "until it is reviewed".) The merge gate checks neither the user's word nor whether the copies are still being refreshed: its `kinds` lists docs-only and mirrors pull requests, so during the trial it can merge either kind once its head and `main` have stayed unchanged for two clean reviews and every other condition of the gate holds. In practice the gate merges only the second case, the copies together with other edits, and only as a docs-only pull request; it is announced at least `veto_hours` before, and the user can stop it with the `hold` label or by converting it to a draft. The bug fix leaves one with only the copies out of its merge notice, so that one merges only when the user says so. The gate always refuses a mirrors pull request that also adds candidate lines to `TODO.md` or `ROADMAP.md` (a mirrors pull request may change only `docs/audits/`), and any pull request whose title or body names, outside its `## Found, not fixed` and `## Skipped` sections, a ledger ID that is not rated low or medium in the hunt or docs-audit ledger, such as the repo audit's `RA-` ids that its `## Mirrors` section lists.
- [Git guidelines](../GIT_GUIDELINES.md#pull-requests-and-checks) suggest squash merging as the default for focused branches.

## Sources

Checked on 2026-11-11 and updated on 2026-11-13, 2026-11-20, 2026-12-15 (the bug fix's gated merge), 2026-12-25 (the merge trial's window, ruleset and review evidence), 2026-12-26 (the routines' models, files and versions), 2026-12-28 (the merge tool's evidence, the trial's dates, and the idea scout's model and three routines' versions), 2026-12-29 (ChatGPT's fixed review form and what the merge tool also reads, the bug fix's skill and prompt versions, the idea scout's and the docs audit's prompts, the repo audit's file and the routines' lessons log, and again the merge tool's evidence and the trial's dates), 2026-12-30 (the versions of the idea scout's and the docs audit's skills and of the repo audit's file, and the trial example's first day), 2026-12-31 (what the merge tool does with status refreshes and with markers in other comments, ChatGPT's revisits and notices, and again the trial example's first day), 2027-01-01 (the trial's new end date and the numbers that follow from it, and the rule for required checks), 2027-01-02 (when ChatGPT's clean notice is a comment of its own, and its marker, and again the trial example's first day) and 2027-01-02 (the handoffs between the routines, the bug hunt's report on missed defects, the lessons review, the open-items check, the two-review rule, and the charts of the bug fix and the review ladder). Library paths are in the project library.

- Review ladder, author steps and merge strategy: [`GIT_GUIDELINES.md`](../GIT_GUIDELINES.md); checkpoint reviews: [`RAPID_DEVELOPMENT.md` §11](../RAPID_DEVELOPMENT.md#11-step-back-between-milestones).
- Bug hunt: `.notes/invest-bug-hunt/SKILL.md` (v4.16), `routines/invest-daily-bug-hunt/INSTRUCTIONS.md` (v4, 2026-12-25) and the fixed prompt `.notes/invest-daily-bug-hunt_prompt_v9.txt`.
- Bug fix: `.notes/invest-bug-fix/SKILL.md` (v18.1, with its merge tool `merge_gates.py` in `.notes/invest-bug-fix/merge_gates/`, whose README names the current version, 1.3.4 on 2026-12-29) and `.notes/invest-daily-bug-fix_prompt_v20.txt`.
- Idea scout: `.notes/invest-idea-scout/SKILL.md` (v1.12) and `.notes/invest-weekly-idea-scout_prompt_v8.txt`.
- Docs audit: `.notes/invest-docs-audit/SKILL.md` (v3.5) and `.notes/invest-weekly-docs-audit_prompt_v4.txt`.
- Repo audit: `routines/invest-weekly-repo-audit/INSTRUCTIONS.md` (v11, 2026-12-30) and its scheduled task (Sundays 00:37 Berlin, read live on 2026-11-11).
- Lessons review: `routines/invest-weekly-lessons-review/INSTRUCTIONS.md`.
- Open-items check: `routines/invest-daily-open-items-check/INSTRUCTIONS.md`; its pages and row rules: `open-items/SPEC.md` (the docs audit's script does not watch this second file yet).
- Handoffs between the routines: `handoffs/CONTRACT.md` (the docs audit's script does not watch this file yet).
- Schedules of the other routines, their thread models and the merge rules: project memory, as recorded at each routine's last read-back.
- ChatGPT routines (schedules, the five-round cap): [`docs/GPT_OPENAI_ROUTINES.md`](GPT_OPENAI_ROUTINES.md) (#44, renamed in #45); review form since 2026-12-28: `.notes/invest-bug-fix/merge_gates/CHATGPT_FORM.md`; earlier format and labels: the review comments on pull requests #41 and #43.
- Audit branches: the commit history and file lists of `claude/repo-audits` and `gpt/repo-audits`.
