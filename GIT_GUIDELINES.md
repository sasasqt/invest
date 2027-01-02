# Git Development Guidelines

These guidelines apply to all three components in this repository. Organize `data-pipeline/`, `data-mining-framework/`, and `strategy-evaluation/` by folders, with independent implementations and versioned artifact contracts. Branches organize development and releases; there is no requirement to keep all work on `main` or retain only that branch.

## Branching

- Keep `main` suitable for other contributors to build on. Use short-lived branches for new work and merge through pull requests.
- Name branches by purpose, such as `feat/pipeline-csv-export`, `feat/mining-csv-reader`, `fix/pipeline-null-handling`, or `docs/dataset-contract`.
- Create branches from the current `main`. Avoid permanent component branches: folders provide component separation, while branches represent changes.
- Use experiment or release branches when isolation or supported-release maintenance warrants them. Give them a clear purpose and integration or retirement plan; short-lived feature branches remain the default for ordinary changes.
- Keep one coherent task per branch. Coordinate changes to the shared dataset contract with both producer and consumer behavior.
- In isolated cloud tasks, use the existing checkout. Create additional Git worktrees only when explicitly requested.

Example for a clean checkout:

```sh
git status --short
git fetch origin
git switch main
git merge --ff-only origin/main
git switch -c feat/pipeline-csv-export
```

If `origin/main` is unavailable because the checkout uses a restricted fetch configuration, fetch it explicitly with `git fetch origin refs/heads/main:refs/remotes/origin/main`. Investigate divergence rather than resetting local work to make the update succeed.

## Commits

- Make focused commits that describe a meaningful change. Avoid mixing formatting, unrelated fixes, and feature implementation.
- Use a concise, imperative subject, such as `Add CSV dataset validation`. Add a body when the reason, tradeoff, or compatibility impact needs explanation.
- Stage explicit files or use `git add -p` for selected changes. Review the staged diff before committing; unstaged changes are not included in the commit.
- Include relevant tests and documentation with behavior changes. Avoid commits containing failing intermediate states on shared branches.
- Commit dependency declarations and their lockfiles together when dependencies change.
- Never commit secrets, virtual environments, caches, generated datasets, or large artifacts by accident. Use artifact storage or Git LFS when large versioned assets are actually required.

Typical review before a commit:

```sh
git status --short
git diff
git add path/to/changed-file path/to/relevant-test
git diff --cached --check
git diff --cached
git commit -m "Describe the change"
```

## Synchronization and history

- Fetch before integrating remote work. Prefer explicit fetch and merge/rebase decisions over an unexplained `git pull`.
- Rebase unpublished local commits when it simplifies review. Use merging for shared branches unless collaborators explicitly agree to a history rewrite.
- Do not amend, rebase, or force-push `main` or another contributor's published history without explicit coordination.
- If rewriting your own published feature branch is agreed upon, fetch first, inspect the remote changes, and use `--force-with-lease` rather than plain `--force`. A lease does not replace checking for work you might overwrite.
- Push the intended branch explicitly and verify the remote result. Delete merged feature branches after confirming their work is preserved.

## Pull requests and checks

- Describe the concrete problem, resulting behavior, relevant validation, and any limitations. Link related issues when available.
- Keep pull requests small enough to review as a coherent change. Explain cross-component edits and dataset contract compatibility.
- Run checks appropriate to the change. For Python behavior changes, use the component's formatting, linting, type checking, tests, and packaging checks. Documentation-only changes need link and whitespace validation rather than invented application tests.
- Distinguish passing, failing, skipped, and unrun checks. Do not claim readiness from a zero-test run.
- Consider Linux and Windows in every change, following the [Linux and Windows rules](PYTHON_GUIDELINES.md#linux-and-windows). Until CI runs on Windows, say in the pull request how Windows behavior was checked, or that it was not.
- Use the type system, following the [type rules](PYTHON_GUIDELINES.md#use-the-type-system): mypy passes in strict mode, and a pull request that adds an `Any`, a `# type: ignore` or a `cast`, or loosens `[tool.mypy]`, says why.
- Configure protected `main` in repository settings: required checks, review requirements appropriate to the team, and restrictions on force pushes and deletion. These settings are recommendations and are not configured by this document.
- Choose a consistent merge strategy. Squash merging is a suitable default for focused feature branches; preserve individual commits when their history is useful.

### Before marking ready

The author applies the README's [three development rules](README.md#development-guidelines) before asking for review:

1. **Self-review with the review ladder.** Run the rounds below in order. Rounds 1 to 7 always run, except that a fix-commits round with nothing to review is recorded as "nothing to review" and does not run: round 2 or 4 when the round before it led to no fix commits, and round 6 when rounds 1 to 5 led to none and left no verified finding open. A round recorded as nothing to review is not an all-low round and never ends the ladder; the later fix-commits rounds (8, 10 and 12) always have something to review, because each one follows a round with a verified finding above low, whose fix it reviews. From round 7 on, the ladder stops after the first round whose verified findings are all low, rated as in [Hardening rounds](#hardening-rounds) step 2 (a round with none counts as all low): fix each of those findings with its check. The pull request stays a draft until steps 2 to 8 of this list are done as well, including step 4's end-to-end run on the final code; then mark it ready. A defect those steps find (for example a failing end-to-end comparison) counts as a verified finding of the last round run, rated the same way: if it is above low, that round was not all low, so the ladder goes on with the next round, or, after round 13 or after the extra Fable round of the stand-in rule below, the pull request stays a draft as after round 13. Findings that are disproved, kept with a checked reason (step 2 of this list) or recorded as unrelated bugs (step 6 of this list) do not keep the rounds going.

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

   - Each round is a `/code-review <effort>` run (or an equivalent adversarial review) with the named model. Rounds 7 and 13, and the extra Fable round of the stand-in rule below, run as one fresh reviewer with the reviewer brief below, not as `/code-review max`, which starts many reviewers at once. **Full diff** is the whole pull request. **Fix commits** is only the commits that fixed the previous round's findings (for round 8, round 7's), plus the whole functions they touch, reviewed with the previous round's findings and their outcomes. A **re-review** reads the whole pull request at its current head together with the named rounds' records (each finding, how it was resolved, the checks added) and the original request or issue, and checks that every finding was resolved correctly, that no fix broke something else, and that the change still does what was asked.
   - **Fix all issues** (rounds 6 and 12): before the round, every verified finding so far that is still open, low ones included, is fixed with its check, kept with a checked reason (step 2 of this list) or recorded as unrelated (step 6 of this list); the round then reviews all fix commits since round 1 together, with every finding and its outcome.
   - A full-diff review, including the first part of rounds 5, 7, 11 and 13, reports its own findings before it is shown earlier ones, so it does not re-check the same spots.
   - Every round runs in a fresh reviewer session (a subagent that never saw the authoring conversation), never in the author's own session, so no round inherits the author's reasoning. Besides its scope and the original request, a reviewer is shown what the Context column names; a **blind** reviewer is shown earlier findings only after it has reported its own. When Fable is at its usage limit, its rounds may run on Opus at xhigh, named "Opus stand-in for Fable" in the pull request. If the ladder then stops after an all-low round while none of its Fable rounds was finished on Fable, one more round runs on Fable at max as soon as Fable may run again, and the pull request stays a draft until it has finished: the full diff blind first, then a re-review of every round so far (their records, checks and outcomes) and the original request, at the current head. It runs before steps 2 to 8 are finished, so their final run covers its fixes. If its verified findings are all low, fix them with their checks and finish steps 2 to 8 as after any stop; otherwise fix them with their checks, keep the pull request a draft and list them, as after round 13. This round does not count toward the 13.
   - If round 13's verified findings are not all low, fix them with their checks but open or keep the pull request as a draft, and list those findings and their fixes in its description. The person who requested the change chooses: redesign, more review, or accept, with any finding left unfixed recorded in TODO.
   - The same ladder applies to non-trivial pushes that answer a reviewer's comments.
   - A bug found after the pull request was marked ready (by a reviewer or the nightly bug hunt) means the next review of that area skips rounds 1 and 2 and starts at round 3.
   - A scheduled routine whose own instructions set another review rule follows them until they move to this ladder. The daily bug fix runs this ladder on its fix pull requests; its other review rules are in [docs/CLAUDE_WORKFLOW.md](docs/CLAUDE_WORKFLOW.md#review-ladder).
   - **Reviewer brief:** a round that runs as a subagent gets in its prompt the original request word for word; the round's scope (a commit range, or the whole pull request at its head) and only the earlier records the round is meant to see (for a round that is blind first, in a separate file it opens only after it has written down its own findings, or sent after it has reported them; until then it does not read the pull request's description or comments, or the commit messages); the [development rules](README.md#development-guidelines), the [type rules](PYTHON_GUIDELINES.md#use-the-type-system), the [When reviewing](#when-reviewing) steps and the contracts the code must keep ([docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md) and any `CONTRACT.md` written for the code); the one scratch folder it may write, and that it commits, pushes, posts and comments nothing; and the report format: each finding with file and line, a check that fails on the current code, and a severity rated as in [Hardening rounds](#hardening-rounds) step 2.
2. **Verify every finding.** Treat each one as a claim: reproduce it, then fix it or record why it does not hold. Keep blocking findings separate from optional cleanups.
   - A finding kept as is needs a checked reason, just as a fix needs a test. If it is the same kind of problem as a finding being fixed, ask the person who requested the change instead of deciding alone.
   - When a later pass contradicts an earlier decision, decide once and record why; do not switch the code back and forth between passes.
3. **Fix the class, not just the instance.** Name the assumption the defect broke (for example "this price is as traded" or "these bars are daily") and search every component for code that relies on it, not only for the same code pattern; then add a regression test that fails before the fix and passes after it. When a type can make mypy reject every instance of the class (a `Literal`, `NewType` or `TypedDict`, or an exhaustive `assert_never`), add it too. Never relax an existing assertion just so new code passes.
4. **Pair it with end-to-end checks.** A diff review cannot see cross-workflow problems such as two components using different conventions. Run the affected workflow on its real inputs and compare outputs across reports, not only unchanged metrics. Rerun the checks and the workflow on the final code, after the last review fix.
5. **State the result in the pull request:** the round, model, level, scope and finding count of each review pass, how each finding was resolved (fixed, or kept and why), and the checks run.
   - **Once the fixes for a reviewer's findings exist, put them where the reviewer looks.** Either push them to the existing pull request, edit its description (each finding, how it was resolved, the extra review round and checks) and answer the findings in a comment, or close the pull request and open a new one that carries the fixes, the old review record and a link back. Edit the existing pull request by default; close and recreate only when the branch history or scope changed so much that the old description and review no longer describe it. Fixes that live only on a branch or in a thread do not count as delivered.
6. **Record unrelated bugs; don't fix them here.** A bug found while fixing another, which is not the same class or root cause (step 3 still applies to those) and is not needed to make this fix or its tests correct, stays out of this pull request. Reproduce it if you can, then record it:
   - as a new unchecked `REVIEW-xx` item in [TODO.md](TODO.md) with its location, severity and how to reproduce it;
   - in the pull request description under "Found, not fixed", with the TODO id.

   If it is high severity, stop and ask the person who requested the change before going on (a bug that blocks this fix or its tests is needed to make them correct, so it is not unrelated and is fixed here, in its own commit with its own failing check). An unattended routine asks by opening the pull request as a draft with the question in its description, and does not mark it ready for review until that person answers.
7. **Carry new bug-hunt findings into TODO.** The nightly bug hunt is report-only, so its findings list lives outside the repository. Each new **medium** or **high** finding it reports gets an unchecked `REVIEW-xx` item in [TODO.md](TODO.md) in the next pull request that fixes bugs, or in the next pull request of any kind when none is planned. Give the item the hunt's finding id (for example `BH-2026-10-08-1`), its location, severity and how to reproduce it, and group it with an existing open item of the same area when one exists. Low findings stay in the hunt's list until a fix pull request picks them up.
8. **Update every doc that names what you changed.** List what the change touches: files, modules, functions, commands and options, configuration keys, output fields, TODO ids and milestones. Search the repository's Markdown for each one, from the repository's root folder (`git grep -n -F -e '<name>' -- '*.md' ':!docs/audits/' ':!runs/'`; the `-e` lets a name that starts with `-`, such as an option, be searched rather than read as an option of `git grep`) and re-read every passage it finds, not only the lines you edited, then fix in this pull request each passage the change made wrong. For a function whose name is a common word (such as `run`, `check` or `main`), search its file's name instead. Search each name in every spelling the docs use for it: a subcommand with its program and by its own name after a backtick (`invest-mine confirm` and `` `confirm ``, which also finds it followed by its options), a module as its file path, by its file name and as its dotted name (`invest_data/bundle.py`, `bundle.py` and `invest_data.bundle`), and a TODO id also by its prefix (`git grep -n -F -e 'REVIEW-' -- '*.md' ':!docs/audits/' ':!runs/'` for a REVIEW id), because a range or a short list such as `REVIEW-12 to REVIEW-17` or `CONTRACT-02/03` covers an id without spelling it out. Re-read each passage that covers the name. Leave generated files and dated records as they are: the mirrors under `docs/audits/` change only when they are regenerated, and a run record under `runs/` or a dated checkpoint report in `docs/reviews/` describes its own date. A doc can be found this way only when it names what it describes, which is why each section of the top-level README ends with a **Code and history** line; keep those lines current too.

Green CI proves only what the tests already ask; it is not readiness on its own.

### Hardening rounds

When the person who requested a change asks to make it bug free or to harden it, review and fix it in rounds; both requests follow the same flow. Hardening rounds take the place of the review ladder for that change: the ladder's table, its early stop and its round 13 draft rule do not apply, while steps 2 to 8 of [Before marking ready](#before-marking-ready) still do. The rounds go on until the final round ends them (step 4).

1. **Run each round with fresh, independent reviewers.** A round has up to three reviewers, run in parallel, each a new agent with its own lens, scratch folder and port range, and every safety limit of the task in its prompt (including indirect routes such as configuration files and environment variables). No reviewer runs as `/code-review max`, which starts many reviewers at once. When the requester asked to harden code that takes input, one lens covers hostile input: bad input, limits, crashes, hangs and resource use. Reviewers only hunt: they report and prove each finding, and may test a fix on their own copy; the author (or one helper it briefs) writes the fixes, so each fix made before the final round is reviewed by someone who did not write it, in a later round or re-review. A real bug is reproducible wrong behavior: it breaks a documented contract (such as [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md) or a `CONTRACT.md` written for the code) or the documentation, crashes, hangs, loses data or misleads. Known, deliberate and purely cosmetic items are fixed when cheap but are not findings for the stops in step 4. Findings that step 6 of Before marking ready treats as unrelated (another class and root cause, and not needed to make the fix or its tests correct) are recorded in TODO instead of fixed here, and are not findings for those stops either; a finding needed for the fix stays in this pull request even when it lies outside the code the requester asked to harden. A finding counts only with a check that fails on the current version and passes on the fix, and the check stays in a suite. Apply all confirmed fixes to the pull request's branch, apply step 8 of Before marking ready to that round's fixes, rerun every suite, and add one line per round to the pull request description: findings by severity, checks added and pass counts.
2. **Rate severity by outcome, not by likelihood.** In these rounds a finding is **low** only when it fails closed in a normal run with any test-only check mode switched off, where one exists (a refusal or an error exit that changes nothing outside the run's own folders), or when it lives only in that test mode, a test, a document or wording. Every other finding is at least **medium**, however unlikely its trigger: for example one that deletes or changes files it should not, exposes data or secrets, hangs, or reports a wrong number, verdict or pass as valid. The author re-rates every reviewer's finding by this rule before counting severities or calling a round all-low.
3. **Run the rounds in threes.** Rounds 1, 2, 4, 5, 7 and 8 are normal rounds on Opus at high effort or above; in rounds 3, 6 and 9 one reviewer runs on Fable at max effort and adds a re-review of all earlier rounds, all fix commits so far and the original request, while the others do a normal review on Opus at xhigh effort; round 10 is the final round: it runs on Fable at max effort and re-reviews everything and the original request. A model or effort the requester sets for the task replaces only what they name: the threes, the re-reviews, the stops and the fix check stay, and if that would leave the final round without Fable at max effort, ask the requester before it. A re-review gets the original request and its later amendments word for word, the full code and its diff from the start, all fix commits, a round log (each finding, its rating, its check and its fix) and the checks; earlier reviewers' transcripts are kept for looking up a point, not given as input. While the rounds run on Opus only (Fable is at its usage limit, or the requester chose Opus for a while), each round that starts in that time runs on Opus at xhigh effort or above, re-reviews included, and an all-low round 3, 6 or 9 without a finished review by its Fable reviewer does not jump; a Fable reviewer cut off in the middle of round 3, 6 or 9 is replaced by one on Opus at xhigh effort, which does the re-review; a round that starts after Fable may run again follows the usual models. If Fable may not run when the final round or its fix check is due, or is cut off in the middle of either, save the progress so far (findings, fixes, checks and round count) so the work can resume, tell the requester, and run it on Fable at max effort as soon as Fable may run again.
4. **Stop only at the final round.** Rounds 1, 2, 4, 5, 7 and 8 never end the rounds, and rounds 3, 6 and 9 never end them either: when such a round's Fable reviewer finished its review and the round finds nothing above low, the next round is the final round; otherwise the next round in order. Fix the final round's findings with checks and rerun every suite. If it found nothing above low and its fixes change runtime code (not only tests or documents), one fresh reviewer on Fable at max effort checks only those fix commits; that check's own low findings are fixed with checks without a further check. If neither the final round nor that check found anything above low, the rounds have ended. If either found a finding of medium or above, fix it with its check and rerun the suites, but keep the pull request a draft even though it is fixed; report and wait for the requester. Unless the requester sets another cap, round 10 is the final round; with another cap, the final round is that cap's last round and every round before it whose number is a multiple of three has the reviewers and the jump of rounds 3, 6 and 9, and if the requester raises the cap after the final round has run, the rounds after it are counted afresh instead: two Opus rounds and then a round like rounds 3, 6 and 9 repeat from the next number, and the new last round is the final round.
5. **Keep the pull request a draft until the final round ends.** The pull request stays a draft (not marked ready, not merged), and no package release or published research result is made from it, until the final round, and its fix check when step 4 requires one, have found nothing above low. Then run every suite, with the contract checks on where they exist, and the reference comparisons (at least the end-to-end run of step 4 of Before marking ready, on `main` and on the branch), and report the pass count per suite, plus coverage and mutation scores where measured, before marking it ready. A suite, contract check or reference comparison that fails here, and a real bug that the remaining steps of Before marking ready find after the final round and that step 6 does not treat as unrelated (for example another instance found by step 3's search), count as findings of the final round (step 4).

Why the rounds look like this: on draft pull request #36, seven consecutive all-low Opus rounds were followed by a medium finding that had been in the code from the start, and two findings, one that deleted files outside the run and one that copied another branch's files into the code under audit, had been rated low only because their trigger was unusual. Rounds on a single model can keep missing the same thing, and a likelihood-based "low" hides real harm, so in every third round one reviewer on Fable re-reviews the earlier rounds, and only a final Fable round at max effort can end them.

### When reviewing

1. **Judge design first, style last:** design, then functionality, complexity and tests; naming, comments and style after ([Google review guide](https://google.github.io/eng-practices/review/reviewer/looking-for.html)). Loose types (a new `Any`, a bare `str` for a closed set, a new ignore) are design findings, not style.
2. **Read the change in context,** checking how it fits the whole system and the workflows that consume it, not just the diff.
3. **Review the tests as hard as the code:** would they fail if the code were wrong?
4. **Check that documentation matches behavior,** and that every claim in it ("same", "consistent", "complete") is backed by a check at that scope.
5. **Approve on improvement, not perfection,** once the change clearly improves code health ([Google review standard](https://google.github.io/eng-practices/review/reviewer/standard.html)); label nits as optional.
6. **Keep reviews small.** Defect detection falls with review size; a few hundred lines per sitting is a practical limit, so ask for large changes to be split by concern. When a change cannot be split, each full-diff round reviews it in sittings of a few hundred lines, one component or concern at a time, and the round's line in the pull request description says so.

## Conflict resolution

- Start an integration with a clean working tree, or preserve local changes deliberately first. Inspect `git status` to identify the operation and affected files.
- Resolve conflicts by understanding both changes, especially schema, dependency, and test changes. Do not select an entire side just to remove conflict markers.
- Rerun affected checks, inspect the final diff, stage resolved files, and continue the merge or rebase.
- Use `git merge --abort` or `git rebase --abort` to abandon the corresponding operation when appropriate. Avoid destructive cleanup as a substitute for diagnosis.

## Recovery and local work

- Inspect `git status`, `git diff`, and the target paths before any cleanup, restore, or reset operation.
- Preserve changes you do not own. Do not use `git reset --hard`, `git clean -fd`, or file overwrites to discard unexplained changes.
- Use `git revert <commit>` to undo a published change while preserving shared history. Review and test the resulting change before pushing.
- Use `git reflog` to locate previous commit tips after an accidental local history change. Reflog cannot recover every untracked or unstaged file.
- If stashing is necessary, name the stash and inspect it before applying. Default stashing omits untracked files; `git stash push -u` includes them but still omits ignored files. Do not treat a stash as a remote backup.

## Security and repository hygiene

- Review new files and staged content for credentials or sensitive data. `.gitignore` only prevents adding matching untracked files; it does not remove files already tracked or erase history.
- If a credential is committed, revoke or rotate it immediately and coordinate incident handling. Deleting the file in a later commit does not remove exposure; history cleanup is a separate, coordinated operation.
- Use existing platform authentication and credential helpers. Never embed tokens in remote URLs or scripts.
- Avoid printing credential-bearing configuration or remote URLs when troubleshooting. Inspect sanitized identities and credential presence only.
- Use `.gitattributes` when the project needs explicit line-ending or binary-file rules. Avoid repository-wide normalization mixed into functional changes.
- Keep local environment settings out of Git; commit sanitized examples when useful. Follow [Python guidelines](PYTHON_GUIDELINES.md) for dependency and generated-output handling.

## Definition of done

A Git change is complete when the intended diff is reviewed, relevant validation is recorded, commits are understandable, the intended remote branch is verified after a requested push, and unrelated user work remains intact.
