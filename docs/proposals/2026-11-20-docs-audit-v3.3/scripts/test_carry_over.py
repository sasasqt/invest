"""Tests for carry_over.py (docs-audit skill v3.3, step 3b's backlog).

Run: pytest -p no:cacheprovider test_carry_over.py (conftest.py sets CONTRACT_CHECKS=1).
Every test builds throwaway git repositories under pytest's tmp_path and runs the script
in-process, so coverage sees it.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import carry_over as co
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
    "HOME": "/nonexistent",
}
NAME = "`bundle.py`"


def sh(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, env=ENV, text=True
    ).stdout


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        sh(root, "init", "-q", "-b", "main")

    def write(self, files: dict[str, list[str] | None], crlf: bool = False) -> str:
        for path, lines in files.items():
            p = self.root / path
            if lines is None:
                if p.exists():
                    sh(self.root, "rm", "-q", path)
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            nl = "\r\n" if crlf else "\n"
            p.write_bytes((nl.join(lines) + nl).encode())
        sh(self.root, "add", "-A")
        sh(self.root, "commit", "-q", "--allow-empty", "-m", "c")
        return sh(self.root, "rev-parse", "HEAD").strip()

    def mv(self, old: str, new: str) -> None:
        (self.root / new).parent.mkdir(parents=True, exist_ok=True)
        sh(self.root, "mv", old, new)


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = co.main(argv)
    return code, out.getvalue(), err.getvalue()


def record(
    repo: Repo, commit: str, locs: list[str], name: str = NAME, search: str | None = None
) -> list[dict[str, object]]:
    argv = [
        "record",
        "--repo",
        str(repo.root),
        "--commit",
        commit,
        f"--name={name}",
        *([] if search is None else [f"--search={search}"]),
        "--",
        *locs,
    ]
    code, out, err = run(argv)
    assert code == 0, err
    recs: list[dict[str, object]] = json.loads(out)
    return recs


def map_(
    repo: Repo, recs: list[object], tmp: Path, target: str = "HEAD"
) -> tuple[int, dict[str, object]]:
    f = tmp / "backlog.json"
    f.write_text(json.dumps(recs))
    code, out, err = run(["map", "--repo", str(repo.root), "--target", target, "--backlog", str(f)])
    assert code in (0, 1), err
    res: dict[str, object] = json.loads(out)
    return code, res


def locs(res: dict[str, object], i: int = 0) -> list[tuple[str, int]]:
    items = res["items"]
    assert isinstance(items, list)
    return [(loc["path"], loc["line"]) for loc in items[i]["locations"]]


def status(res: dict[str, object], i: int = 0) -> str:
    items = res["items"]
    assert isinstance(items, list)
    s: str = items[i]["status"]
    return s


PAD = [f"pad {i}" for i in range(1, 30)]
A, B = "A uses `bundle.py` here", "B uses `bundle.py` there"
BASE = [*PAD, A, B, "end"]


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path / "r")


# --- hand-picked cases -------------------------------------------------------------------------


def test_unchanged_maps_to_same_line(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    code, res = map_(repo, record(repo, c, ["R.md:31"]), tmp_path)
    assert code == 0 and status(res) == "mapped" and locs(res) == [("R.md", 31)]


def test_line_added_above_two_hits(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_identical_lines_shift_maps_exactly(repo: Repo, tmp_path: Path) -> None:
    same = [*PAD, "| `bundle.py` |", "| `bundle.py` |", "end"]
    c = repo.write({"R.md": same})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *same]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def visit(
    repo: Repo, tmp: Path, backlog: list[object], cap: int = 20
) -> tuple[list[tuple[str, int]], list[object]]:
    """One audit run for one name: read check_order up to the cap; record the rest again."""
    _, res = map_(repo, backlog, tmp)
    order = res["check_order"]
    assert isinstance(order, list)
    read = [(o["path"], o["line"]) for o in order[:cap]]
    left = [f"{o['path']}:{o['line']}" for o in order[cap:]]
    head = sh(repo.root, "rev-parse", "HEAD").strip()
    return read, (record(repo, head, left) if left else [])


@pytest.mark.parametrize("n", [21, 45])
def test_identical_passages_backlog_drains(repo: Repo, tmp_path: Path, n: int) -> None:
    """ChatGPT 2026-11-28: n identical passages; the first run reads 20; with no change, the next
    runs read the rest, each passage once."""
    lines = ["| `bundle.py` |"] * n
    c = repo.write({"README.md": lines})
    backlog: list[object] = list(record(repo, c, [f"README.md:{i}" for i in range(21, n + 1)]))
    seen = {("README.md", i) for i in range(1, 21)}
    for _ in range(3):
        if not backlog:
            break
        read, backlog = visit(repo, tmp_path, backlog)
        assert read and not (set(read) & seen), "a visit re-read a passage already checked"
        seen |= set(read)
    assert seen == {("README.md", i) for i in range(1, n + 1)} and backlog == []


def test_check_order_names_each_entry_and_dedups_per_name(repo: Repo, tmp_path: Path) -> None:
    both = "uses `invest_data/bundle.py` here"
    c = repo.write({"R.md": [*PAD, both, B]})
    recs = record(repo, c, ["R.md:30"], name="`invest_data/bundle.py`") + record(
        repo, c, ["R.md:30"], name="bundle.py"
    )
    recs += record(repo, c, ["R.md:30"], name="bundle.py")  # listed twice by mistake
    _, res = map_(repo, recs, tmp_path)
    order = res["check_order"]
    assert isinstance(order, list)
    assert [(o["name"], o["line"]) for o in order] == [
        ("`invest_data/bundle.py`", 30),
        ("bundle.py", 30),
    ]


def test_unread_line_edited_is_a_candidate(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *PAD, A, "B now uses `bundle.py` too", "end"]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed" and ("R.md", 32) in locs(res) and ("R.md", 31) not in locs(res)


def test_shared_start_unread_edited(repo: Repo, tmp_path: Path) -> None:
    l83 = (
        "  --config strategy-evaluation/examples/quantile_long_short.json --out artifacts/eval/best"
    )
    l88 = l83.replace("eval/best", "eval/quantiles")
    c = repo.write({"README.md": ["x"] * 82 + [l83] + ["x"] * 4 + [l88]})
    recs = record(repo, c, ["README.md:88"], name="--config")
    repo.write(
        {
            "README.md": ["new"]
            + ["x"] * 82
            + [l83]
            + ["x"] * 4
            + [l88.replace("quantile_long_short", "deciles")]
        }
    )
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed" and locs(res) == [("README.md", 89)]


def test_moved_and_rewritten_while_checked_stays(repo: Repo, tmp_path: Path) -> None:
    """ChatGPT 2026-11-27."""
    c = repo.write({"R.md": BASE, "S.md": ["intro"] * 5})
    recs = record(repo, c, ["R.md:31"])
    repo.write(
        {"R.md": [*PAD, A, "end"], "S.md": ["intro"] * 5 + ["B, rewritten, still uses `bundle.py`"]}
    )
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed" and locs(res) == [("S.md", 6)]


def test_rename_unchanged_and_rename_with_edit_elsewhere(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.mv("R.md", "docs/R2.md")
    repo.write({"docs/R2.md": ["new 1", "new 2", *BASE]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("docs/R2.md", 33)]


def test_rename_and_rewrite_dissimilar(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": None, "docs/R2.md": ["totally new"] * 40 + [B]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed" and locs(res) == [("docs/R2.md", 41)]


def test_removed_hit_and_deleted_file_close(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "Q.md": [B]})
    recs = record(repo, c, ["R.md:31"]) + record(repo, c, ["Q.md:1"])
    repo.write({"R.md": [*PAD, A, "end"], "Q.md": None})
    _, res = map_(repo, recs, tmp_path)
    assert status(res, 0) == "closed" and status(res, 1) == "closed"


def test_moved_into_excluded_path_closes(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": [*PAD, A, "end"], "docs/audits/R.md": [B]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "closed"


def test_crlf_conversion_and_whitespace(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "W.md": [*PAD, B]})
    recs = record(repo, c, ["R.md:31"]) + record(repo, c, ["W.md:30"])
    repo.write({"R.md": BASE}, crlf=True)
    repo.write({"W.md": [*PAD, "  " + B + "  "]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res, 0) == "changed" and ("R.md", 31) in locs(res, 0)
    # every added hit since the saved commit is a candidate, in any file: R.md's converted lines too
    assert (
        status(res, 1) == "changed"
        and ("W.md", 30) in locs(res, 1)
        and ("W.md", 29) not in locs(res, 1)
    )


def test_crlf_file_unchanged_maps(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE}, crlf=True)
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]}, crlf=True)
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_merge_commit_target(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "S.md": ["s"]})
    recs = record(repo, c, ["R.md:31"])
    sh(repo.root, "checkout", "-q", "-b", "side")
    repo.write({"S.md": ["s", "t"]})
    sh(repo.root, "checkout", "-q", "main")
    repo.write({"R.md": ["new", *BASE]})
    subprocess.run(
        ["git", "-C", str(repo.root), "merge", "-q", "--no-ff", "-m", "m", "side"],
        check=True,
        env=ENV,
        capture_output=True,
    )
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_todo_prefix_record(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"README.md": ["Done: REVIEW-12 to REVIEW-17.", "x"]})
    recs = record(repo, c, ["README.md:1"], name="REVIEW-15", search="REVIEW-")
    repo.write({"README.md": ["new", "Done: REVIEW-12 to REVIEW-17.", "x"]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("README.md", 2)]


def test_path_with_spaces_and_unicode(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"docs/a b ü.md": BASE})
    recs = record(repo, c, ["docs/a b ü.md:31"])
    repo.write({"docs/a b ü.md": ["new", *BASE]})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("docs/a b ü.md", 32)]


def test_resync_cases(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    good = record(repo, c, ["R.md:31"])[0]
    sh(repo.root, "checkout", "-q", "-b", "side")
    side = repo.write({"S.md": ["s"]})
    sh(repo.root, "checkout", "-q", "main")
    repo.write({"R.md": ["new", *BASE]})
    recs: list[object] = [
        {**good, "commit": "0" * 40},  # not in the clone
        {**good, "commit": side},  # not an ancestor
        {**good, "text": "something else"},  # does not match its commit
        {**good, "line": 99},  # beyond the file
        {**good, "path": "Nope.md"},  # not at the commit
        {**good, "line": 1},  # line does not contain the search text
    ]
    code, res = map_(repo, recs, tmp_path)
    assert code == 0 and [status(res, i) for i in range(6)] == ["resync"] * 6


def test_bad_records_are_errors_and_others_still_map(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    good = record(repo, c, ["R.md:31"])[0]
    bad: list[object] = [
        "x",
        {**good, "line": 0},
        {**good, "line": True},
        {**good, "path": "/etc/passwd"},
        {**good, "path": "a/../b"},
        {**good, "commit": "zz"},
        {k: v for k, v in good.items() if k != "name"},
        {**good, "name": ""},
        {**good, "text": 5},
        good,
    ]
    code, res = map_(repo, bad, tmp_path)
    assert (
        code == 1
        and [status(res, i) for i in range(9)] == ["error"] * 9
        and status(res, 9) == "mapped"
    )


def test_git_error_for_one_record_is_error(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    real = co.git

    def flaky(r: str, *args: str) -> str:
        if args and args[0] == "diff" and "--name-status" in args:
            raise co.GitError("simulated failure")
        return real(r, *args)

    monkeypatch.setattr(co, "git", flaky)
    code, res = map_(repo, recs, tmp_path)
    assert code == 1 and status(res) == "error"


def test_report_input_modes(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    rep = tmp_path / "report.md"
    rep.write_text(
        "# Report\n\n## Health\n- x\n\n```json 3b-backlog\n" + json.dumps(recs) + "\n```\n"
    )
    code, out, _ = run(["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)])
    assert code == 0 and json.loads(out)["items"][0]["status"] == "mapped"
    rep.write_text("# Report without a backlog block\n")
    code, out, _ = run(["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)])
    assert code == 0 and json.loads(out) == {
        "target": sh(repo.root, "rev-parse", "HEAD").strip(),
        "items": [],
        "check_order": [],
    }


@pytest.mark.parametrize(
    "content,is_report",
    [
        ("```json 3b-backlog\n[]\n```\n```json 3b-backlog\n[]\n```\n", True),
        ("```json 3b-backlog\n[oops\n```\n", True),
        ("{}", False),
        ("[", False),
    ],
)
def test_unusable_input_exits_2(repo: Repo, tmp_path: Path, content: str, is_report: bool) -> None:
    repo.write({"R.md": BASE})
    f = tmp_path / "in.txt"
    f.write_text(content)
    code, out, err = run(
        [
            "map",
            "--repo",
            str(repo.root),
            "--target",
            "HEAD",
            "--report" if is_report else "--backlog",
            str(f),
        ]
    )
    assert code == 2 and out == "" and err


def test_unusable_repo_target_or_file_exits_2(repo: Repo, tmp_path: Path) -> None:
    repo.write({"R.md": BASE})
    f = tmp_path / "b.json"
    f.write_text("[]")
    for argv in (
        ["map", "--repo", str(tmp_path / "none"), "--target", "HEAD", "--backlog", str(f)],
        ["map", "--repo", str(repo.root), "--target", "nosuchref", "--backlog", str(f)],
        [
            "map",
            "--repo",
            str(repo.root),
            "--target",
            "HEAD",
            "--backlog",
            str(tmp_path / "missing.json"),
        ],
    ):
        code, out, err = run(argv)
        assert code == 2 and out == "" and err, argv
    (tmp_path / "latin1.json").write_bytes(b'["\xe9"]')
    code, out, _ = run(
        [
            "map",
            "--repo",
            str(repo.root),
            "--target",
            "HEAD",
            "--backlog",
            str(tmp_path / "latin1.json"),
        ]
    )
    assert code == 2 and out == ""


def test_record_subcommand_checks(repo: Repo, tmp_path: Path) -> None:
    long = "L " + "x" * 100 + " `bundle.py`"
    c = repo.write({"R.md": [*BASE, long]})
    rec = record(repo, c, ["R.md:33"])[0]
    assert rec["text"] == long[:80] and rec["commit"] == c and rec["search"] == NAME
    for bad in ("R.md", "R.md:0", "R.md:x", ":3", "R.md:1", "R.md:999", "Nope.md:1"):
        code, out, err = run(
            ["record", "--repo", str(repo.root), "--commit", c, f"--name={NAME}", "--", bad]
        )
        assert code == 2 and out == "" and err, bad


def test_parsers_reject_garbage() -> None:
    for t in ("", "x", "@@", "@@ -a +b @@"):
        assert co.HUNK.match(t) is None
    assert co.map_line(5, [(2, 0, 3, 2)]) == 7 and co.map_line(2, [(2, 0, 3, 2)]) == 2
    assert (
        co.map_line(5, [(3, 2, 3, 0)]) == 3
        and co.map_line(4, [(3, 2, 3, 0)]) is None
        and co.map_line(2, [(3, 2, 3, 0)]) == 2
    )
    assert co.map_line(5, [(5, 1, 5, 1)]) is None and co.map_line(6, [(5, 1, 5, 3)]) == 8


def test_no_trailing_newline_and_binary(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "Bin.md": BASE})
    (repo.root / "R.md").write_bytes(("new\n" + "\n".join(BASE)).encode())  # no final newline
    recs = record(repo, c, ["R.md:31"]) + record(repo, c, ["Bin.md:31"])
    (repo.root / "Bin.md").write_bytes(b"\0" + "\n".join(BASE).encode())
    repo.write({})
    _, res = map_(repo, recs, tmp_path)
    assert status(res, 0) == "mapped" and locs(res, 0) == [("R.md", 32)]
    assert status(res, 1) == "closed"  # a file git calls binary is not a passage any more


def test_hostile_git_config_is_ignored(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "S.md": ["s"]})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": [*PAD, A, "B rewritten `bundle.py`", "end"]})
    for k, v in (
        ("grep.column", "true"),
        ("color.ui", "always"),
        ("color.grep", "always"),
        ("color.diff", "always"),
        ("diff.relative", "true"),
        ("diff.noprefix", "true"),
        ("grep.fullName", "true"),
    ):
        sh(repo.root, "config", k, v)
    code, res = map_(repo, recs, tmp_path)
    assert (
        code == 0
        and status(res) == "changed"
        and locs(res) == [("R.md", 31)]
        and res["items"][0]["locations"][0]["text"] == "B rewritten `bundle.py`"
    )  # type: ignore[index]


def test_contract_mode_does_not_change_output(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE, "Q.md": [B]})
    recs = record(repo, c, ["R.md:30", "R.md:31"]) + record(repo, c, ["Q.md:1"]) + ["bad"]
    repo.write({"R.md": ["new", *PAD, A, "B2 `bundle.py`", "end"], "Q.md": None})
    f = tmp_path / "b.json"
    f.write_text(json.dumps(recs))
    argv = ["map", "--repo", str(repo.root), "--target", "HEAD", "--backlog", str(f)]
    on = run(argv)
    monkeypatch.delenv("CONTRACT_CHECKS")
    off = run(argv)
    assert on == off and on[0] == 1


def test_git_process_failures(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write({"R.md": BASE})

    def boom(*a: object, **k: object) -> object:
        raise subprocess.TimeoutExpired("git", 1)

    monkeypatch.setattr(co.subprocess, "run", boom)
    with pytest.raises(co.GitError):
        co.git(str(repo.root), "status")
    assert co.git_ok(str(repo.root), "status") is False
    with pytest.raises(co.GitError):
        co.grep_hits(str(repo.root), "HEAD", "x", co.PATHSPEC)


@pytest.mark.parametrize("out", ["R100\0a\0", "X\0a\0", "M\0"])
def test_odd_name_status_is_git_error(monkeypatch: pytest.MonkeyPatch, out: str) -> None:
    monkeypatch.setattr(co, "git", lambda *a: out)
    with pytest.raises(co.GitError):
        co.name_status("r", "a", "b", co.PATHSPEC)


@pytest.mark.parametrize(
    "rc,out", [(0, b"garbage\n"), (0, b"HEAD:a\0x\0t\n"), (2, b""), (1, b"HEAD:a\x001\0t\n")]
)
def test_odd_grep_output_is_git_error(monkeypatch: pytest.MonkeyPatch, rc: int, out: bytes) -> None:
    monkeypatch.setattr(
        co.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], rc, out, b"")
    )
    with pytest.raises(co.GitError):
        co.grep_hits("r", "HEAD", "x", co.PATHSPEC)


def test_mapping_disagreement_is_error(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    monkeypatch.setattr(
        co, "map_line", lambda line, hs: line
    )  # a wrong mapping: ignores the inserted line
    code, res = map_(repo, recs, tmp_path)
    assert code == 1 and status(res) == "error" and "disagrees" in res["items"][0]["reason"]  # type: ignore[index]


# --- cases added after mutation testing (rule 20) --------------------------------------------


def test_map_line_several_hunks_above() -> None:
    assert co.map_line(10, [(2, 1, 2, 3), (5, 1, 7, 2)]) == 13
    assert co.map_line(10, [(1, 0, 2, 2), (5, 2, 7, 1)]) == 11


def test_last_line_without_final_newline(repo: Repo, tmp_path: Path) -> None:
    (repo.root / "R.md").write_bytes(b"a\nB `bundle.py`")
    c = repo.write({})
    recs = record(repo, c, ["R.md:2"])
    (repo.root / "R.md").write_bytes(b"new\na\nB `bundle.py`")
    repo.write({})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 3)]


def test_paired_rename_with_edit_and_entries_around_it(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"A.md": ["a"], "R.md": BASE, "zz.md": ["z"]})
    recs = record(repo, c, ["R.md:31"])
    repo.mv("R.md", "docs/R2.md")
    edited = [*PAD, A, "B edited, `bundle.py`", "end"]
    repo.write(
        {"A.md": ["a", "A2 `bundle.py`"], "docs/R2.md": edited, "zz.md": ["z", "Z2 `bundle.py`"]}
    )
    assert "R" in sh(repo.root, "diff", "--name-status", "-M", c, "HEAD")  # git pairs the rename
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed"
    # the replacing line first (its likeliest successor), then the rest in path order; the entry
    # after the rename (zz.md) is read too
    assert locs(res) == [("docs/R2.md", 31), ("A.md", 2), ("zz.md", 2)]


def test_rename_found_with_renames_off_in_config(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.mv("R.md", "docs/R2.md")
    repo.write({})
    sh(repo.root, "config", "diff.renames", "false")
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("docs/R2.md", 31)]


def test_target_older_than_checkout(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    t = repo.write({"R.md": ["new", *BASE]})
    repo.write({"R.md": ["new", "newer", *BASE]})
    repo.mv("R.md", "docs/R3.md")  # after the target: must not count
    repo.write({})
    _, res = map_(repo, recs, tmp_path, target=t)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_rename_into_excluded_path_closes(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.mv("R.md", "docs/audits/R.md")
    repo.write({})
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "closed"


def test_pathspec_option(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.mv("R.md", "docs/audits/R.md")
    repo.write({})
    f = tmp_path / "b.json"
    f.write_text(json.dumps(recs))
    argv = [
        "map",
        "--repo",
        str(repo.root),
        "--target",
        "HEAD",
        "--backlog",
        str(f),
        "--pathspec",
        "*.md",
    ]
    code, out, _ = run(argv)
    assert code == 0 and json.loads(out)["items"][0]["locations"][0]["path"] == "docs/audits/R.md"
    code, out, _ = run([*argv, "--pathspec", ":!docs/audits/"])
    assert code == 0 and json.loads(out)["items"][0]["status"] == "closed"


def test_typechange_to_symlink(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "S.md": ["s"]})
    recs = record(repo, c, ["R.md:31"])
    (repo.root / "R.md").unlink()
    (repo.root / "R.md").symlink_to("S.md")
    repo.write({})
    assert "T" in sh(repo.root, "diff", "--name-status", c, "HEAD")
    code, res = map_(repo, recs, tmp_path)
    assert code == 0 and status(res) == "closed"


def test_textconv_in_config_is_ignored(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    (repo.root / ".git" / "info").mkdir(exist_ok=True)
    (repo.root / ".git" / "info" / "attributes").write_text("*.md diff=up\n")
    sh(repo.root, "config", "diff.up.textconv", "sed 1,3d")
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_new_files_after_a_new_file_and_after_a_binary_file(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE, "Bin.md": ["b"], "W.md": ["w"]})
    recs = record(repo, c, ["R.md:31"])
    (repo.root / "Bin.md").write_bytes(b"\0bin `bundle.py`\n")
    repo.write(
        {
            "R.md": [*PAD, A, "end"],
            "a_new.md": ["x"],
            "b_new.md": ["B moved `bundle.py`"],
            "W.md": ["w", "W `bundle.py`"],
        }
    )
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "changed" and locs(res) == [("W.md", 2), ("b_new.md", 1)]


def test_check_order_mapped_before_changed_and_items_name_their_search(
    repo: Repo, tmp_path: Path
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"]) + record(repo, c, ["R.md:30"])
    for r in recs[1:]:
        del r["search"]  # the search text defaults to the name
    repo.write({"R.md": [*PAD, A, "B now `bundle.py`", "end"]})
    _, res = map_(repo, recs, tmp_path)
    assert [status(res, 0), status(res, 1)] == ["changed", "mapped"]
    order = res["check_order"]
    assert isinstance(order, list)
    assert [(o["line"], o["name"], o["search"]) for o in order] == [
        (30, NAME, NAME),
        (31, NAME, NAME),
    ]
    items = res["items"]
    assert isinstance(items, list)
    assert all(it["name"] == NAME and it["search"] == NAME for it in items)


def test_single_line_edit_just_above(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": [*PAD, "A edited", B, "end"]})  # a one-line hunk header: "@@ -30 +30 @@"
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 31)]


def test_changed_passage_in_undecodable_file(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    (repo.root / "R.md").write_bytes(
        "\n".join([*PAD, A, ""]).encode() + b"caf\xe9 `bundle.py`\nend\n"
    )
    repo.write({})
    code, res = map_(repo, recs, tmp_path)
    assert code == 0 and status(res) == "changed" and locs(res) == [("R.md", 31)]


def test_mapping_beyond_the_file_is_error(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    monkeypatch.setattr(co, "map_line", lambda line, hs: 10**6)
    code, res = map_(repo, recs, tmp_path)
    assert code == 1 and status(res) == "error"


def test_more_bad_paths(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    good = record(repo, c, ["R.md:31"])[0]
    bad: list[object] = [{**good, "path": "R.md\nx"}, {**good, "path": "R.md\0x"}]
    code, res = map_(repo, bad, tmp_path)
    assert code == 1 and [status(res, i) for i in range(2)] == ["error", "error"]


def test_record_path_with_colon(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"docs/a:b.md": BASE})
    rec = record(repo, c, ["docs/a:b.md:31"])[0]
    assert rec["path"] == "docs/a:b.md" and rec["line"] == 31


def test_cli_output_with_undecodable_bytes(repo: Repo, tmp_path: Path) -> None:
    """A Markdown file that is not valid UTF-8: the printed JSON must stay valid (ASCII escapes)."""
    (repo.root / "R.md").write_bytes(b"x\ncaf\xe9 `bundle.py`\n")
    c = repo.write({})
    script = str(Path(co.__file__))
    # os.environ at call time, so a mutation-testing run reaches the child too
    env = {
        **os.environ,
        "HOME": "/nonexistent",
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    r = subprocess.run(
        [
            sys.executable,
            "-I",
            script,
            "record",
            "--repo",
            str(repo.root),
            "--commit",
            c,
            f"--name={NAME}",
            "--",
            "R.md:2",
        ],
        capture_output=True,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    recs = json.loads(r.stdout)
    (repo.root / "R.md").write_bytes(b"new\nx\ncaf\xe9 `bundle.py`\n")
    repo.write({})
    f = tmp_path / "b.json"
    f.write_bytes(r.stdout)
    r = subprocess.run(
        [
            sys.executable,
            "-I",
            script,
            "map",
            "--repo",
            str(repo.root),
            "--target",
            "HEAD",
            "--backlog",
            str(f),
        ],
        capture_output=True,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["items"][0]["locations"][0]["line"] == 3 and recs[0]["line"] == 2


@pytest.mark.parametrize(
    "case", ["index", "two_locations", "no_reason", "search_missing", "order_name"]
)
def test_contract_checks_catch_violations(repo: Repo, case: str) -> None:
    repo.write({"R.md": BASE})
    tsha = sh(repo.root, "rev-parse", "HEAD").strip()
    loc = co.Loc("R.md", 31, B)
    it = co.Item(0, "mapped", [loc], "", NAME, NAME)
    items, raw = [it], [object()]
    order = co.check_order(items)
    if case == "index":
        items = [co.Item(1, "mapped", [loc], "", NAME, NAME)]
    elif case == "two_locations":
        items = [co.Item(0, "mapped", [loc, co.Loc("R.md", 30, A)], "", NAME, NAME)]
    elif case == "no_reason":
        items, order = [co.Item(0, "error", [], "", NAME, NAME)], []
    elif case == "search_missing":
        items = [co.Item(0, "changed", [co.Loc("R.md", 1, "pad 1")], "", NAME, NAME)]
        order = co.check_order(items)
    else:
        order = [co.Entry("other", NAME, "R.md", 31, B)]
    with pytest.raises(AssertionError):
        co.check_contract(str(repo.root), tsha, raw, items, order)


def test_missing_required_arguments_exit_2() -> None:
    for argv in (
        ["map", "--target", "HEAD", "--backlog", "x"],
        ["map", "--repo", "r", "--backlog", "x"],
        ["map", "--repo", "r", "--target", "HEAD"],
        ["record", "--commit", "c", "--name=n", "--", "a:1"],
        ["record", "--repo", "r", "--name=n", "--", "a:1"],
        ["record", "--repo", "r", "--commit", "c", "--", "a:1"],
        [],
    ):
        with pytest.raises(SystemExit) as e, redirect_stderr(io.StringIO()):
            co.main(argv)
        assert e.value.code == 2, argv


# --- findings of the blind second review (2026-11-28) ------------------------------------------


def test_indented_block_is_read_and_unreadable_fences_exit_2(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30", "R.md:31"])
    rep = tmp_path / "report.md"
    body = "\n".join("   " + x for x in json.dumps(recs, indent=1).split("\n"))
    rep.write_text(f"## Health\n\n- backlog:\n\n   ```json 3b-backlog\n{body}\n   ```\n")
    code, out, _ = run(["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)])
    assert code == 0 and len(json.loads(out)["items"]) == 2
    for opener in (
        "````json 3b-backlog",
        "```JSON 3b-backlog",
        "~~~json 3b-backlog",
        "> ```json 3b-backlog",
    ):
        rep.write_text(f"## Health\n\n{opener}\n{json.dumps(recs)}\n```\n")
        code, out, err = run(
            ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
        )
        assert code == 2 and out == "" and "fence" in err, opener


def test_path_outside_the_searched_markdown_resyncs(repo: Repo, tmp_path: Path) -> None:
    x = "X `bundle.py`"
    c = repo.write({"TODO.md": ["intro", x, x, "end"], "README.md": ["intro", x, x, "end"]})
    recs = record(repo, c, ["TODO.md:3"])
    recs += [{**record(repo, c, ["README.md:3"])[0], "path": "./README.md"}]
    repo.write({"TODO.md": [x, "intro", x, x, "end"], "README.md": [x, "intro", x, x, "end"]})
    _, res = map_(repo, recs, tmp_path)
    assert [status(res, 0), status(res, 1)] == ["resync", "resync"]


def test_diff_configuration_does_not_change_mapping(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": ["a", "b", "c uses `bundle.py`", "d", "e"]})
    recs = record(repo, c, ["R.md:3"])
    repo.write({"R.md": ["a2", "b", "c uses `bundle.py`", "d", "e2"]})
    sh(repo.root, "config", "diff.interHunkContext", "5")
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 3)]
    r2 = Repo(tmp_path / "r2")
    x = "X `bundle.py`"
    c = r2.write({"R.md": ["b", "", x, "{", "}", "b"]})
    recs = record(r2, c, ["R.md:3"])
    r2.write({"R.md": [x, "b", "}", "}", x, "}", "{", "}", "b"]})
    _, base = map_(r2, recs, tmp_path)
    sh(r2.root, "config", "diff.algorithm", "histogram")
    _, alt = map_(r2, recs, tmp_path)
    assert locs(alt) == locs(base)


def test_rows_rewritten_every_week_are_all_read(repo: Repo, tmp_path: Path) -> None:
    """45 rows naming the text, cap 20, and a commit rewrites every row each week."""
    n, cap = 45, 20

    def rows(v: int) -> list[str]:
        return [f"| `bundle.py` | v{v} | row {i} |" for i in range(1, n + 1)]

    c = repo.write({"README.md": rows(0)})
    read = set(range(1, cap + 1))
    backlog: list[object] = list(record(repo, c, [f"README.md:{i}" for i in range(cap + 1, n + 1)]))
    for week in range(1, 4):
        repo.write({"README.md": rows(week)})
        got, backlog = visit(repo, tmp_path, backlog, cap)
        read |= {line for _p, line in got}
    assert read == set(range(1, n + 1))


def test_hostile_json_values(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    good = record(repo, c, ["R.md:31"])[0]
    f = tmp_path / "b.json"
    f.write_text(json.dumps([{**good, "path": "\ud800.md"}, {**good, "name": "a\u0000b"}, good]))
    code, out, _ = run(["map", "--repo", str(repo.root), "--target", "HEAD", "--backlog", str(f)])
    res = json.loads(out)
    assert code == 1 and [it["status"] for it in res["items"]] == ["error", "error", "mapped"]
    f.write_text('[{"line": ' + "9" * 5000 + "}]")
    code, out, err = run(["map", "--repo", str(repo.root), "--target", "HEAD", "--backlog", str(f)])
    assert code == 2 and out == "" and err


def test_git_environment_variables_are_ignored(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"])
    repo.write({"R.md": ["new", *BASE]})
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "nowhere"))
    _, res = map_(repo, recs, tmp_path)
    assert status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_changed_order_successor_first_and_round_robin(repo: Repo, tmp_path: Path) -> None:
    rows = [f"row {i} `bundle.py`" for i in (1, 2, 3)]
    c = repo.write({"R.md": [*PAD, *rows, "end"]})
    recs = record(repo, c, ["R.md:30"]) + record(repo, c, ["R.md:31"], name="row 2")
    repo.write({"R.md": ["pad 1 `bundle.py`", *PAD[1:], *[r + " v2" for r in rows], "end"]})
    _, res = map_(repo, recs, tmp_path)
    # the replacing hunk's lines first, nearest the old offset, then the rest in path and line order
    assert locs(res, 0) == [("R.md", 30), ("R.md", 31), ("R.md", 32), ("R.md", 1)]
    assert locs(res, 1) == [("R.md", 31)]
    order = res["check_order"]
    assert isinstance(order, list)
    # round-robin: every item's first location, then every item's second, and so on
    got = [(o["name"], o["line"]) for o in order]
    assert got == [(NAME, 30), ("row 2", 31), (NAME, 31), (NAME, 32), (NAME, 1)]


# --- generated edits (rule 19) -------------------------------------------------------------------

OPS = st.sampled_from(
    [
        "insert",
        "insert_name",
        "delete",
        "edit_keep",
        "edit_drop",
        "edit_add",
        "move_within",
        "move_other",
        "rename",
        "rewrite_file",
        "new_file",
    ]
)
KINDS: dict[str, int] = {}


@settings(
    max_examples=int(os.environ.get("CARRY_EXAMPLES", "60")),
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    ops=st.lists(st.tuples(OPS, st.integers(0, 10**6)), min_size=1, max_size=5),
    n_files=st.integers(1, 3),
    n_lines=st.integers(1, 25),
    pos=st.integers(0, 10**6),
)
def test_generated_edits_never_lose_the_passage(
    tmp_path_factory: pytest.TempPathFactory,
    ops: list[tuple[str, int]],
    n_files: int,
    n_lines: int,
    pos: int,
) -> None:
    """Unique lines (each ends in its own id); one tracked passage names NAME, and so do others.
    Random edits, one commit. If the tracked line still names NAME at the target, its location
    is among the result's locations; "mapped" only when it is unchanged; never "error" or
    "resync"."""
    tmp = tmp_path_factory.mktemp("g")
    repo = Repo(tmp / "r")
    uid = iter(range(10**9))
    files: dict[str, list[tuple[int, str]]] = {}
    for f in range(n_files):
        files[f"f{f}.md"] = [
            (next(uid), f"line {i}{' `bundle.py`' if i % 3 == 0 else ''}") for i in range(n_lines)
        ]
    tf = sorted(files)[pos % n_files]
    ti = (pos // 7) % n_lines
    tid = next(uid)
    files[tf][ti] = (tid, "tracked uses `bundle.py`")

    def render() -> dict[str, list[str] | None]:
        return {p: [f"{t} #{i}" for i, t in lines] for p, lines in files.items()}

    c = repo.write(render())
    recs = record(repo, c, [f"{tf}:{ti + 1}"])
    for op, r in ops:
        p = sorted(files)[r % len(files)]
        lines = files[p]
        if op in ("insert", "insert_name"):
            lines.insert(
                r % (len(lines) + 1),
                (next(uid), "inserted `bundle.py`" if op == "insert_name" else "inserted"),
            )
        elif op == "delete" and lines:
            lines.pop(r % len(lines))
        elif op in ("edit_keep", "edit_drop", "edit_add") and lines:
            j = r % len(lines)
            k, t = lines[j]
            lines[j] = (
                k,
                t + " edited"
                if op == "edit_keep"
                else t.replace("`bundle.py`", "bundle")
                if op == "edit_drop"
                else t + " `bundle.py`",
            )
        elif op == "move_within" and len(lines) > 1:
            item = lines.pop(r % len(lines))
            lines.insert((r // 3) % (len(lines) + 1), item)
        elif op == "move_other" and lines and len(files) > 1:
            item = lines.pop(r % len(lines))
            q = [x for x in sorted(files) if x != p][r % (len(files) - 1)]
            files[q].insert((r // 5) % (len(files[q]) + 1), item)
        elif op == "rename":
            new = f"docs/{p.replace('/', '_')}"
            if new not in files:
                files[new] = files.pop(p)
        elif op == "rewrite_file":
            files[p] = [(next(uid), "fresh") for _ in range(3)] + [(k, f"{t} rw") for k, t in lines]
        elif op == "new_file":
            files[f"n{r % 5}.md"] = [*files.get(f"n{r % 5}.md", []), (next(uid), "new `bundle.py`")]
        else:
            continue
        KINDS[op] = KINDS.get(op, 0) + 1
    current = render()
    for f in repo.root.rglob("*.md"):
        rel = str(f.relative_to(repo.root))
        if rel not in current:
            current[rel] = None
    repo.write(current)
    _, res = map_(repo, list(recs), tmp)
    got = status(res)
    KINDS["status:" + got] = KINDS.get("status:" + got, 0) + 1
    assert got in ("mapped", "changed", "closed"), res
    where = [
        (p, i + 1, t) for p, lines in files.items() for i, (k, t) in enumerate(lines) if k == tid
    ]
    if where and NAME in where[0][2]:
        assert where[0][:2] in locs(res), (where, res)
    if got == "mapped":
        assert (
            where and where[0][2] == "tracked uses `bundle.py`" and locs(res) == [where[0][:2]]
        ), (where, res)


@settings(
    max_examples=int(os.environ.get("CARRY_EXAMPLES", "60")) // 3,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    n=st.integers(1, 70),
    cap=st.integers(1, 25),
    inserts=st.lists(st.lists(st.integers(0, 10**6), max_size=4), min_size=4, max_size=4),
)
def test_generated_identical_backlog_drains(
    tmp_path_factory: pytest.TempPathFactory, n: int, cap: int, inserts: list[list[int]]
) -> None:
    """ChatGPT 2026-11-28, generalised: n identical passages, a cap, and between visits only lines
    that do not name NAME are inserted. Every visit reads passages never read before, and the
    backlog drains in ceil(n / cap) visits."""
    tmp = tmp_path_factory.mktemp("d")
    repo = Repo(tmp / "r")
    model: list[int | None] = list(range(n))  # identity of each line; None: a filler line

    def text() -> list[str]:
        return ["| `bundle.py` |" if k is not None else "filler" for k in model]

    c = repo.write({"README.md": text()})
    seen = set(range(min(cap, n)))
    backlog: list[object] = (
        list(record(repo, c, [f"README.md:{i + 1}" for i in range(cap, n)])) if n > cap else []
    )
    visits = 0
    while backlog:
        for r in inserts[visits % 4]:
            model.insert(r % (len(model) + 1), None)
        repo.write({"README.md": text()})
        read, backlog = visit(repo, tmp, backlog, cap)
        ids = [model[line - 1] for _p, line in read]
        assert ids and None not in ids and not (set(ids) & seen), (ids, seen)  # type: ignore[arg-type]
        seen |= set(ids)  # type: ignore[arg-type]
        visits += 1
        assert visits <= -(-n // cap)
    assert seen == set(range(n))


def test_zz_report_generated_kinds() -> None:
    """Rule 19: report which input kinds the generator produced (printed with -s)."""
    print("generated kinds:", json.dumps(dict(sorted(KINDS.items()))))
