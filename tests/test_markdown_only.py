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
    assert markdown_only.markdown_only(base, "pull_request") is expected


def test_every_commit_of_the_pull_request_counts(base: Path) -> None:
    _commit(base, {"tool.py": "x = 2\n"})
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    assert markdown_only.markdown_only(base, "pull_request") is False


@pytest.mark.parametrize("event", ["push", "workflow_dispatch", ""])
def test_other_events_run_everything(base: Path, event: str) -> None:
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    assert markdown_only.markdown_only(base, event) is False


def test_a_checkout_other_than_the_merge_commit_runs_everything(base: Path, tmp_path: Path) -> None:
    """The head commit alone, or a depth-1 clone, does not show what the base lacks."""
    _commit(base, {"tool.py": "x = 2\n"})
    _commit(base, {"README.md": "# New\n"})
    assert markdown_only.markdown_only(base, "pull_request") is False
    _merge(base)
    for depth in (1, 2):
        clone = tmp_path / f"depth-{depth}"
        _git(tmp_path, "clone", "-q", f"--depth={depth}", base.as_uri(), str(clone))
        assert markdown_only.markdown_only(clone, "pull_request") is False


def test_the_depth_2_clone_of_ci_is_enough(base: Path, tmp_path: Path) -> None:
    _commit(base, {"README.md": "# New\n"})
    _merge(base)
    _git(tmp_path, "clone", "-q", "--depth=2", base.as_uri(), str(tmp_path / "clone"))
    assert markdown_only.markdown_only(tmp_path / "clone", "pull_request") is True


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
        markdown_only.markdown_only(base, "pull_request")


def _run(repo: Path, output: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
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


def test_every_ci_job_reports_and_only_test_steps_depend_on_the_answer() -> None:
    """A skipped matrix job never reports its per-version check, and a misspelled condition
    would skip a step on every pull request, so ci.yml may hold only these conditions."""
    lines = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8").splitlines()
    jobs = [line for line in lines if re.fullmatch(r"  [\w-]+:", line)]
    jobs = jobs[jobs.index("  checks:") :]
    for needed in (
        "          fetch-depth: 2 # the merge commit and its parents, for markdown_only.py",
        "      - id: scope",
        "        run: uv run --no-project python scripts/markdown_only.py",
    ):
        assert lines.count(needed) == len(jobs) == 4
    conditions = [line for line in lines if re.match(r"\s*(- )?['\"]?if['\"]?\s*:", line)]
    step = "        if: "
    assert sorted(conditions) == sorted(
        [f"{step}steps.scope.outputs.markdown_only != 'true'"] * 6
        + [f"{step}steps.scope.outputs.markdown_only == 'true'"] * 2
        + [f"{step}matrix.component == 'strategy-evaluation'"]
    )


def test_tests_left_out_on_markdown_only_changes_do_not_read_the_docs() -> None:
    """A Markdown-only pull request runs tests/ without test_pipeline.py, so a test that reads
    one of the repository's Markdown files belongs there. This finds the usual spelling, a
    path built from ROOT or parents[...], not every possible one."""
    left_out = [*ROOT.glob("*/tests/*.py"), *ROOT.glob("*/*/tests/*.py")]
    left_out.append(ROOT / "tests/test_pipeline.py")
    assert len({path.parent for path in left_out}) == 4
    reads_docs = re.compile(r"(\bROOT\b|\bparents\[\d\]).*\.md\b")
    found = [path.name for path in left_out if reads_docs.search(path.read_text(encoding="utf-8"))]
    assert found == []
