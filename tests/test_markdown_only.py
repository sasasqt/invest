"""Only a pull request whose every change is Markdown leaves out CI's long test suites."""

import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/markdown_only.py"
_spec = importlib.util.spec_from_file_location("markdown_only", SCRIPT)
assert _spec and _spec.loader
markdown_only = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(markdown_only)


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)


def _commit(repo: Path, files: dict[str, str | None]) -> None:
    """Commit new contents, or the removal of a file whose content is None."""
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "change")


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A repository whose main moved on after the pull request branched off."""
    repo = tmp_path_factory.mktemp("template") / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, {"README.md": "# Readme\n", "tool.py": "x = 1\n", "docs/guide.md": "# Guide\n"})
    _git(repo, "branch", "topic")
    _commit(repo, {"other.py": "y = 2\n"})  # main's own change is not the pull request's
    _git(repo, "switch", "-q", "topic")
    return repo


@pytest.fixture
def base(template: Path, tmp_path: Path) -> Path:
    """This test's own copy of the template."""
    return Path(shutil.copytree(template, tmp_path / "repo"))


def _merge(repo: Path) -> None:
    """Check out the pull request's merge commit as GitHub builds it: base first, then head."""
    _git(repo, "switch", "-q", "--detach", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"README.md": "# New\n"}, True),
        ({"README.md": "# New\n", "docs/guide.md": None}, True),
        ({"docs/Übersicht.md": "# Ü\n", "docs/指南.md": "# 指南\n"}, True),  # git quotes these
        ({"docs/two words.md": "# Two\n"}, True),
        ({"tool.py": "x = 2\n"}, False),
        ({"README.md": "# New\n", "tool.py": "x = 2\n"}, False),
        ({"README.md": "# New\n", "über.py": "z = 3\n"}, False),
        ({"tool.py": None, "tool.md": "x = 1\n"}, False),  # a rename counts its old name too
        ({"docs/guide.md": None, "docs/guide.py": "# Guide\n"}, False),
        ({"notes.md.py": "x = 1\n"}, False),
        ({"readme_md": "text\n"}, False),
        ({"page.md/tool.py": "x = 1\n"}, False),
        ({"page.markdown": "# Page\n"}, False),
        ({".github/workflows/ci.yml": "name: CI\n"}, False),
        ({}, False),  # no change at all proves nothing
    ],
)
def test_only_changes_to_md_files_count(
    base: Path, files: dict[str, str | None], expected: bool
) -> None:
    _commit(base, files)
    _merge(base)
    assert markdown_only.markdown_only(base, "pull_request", "main") is expected


def test_every_commit_of_the_pull_request_counts(base: Path) -> None:
    _commit(base, {"tool.py": "x = 2\n"})
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    assert markdown_only.markdown_only(base, "pull_request", "main") is False


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", ""])
def test_other_events_run_everything(base: Path, event: str) -> None:
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    assert markdown_only.markdown_only(base, event, "main") is False


@pytest.mark.parametrize("target", ["topic-a", "main-2", "release/main", ""])
def test_a_pull_request_into_another_branch_runs_everything(base: Path, target: str) -> None:
    """It can be moved to main later, with that branch's code and without a new run."""
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    assert markdown_only.markdown_only(base, "pull_request", target) is False


def test_a_submodule_change_counts_even_if_gitmodules_ignores_it(base: Path) -> None:
    def link(commit: str) -> None:
        _git(base, "update-index", "--add", "--cacheinfo", f"160000,{commit * 40},vendor")
        _git(base, "add", "README.md", ".gitmodules")
        _git(base, "commit", "-q", "-m", "submodule")

    _git(base, "switch", "-q", "main")
    settings = '[submodule "vendor"]\n\tpath = vendor\n\turl = ../vendor\n\tignore = all\n'
    (base / ".gitmodules").write_text(settings, encoding="utf-8", newline="\n")
    link("a")
    _git(base, "switch", "-q", "-C", "topic")
    (base / "README.md").write_text("# New\n", encoding="utf-8", newline="\n")
    link("b")
    _merge(base)
    assert markdown_only.markdown_only(base, "pull_request", "main") is False


def test_a_checkout_other_than_the_merge_commit_runs_everything(base: Path, tmp_path: Path) -> None:
    """The head commit alone, or a depth-1 clone, does not show what the base lacks."""
    _commit(base, {"tool.py": "x = 2\n"})
    _commit(base, {"README.md": "# New\n"})
    assert markdown_only.markdown_only(base, "pull_request", "main") is False
    _merge(base)
    for depth in (1, 2):
        clone = tmp_path / f"depth-{depth}"
        _git(tmp_path, "clone", "-q", f"--depth={depth}", base.as_uri(), str(clone))
        assert markdown_only.markdown_only(clone, "pull_request", "main") is False


def test_the_depth_2_clone_of_ci_is_enough(base: Path, tmp_path: Path) -> None:
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    _git(tmp_path, "clone", "-q", "--depth=2", base.as_uri(), str(tmp_path / "clone"))
    assert markdown_only.markdown_only(tmp_path / "clone", "pull_request", "main") is True


def test_a_failed_comparison_raises_instead_of_answering(base: Path) -> None:
    """The commits are there but the base's file list is not, so only the comparison fails."""
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    tree = subprocess.run(
        ["git", "rev-parse", "HEAD^1^{tree}"], cwd=base, check=True, capture_output=True, text=True
    ).stdout.strip()
    missing = base / ".git/objects" / tree[:2] / tree[2:]
    missing.chmod(0o644)  # Windows does not delete a read-only file
    missing.unlink()
    with pytest.raises(subprocess.CalledProcessError):
        markdown_only.markdown_only(base, "pull_request", "main")


def _run(repo: Path, output: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, capture_output=True).returncode


@pytest.mark.parametrize(("name", "answer"), [("README.md", "true"), ("tool.py", "false")])
def test_the_script_appends_one_line_to_the_step_output(
    base: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, answer: str
) -> None:
    _commit(base, {name: "changed\n"})
    _merge(base)
    output = tmp_path / "output"
    output.write_bytes(b"earlier=1\n")
    assert _run(base, output, monkeypatch) == 0
    assert output.read_bytes() == f"earlier=1\nmarkdown_only={answer}\n".encode()  # LF on Windows


def test_the_script_fails_without_an_answer_when_git_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))  # no repository above
    output = tmp_path / "output"
    assert _run(tmp_path, output, monkeypatch) != 0
    assert not output.exists()


def _steps(workflow: str) -> dict[str, list[list[str]]]:
    """The steps of each job in ci.yml, each step as its lines without indentation."""
    jobs: dict[str, list[list[str]]] = {}
    job: list[list[str]] = []
    for line in workflow.split("\njobs:\n")[1].splitlines():
        if re.fullmatch(r"  [\w-]+:", line):
            job = jobs.setdefault(line.strip(" :"), [])
        elif line.startswith("      - "):
            job.append([line.strip()])
        elif line.startswith("        ") and job:
            job[-1].append(line.strip())
        elif line.startswith("    ") and not line.startswith("     "):  # a key of the job
            assert not re.match(r"['\"]?(if|needs)\b", line.strip()), f"{line} can skip a job"
    return jobs


def test_ci_reports_exactly_the_checks_that_main_requires() -> None:
    """The ruleset on main names each required check: the job, with its matrix value if it has
    one, such as `checks (3.13)`. One that no longer reports would block every merge, so a job
    or matrix value changes here only together with the ruleset."""
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    jobs = re.split(r"^  ([\w-]+):\n", workflow.split("\njobs:\n")[1], flags=re.M)[1:]
    strategies: dict[str, list[str]] = {}
    for job, text in zip(jobs[::2], jobs[1::2], strict=True):
        assert not re.search(r"^    ['\"]?name\b", text, re.M), f"{job} reports another name"
        block = re.search(r"^    strategy:\n((?:      .*\n)+)", text, re.M)
        strategies[job] = [line.strip() for line in block[1].splitlines()] if block else []
    pythons = ["fail-fast: false", "matrix:", 'python: ["3.11", "3.13"]']
    components = ["data-pipeline/data-preparation", "data-mining-framework", "strategy-evaluation"]
    assert strategies == {
        "checks": pythons,
        "tests-windows": pythons,
        "wheels": [],
        "independent-install": [
            "fail-fast: false",
            "matrix:",
            "component:",
            *(f"- {component}" for component in components),
        ],
    }
    assert workflow.count("python-version: ${{ matrix.python }}\n") == 2


def test_ci_skips_exactly_the_long_test_steps_and_never_a_job() -> None:
    """A skipped matrix job never reports its per-version checks. A condition on the wrong step
    would leave tests out of other pull requests, and a misspelled name would leave the kept
    tests out of Markdown-only ones. So this lists every conditional step of ci.yml in full,
    and the two events that start it."""
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "\non:\n  push:\n    branches: [main]\n  pull_request:\n\npermissions:\n" in workflow
    assert "continue-on-error" not in workflow  # it would report a failed test as success
    jobs = _steps(workflow)
    for steps in jobs.values():
        assert steps[0][-1].startswith("fetch-depth: 2 ")
        assert steps[2] == [
            "- id: scope",
            "run: uv run --no-project python scripts/markdown_only.py",
        ]
    left_out = "if: steps.scope.outputs.markdown_only != 'true'"
    kept = [
        "- name: Repository tests, which also read the Markdown docs",
        "if: steps.scope.outputs.markdown_only == 'true'",
        "run: uv run pytest tests --ignore=tests/test_pipeline.py",
    ]
    packages = "--cov=invest_data --cov=invest_mining --cov=invest_evaluation"
    component_tests = "/tmp/venv/bin/python -m pytest -p no:cacheprovider"
    conditional = {
        job: [step for step in steps if any(re.match(r"(- )?['\"]?if\b", s) for s in step)]
        for job, steps in jobs.items()
    }
    assert conditional == {
        "checks": [
            [f"- run: uv run pytest {packages} --cov-branch --cov-report=term-missing", left_out],
            ["- run: uv run coverage json -q -o coverage.json", left_out],
            ["- run: uv run python scripts/check_coverage_floors.py coverage.json", left_out],
            kept,
        ],
        "tests-windows": [["- run: uv run pytest", left_out], kept],
        "wheels": [
            [
                "- name: Component and end-to-end tests against the installed wheels",
                left_out,
                "working-directory: ${{ runner.temp }}",
                "run: |",
                '"$RUNNER_TEMP/venv/bin/python" -m pytest -p no:cacheprovider '
                '--rootdir "$GITHUB_WORKSPACE" \\',
                '"$GITHUB_WORKSPACE/data-pipeline/data-preparation/tests" \\',
                '"$GITHUB_WORKSPACE/data-mining-framework/tests" \\',
                '"$GITHUB_WORKSPACE/strategy-evaluation/tests" \\',
                '"$GITHUB_WORKSPACE/tests/test_pipeline.py"',
            ]
        ],
        "independent-install": [
            [
                "- name: Mining must not be importable from evaluation",
                "if: matrix.component == 'strategy-evaluation'",
                'run: /tmp/venv/bin/python -c "import importlib.util, sys; '
                "sys.exit(importlib.util.find_spec('invest_mining') is not None)\"",
            ],
            [f"- run: {component_tests} ${{{{ matrix.component }}}}/tests", left_out],
        ],
    }


def test_tests_left_out_on_markdown_only_changes_do_not_read_the_docs() -> None:
    """A Markdown-only pull request runs tests/ without test_pipeline.py, so a test that reads
    one of the repository's Markdown files belongs there. Component tests may not look for the
    repository at all; test_pipeline.py may, but not for a .md file. This finds the usual
    spellings, a path built from ROOT or __file__, not every possible one."""
    components = [*ROOT.glob("*/tests/*.py"), *ROOT.glob("*/*/tests/*.py")]
    assert len({path.parent for path in components}) == 3
    found = [path.name for path in components if "__file__" in path.read_text(encoding="utf-8")]
    assert found == []
    pipeline = (ROOT / "tests/test_pipeline.py").read_text(encoding="utf-8")
    assert re.findall(r"(?:\bROOT\b|__file__).*\.md\b", pipeline) == []
