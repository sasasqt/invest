# CI/CD Guidelines

How changes are checked, released, and turned into reproducible research results. The workflow lives in [`.github/workflows/ci.yml`](.github/workflows/ci.yml); keep this document and that file consistent.

## What CI checks today

Every pull request and every push to `main` runs:

| Job | Checks |
|---|---|
| `checks` (Python 3.11 and 3.13) | `uv sync --frozen`, `ruff format --check`, `ruff check`, `mypy` in strict mode on all three `src/` trees, `scripts/` and the type tests in `tests/type_checks/`, `pytest` with branch coverage, the per-file and total coverage floors (`scripts/check_coverage_floors.py`, floors in `pyproject.toml`), and an offline check of relative Markdown links and heading anchors (`scripts/check_markdown_links.py`) |
| `tests-windows` (Python 3.11 and 3.13, `windows-latest`) | `uv sync --frozen`, strict `mypy` (which also type-checks the Windows side of platform checks) and `pytest` without coverage, in Git Bash. Formatting, lint, coverage floors and link checks do not depend on the platform and run only in `checks` |
| `wheels` | Builds all three wheels and their source archives, checks that each carries the license text and metadata (`scripts/check_dist_license.py`), installs the wheels into a clean venv, runs each CLI's `--help`, then runs the component tests and the end-to-end test against the installed wheels |
| `independent-install` (one per component) | Installs the component into a clean venv with only its declared dependencies and runs its own tests. Also fails if evaluation can import mining. |

A PR is mergeable only when all jobs are green on its latest commit.

**Markdown-only pull requests** leave out the long test suites. When a pull request into `main` changes only paths that end in `.md` (a renamed file also counts under its old name), each job still runs and reports under its usual name, but skips its own test suite; [`scripts/markdown_only.py`](scripts/markdown_only.py) decides this in every job. A push to `main` always runs everything, and so does a pull request into another branch, because GitHub can move it to `main` later without a new run. What remains covers what a Markdown change can break: formatting (`ruff format` also formats the Python blocks in `.md` files), links, types, the builds with their license check, the installs, and, on Linux and Windows, `uv run pytest tests --ignore=tests/test_pipeline.py`, because some of those tests read the README and this guide. Coverage is not measured. Do not skip a whole job instead, with a job-level `if` or a path filter: a skipped matrix job reports under its bare name and a workflow that a path filter leaves out reports nothing, so a required check such as `checks (3.11)` would stay pending and block the merge. Markdown under `audits/gpt/runner/` also starts the [conditional audit checks](#conditional-isolated-audit-checks).

mypy runs in strict mode with the settings in `pyproject.toml` ([type rules](PYTHON_GUIDELINES.md#use-the-type-system)), which add `warn_unreachable` and the error codes `ignore-without-code`, `truthy-bool`, `redundant-expr` and `possibly-undefined`. It checks the three `src/` trees, `scripts/` and the type tests in `tests/type_checks/`; [QUALITY-04](TODO.md#m1--packages-and-tooling) adds the test trees.

## Conditional isolated audit checks

Changes to the [audit workflow](.github/workflows/audit-runtime.yml) or its
[runner tools](audits/gpt/runner/README.md) also run Linux/Docker collection-boundary
checks on Python 3.11 and 3.13, and the runner's host-side tests on Windows
(`windows-2025`, no Docker) with the same two Python versions. Generated containers try file, directory, results-root
and all printed-summary links to harmless host-only canaries, plus hard links,
special files and oversized output. Ordinary output must still collect. Only a
bounded, link-free host snapshot is uploaded; rejection is a failed runner result.
Host unit tests also check that uv settings such as `cache-dir`, file names, build
output and container output from the audited source cannot steer host-side uv or
start workflow commands.

After those checks pass, the workflow runs both full isolated audit jobs. Current
`main` is resolved once and pinned for the complete matrix; manual runs may instead
specify an exact source SHA and an optional historical control SHA. Old failing
trials remain historical failures. These jobs supplement the normal eight CI jobs;
they do not replace their tests or establish a Docker audit on a Windows host or
historical investment results. See the [Python checks](PYTHON_GUIDELINES.md#development-checks)
for local commands and the runner README for limits.

## Principles

- **Same commands locally and in CI.** CI runs exactly the commands listed in the [Python guidelines](PYTHON_GUIDELINES.md#development-checks). If you add a check, add it in both places in the same change.
- **Fast and deterministic.** Tests use small synthetic fixtures, fixed seeds and no network. Source adapters are tested with fabricated vendor-format responses (for example `invest_data.testing` for Yahoo), never with downloaded data, which must not be committed. A run over about 5 minutes or a test that depends on the clock or a live service needs fixing, not a retry.
- **Frozen dependencies.** Install with `uv sync --frozen` from the committed `uv.lock`. Dependency changes update `pyproject.toml` and `uv.lock` in the same commit, and their CI run is the review evidence.
- **Least privilege.** Workflows default to `permissions: contents: read`. A job that needs more (publishing a release, writing comments) declares it in that job only.
- **Pinned actions.** Reference third-party actions by full commit SHA with the version in a comment (`uses: actions/checkout@<sha> # v4.4.0`). Update pins deliberately, ideally through Dependabot or Renovate PRs, and read the changelog.
- **No secrets in pull-request jobs.** Jobs triggered by `pull_request` must not need credentials. Never use `pull_request_target` to run code from a PR branch. Store data-vendor keys as environment secrets available only to protected-branch or manual workflows.
- **Never weaken a check to get green.** Don't skip, mark `xfail`, or delete a failing test, loosen a tolerance, or add a `# type: ignore` without its error code and a reason on the line and in the pull request ([type rules](PYTHON_GUIDELINES.md#use-the-type-system)). A failing test is a bug until proven otherwise; re-run once only for infrastructure failures (checkout, install, runner loss). The one exception: a test may skip where the platform or a tool cannot do what it checks (POSIX permission bits or symbolic links on Windows, permission checks run as root, a Git older than 2.32, `chattr` without root), with the reason in the marker or the `pytest.skip` message ([Linux and Windows rules](PYTHON_GUIDELINES.md#linux-and-windows)).
- **Fail on warnings that signal bugs.** `RuntimeWarning` from project code is an error in pytest (see `filterwarnings` in `pyproject.toml`). It usually means a division by zero or NaN propagation.
- **Required checks on `main`.** Protect `main`: require the CI jobs above, at least one review, and an up-to-date branch before merge. Prefer squash or merge commits per the [Git guidelines](GIT_GUIDELINES.md); never force-push `main`.

## What every change must keep green

- **Contract compatibility.** Changes to `invest_data.bundle` or `invest_data.schemas` must keep reading existing bundles. Incompatible changes bump `contract_version` and add a reader for the old version plus fixtures for both. Versioned fields inside the contract (for example signals `factor_evidence` or `verdict.json`) follow the same rule, with one exception: when an old version cannot satisfy a new safety check (factor evidence v1 has no tested horizon), refuse it with a migration message that names how to regenerate it, document the migration in the [data contract](docs/DATA_CONTRACT.md), and never infer the missing field or relabel the old version.
- **Causality tests.** The tests showing that future data cannot change past signals, fills, or equity are a release gate. A change that needs to edit them needs a reviewer who understands why.
- **Accounting reconciliation.** The engine raises `AccountingError` when equity does not reconcile; tests must exercise every cost type that is added.
- **Component independence.** Evaluation must not import mining, and neither may import another component's private modules. The `independent-install` job enforces this.

## Continuous delivery: releases

This is a library and research toolkit, so "delivery" means versioned packages and reproducible results, not a deployed service. No release has been tagged yet: all three packages are still `0.1.0` and there is no `CHANGELOG.md`. The rules below start with the first release; until then, record breaking artifact changes in the PR description and the affected README or contract section.

1. **Versioning.** Each component follows semantic versioning in its own `pyproject.toml`. Bump the minor version for new behavior, the major version for breaking changes to a public API, CLI, or artifact contract, and record the change in a `CHANGELOG.md` entry.
2. **Tagging.** Release from `main` only, with tags `<package>-v<version>` (for example `invest-evaluation-v0.2.0`).
3. **Build and verify.** The `wheels` CI job already builds every wheel and source archive, checks that each carries the license (`scripts/check_dist_license.py`, which expects the archives of every workspace member), and installs and tests every wheel. A release workflow (not added yet) repeats the build, install and tests for the tagged package with `uv build --package <name>`, then publishes; to run the license check as well, it builds all packages or first gives the check a package option. Use PyPI trusted publishing (OIDC) rather than stored API tokens.
4. **Operator or contract changes.** If `OPERATOR_VERSION`, `ARTIFACT_VERSION`, or `CONTRACT_VERSION` changes, the release notes must say which saved factors, signals, or bundles need regenerating.

## Reproducible research runs

Treat a published research result like a release:

- Run it from a clean, committed revision. The evaluation manifest records `code_revision` and `code_dirty` for the checkout the evaluator was loaded from (`code_dirty` counts uncommitted changes to tracked files and untracked files Git does not ignore; both are `null` for code Git does not track, such as an installed wheel); a run from a dirty tree is exploratory only, and `scripts/save_run.py` refuses to record it.
- Use the frozen lockfile, fixed seeds, and dataset bundles identified by `content_sha256`.
- Keep generated outputs under `artifacts/` (ignored by Git), including raw vendor snapshots. A result built from a downloaded source cites the snapshot's `snapshot.json` hashes; republishing the same snapshot must give the same `content_sha256`. Archive results that matter in an artifact store with their manifest. Commit a small record of each historical run whose results are reported, under `runs/<source>/<date>/` (`RECORD=<dir>` in `scripts/historical_workflow.sh` writes it with `scripts/save_run.py`): reports, metrics, verdicts, resolved configs, figures and bundle/snapshot manifests, with a README giving its provenance. Keep raw vendor responses, published bundles and large ledgers out of Git; they are vendor data or are rebuilt exactly from the snapshot.
- Confirmation-use ledgers are the exception: commit each market's ledger under `ledgers/` (for example `ledgers/yahoo-test.jsonl`) so every contributor sees which periods were already inspected or used for confirmation. Append entries only through `invest-mine`; never edit or delete earlier lines. Tests and CI must point `LEDGER` or `--ledger` at a temporary copy.
- Scheduled jobs (for example nightly data refreshes or prospective paper-trading evaluations) run as separate workflows with their own secrets and must never push to `main`. They publish new immutable bundles or reports and fail loudly on validation errors.

## Adding or changing CI

- Change the workflow in a focused PR that explains what the new check catches.
- Prove a new check works by showing it fail on a deliberately broken commit or a test case, then pass.
- Keep job names stable once they are required in branch protection; renaming a required job silently removes protection.
- Update this document, the README, and the Python guidelines in the same change.
