"""Rule 31 helper (repo audit 2026-11-29): build the coverage-credit lists $W/s8/credit/<lens>.<status>.txt
from the tracked-file list and this run's reading record (s6/reading_notes.md, s2-s5 drivers, the bug hunt's
and docs audit's newest reports). Every selection rule is written here, not worked out by hand.
Usage: python3 -I make_credit_lists.py <ls_files.txt> <credit dir> <main worktree>"""
import fnmatch
import subprocess
import sys
from pathlib import Path

ls_p, out, main = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
tracked = [l.strip() for l in ls_p.read_text(encoding="utf-8").splitlines() if l.strip()]
out.mkdir(parents=True, exist_ok=True)
T = set(tracked)


def pick(patterns):
    return sorted(p for p in tracked if any(fnmatch.fnmatch(p, pat) for pat in patterns))


def must(paths):
    missing = [p for p in paths if p not in T]
    assert not missing, missing
    return sorted(set(paths))


lists = {}
# s2 config checks and workflow reads (uv lock --check, pyproject consistency, CI pins, permissions, triggers)
lists["config.checked_automatically"] = pick(["*.toml", "uv.lock", ".github/workflows/*.yml", ".gitignore", "*/examples/*.json", "*.cfg", "*.ini", ".pre-commit-config.yaml", "*/py.typed"])
lists["ci-parity.checked_automatically"] = must([".github/workflows/ci.yml"])
# s3 full suite (3.11 and 3.13, branch coverage) and mypy over tests/type_checks
lists["tests-run.checked_automatically"] = pick(["*/src/*.py", "*/tests/*.py", "tests/*.py", "tests/*/*.py"])
# s6 test-quality slice read in full
lists["test-quality.reviewed"] = must([
    "tests/type_checks/check_closed_sets.py", "data-mining-framework/tests/conftest.py", "data-mining-framework/tests/test_cli.py",
    "data-mining-framework/tests/test_coverage_mining.py", "data-mining-framework/tests/test_diagnostics.py",
    "strategy-evaluation/tests/conftest.py", "data-pipeline/data-preparation/tests/test_coverage_data_cli.py",
    "data-pipeline/data-preparation/tests/test_coverage_sources_and_pit.py"])
# s6 exploration draw and whole-file reads (reading_notes.md)
lists["deep-read.reviewed"] = must([
    "audits/gpt/runner/output_collection.py", ".github/workflows/ci.yml", ".github/workflows/audit-runtime.yml", ".gitignore",
    "pyproject.toml", "scripts/sp100_members.txt", "data-mining-framework/pyproject.toml", "strategy-evaluation/pyproject.toml",
    "data-pipeline/data-preparation/pyproject.toml", "scripts/synthetic_workflow.sh",
    "data-mining-framework/src/invest_mining/_typing.py", "data-pipeline/data-preparation/src/invest_data/_typing.py"])
# s6 exploitation reading (regions) plus the #59 diff read in full (every file it touched, diff hunks only)
regions = ["strategy-evaluation/src/invest_evaluation/engine.py", "data-mining-framework/src/invest_mining/search.py",
           "data-pipeline/data-preparation/src/invest_data/bundle.py", "data-pipeline/data-preparation/src/invest_data/schemas.py",
           "data-mining-framework/src/invest_mining/ledger.py", "data-mining-framework/src/invest_mining/cli.py",
           "strategy-evaluation/src/invest_evaluation/cli.py", "strategy-evaluation/src/invest_evaluation/validation.py",
           "strategy-evaluation/src/invest_evaluation/config.py", "strategy-evaluation/src/invest_evaluation/reporting.py",
           "docs/DATA_CONTRACT.md", "CI_CD_GUIDELINES.md", "README.md", "audits/gpt/runner/runner_workload.py"]
diff59 = subprocess.run(["git", "-C", main, "diff", "--name-only", "eb64ad8", "c6c7191"], capture_output=True, text=True, check=True).stdout.split()
lists["deep-read.partially_reviewed"] = sorted((set(must(regions)) | set(must(diff59))) - set(lists["deep-read.reviewed"]) - set(lists["test-quality.reviewed"]))
# s4 replay of the committed record (compared file by file) and s2/s5 workflow and benchmark scripts
lists["saved-results.reviewed"] = pick(["runs/yahoo-test/2026-10-07/*", "ledgers/*"])
lists["workflow.reviewed"] = must(["scripts/historical_workflow.sh", "scripts/synthetic_workflow.sh", "strategy-evaluation/examples/quantile_long_short.json"])
lists["benchmark.reviewed"] = must(["scripts/historical_workflow.sh", "scripts/synthetic_workflow.sh"])
# bug hunt deep passes since the last audit: 2026-11-23 data-mining-framework/, 2026-11-24 strategy-evaluation/,
# 2026-11-25 scripts/, the root tests/ and the docs (read as root *.md and docs/**/*.md); 11-26 and 11-27 not run
lists["bug-hunt-deep-pass.partially_reviewed"] = pick(["data-mining-framework/*", "strategy-evaluation/*", "scripts/*", "tests/*", "*.md"])
lists["bug-hunt-deep-pass.partially_reviewed"] = sorted(p for p in lists["bug-hunt-deep-pass.partially_reviewed"] if not p.endswith(".md") or "/" not in p or p.startswith("docs/"))
# docs audit 2026-11-28: named docs read; link check over all Markdown
named = ["README.md", "TODO.md", "ROADMAP.md", "GIT_GUIDELINES.md", "docs/CLAUDE_WORKFLOW.md", "docs/ARCHITECTURE.md", "docs/GPT_OPENAI_ROUTINES.md",
         "data-pipeline/data-preparation/README.md", "data-mining-framework/README.md", "strategy-evaluation/README.md", ".github/workflows/ci.yml"]
lists["docs-audit.partially_reviewed"] = must(named)
lists["docs-audit.checked_automatically"] = sorted(set(pick(["*.md"])) - set(named))
# s7 mirror-on-main comparison
lists["cross-check.checked_automatically"] = pick(["docs/audits/claude/*"])
for name, paths in lists.items():
    (out / f"{name}.txt").write_text("\n".join(paths) + "\n", encoding="utf-8")
    print(f"{name:40} {len(paths):4}")
