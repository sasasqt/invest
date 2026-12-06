"""Tests for carry_over.py (docs-audit skill v3.3, step 3b's backlog).

Run: pytest -p no:cacheprovider test_carry_over.py (conftest.py sets CONTRACT_CHECKS=1).
Every test builds throwaway git repositories under pytest's tmp_path and runs the script
in-process, so coverage sees it.
"""

from __future__ import annotations

import io
import json
import os
import random
import re
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import carry_over as co
import pytest
from hypothesis import HealthCheck, example, given, settings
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
    repo: Repo,
    commit: str,
    locs: list[str],
    name: str = NAME,
    search: str | list[str] | None = None,
) -> list[dict[str, object]]:
    fam = [] if search is None else [search] if isinstance(search, str) else search
    argv = [
        "record",
        "--repo",
        str(repo.root),
        "--commit",
        commit,
        f"--name={name}",
        *[f"--search={s}" for s in fam],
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
    assert res["source"] == "backlog" and "unparsed" not in res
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
        "source": "none",
        "items": [],
        "check_order": [],
    }
    rep.write_bytes(b"# Report\n\xff\xfe not UTF-8\n")
    code, out, err = run(
        ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
    )
    assert code == 2 and out == "" and "cannot read" in err


@pytest.mark.parametrize(
    "content,is_report,why",
    [
        ("{}", False, "in.txt: backlog is not a JSON array"),
        ("[", False, "in.txt: backlog is not valid JSON: "),
    ],
)
def test_unusable_input_exits_2(
    repo: Repo, tmp_path: Path, content: str, is_report: bool, why: str
) -> None:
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
    assert code == 2 and out == "" and why in err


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
        if argv[4] == "nosuchref":
            assert f"target 'nosuchref' is not a commit in {str(repo.root)!r}" in err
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
    assert rec["text"] == long[:80] and rec["commit"] == c and rec["search"] == [NAME]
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
    # a report rebuilt from its lines next to a listed fence and a block that reads (health)
    lines = unread_lines(tmp_path, recs[:1])
    listed = "- ```json 3b-backlog\n  []\n  ```\n\n" + backlog_fence(recs[1:2])
    rep = health_report(tmp_path, c, [*lines, lines[0][:40]], listed)
    argr = ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
    on, on_r = run(argv), run(argr)
    monkeypatch.delenv("CONTRACT_CHECKS")
    off, off_r = run(argv), run(argr)
    assert on == off and on[0] == 1
    assert on_r == off_r and on_r[0] == 1 and '"unread_fences": [\n  9\n ]' in on_r[1]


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
        co.grep_hits("r", "HEAD", ("x",), co.PATHSPEC)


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
        (30, NAME, [NAME]),
        (31, NAME, [NAME]),
    ]
    items = res["items"]
    assert isinstance(items, list)
    assert all(it["name"] == NAME and it["search"] == [NAME] for it in items)
    # mapped and changed items carry no reason; every item names its record's position
    assert [it["index"] for it in items] == [0, 1] and not any("reason" in it for it in items)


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
    "case",
    [
        "index",
        "two_locations",
        "no_reason",
        "search_missing",
        "order_name",
        "order_search",
        "order_one_record_spellings",
        "bad_record_other_name",
        "bad_record_newline_spelling",
        "bad_record_no_spelling",
        "bad_record_other_spelling",
        "changed_text_without_spelling",
    ],
)
def test_contract_checks_catch_violations(repo: Repo, case: str) -> None:
    repo.write({"R.md": BASE})
    tsha = sh(repo.root, "rev-parse", "HEAD").strip()
    loc = co.Loc("R.md", 31, B)
    rec = co.Record(NAME, (NAME,), "R.md", 31, tsha, B)

    def item(i: int, st: co.Status, where: list[co.Loc], reason: str = "") -> co.Item:
        return co.Item(i, st, where, reason, NAME, (NAME,), rec)

    items, raw = [item(0, "mapped", [loc])], [co.record_json(rec)]
    order = co.check_order(items)
    if case == "index":
        items = [item(1, "mapped", [loc])]
    elif case == "two_locations":
        items = [item(0, "mapped", [loc, co.Loc("R.md", 30, A)])]
    elif case == "no_reason":
        items, order = [item(0, "error", [])], []
    elif case == "search_missing":
        items = [item(0, "changed", [co.Loc("R.md", 1, "pad 1")])]
        order = co.check_order(items)
    elif case == "order_search":  # right name and line, other spellings (still in the text)
        order = [co.Entry(NAME, ("there",), "R.md", 31, B)]
    elif case == "order_one_record_spellings":  # a second record of the passage adds "`b"
        wide = co.Record(NAME, (NAME, "`b"), "R.md", 31, tsha, B)
        raw = [co.record_json(rec), co.record_json(wide)]
        items = [item(0, "mapped", [loc]), co.Item(1, "mapped", [loc], "", NAME, wide.search, wide)]
        order = [co.Entry(NAME, (NAME,), "R.md", 31, B)]  # what commit 11 gave
    elif case == "changed_text_without_spelling":  # a changed location naming no spelling
        raw = [co.record_json(rec), co.record_json(rec)]
        items = [item(0, "mapped", [loc]), item(1, "changed", [co.Loc("R.md", 31, "no name")])]
        order = co.check_order(items)
    elif case.startswith("bad_record"):  # an error item that misreports a bad record's name
        given, name, search = {
            "bad_record_other_name": ({"name": NAME}, "other", (NAME,)),
            "bad_record_newline_spelling": ({"name": "a\nb"}, "a\nb", ("a\nb",)),
            "bad_record_no_spelling": ({"name": NAME}, NAME, ()),
            "bad_record_other_spelling": ({"name": NAME, "search": ["`b"]}, NAME, (NAME,)),
        }[case]
        raw, order = [given], []
        items = [co.Item(0, "error", [], "bad record: x", name, search)]
    else:
        order = [co.Entry("other", (NAME,), "R.md", 31, B)]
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


def test_indented_block_is_read_and_unreadable_fences_rebuild(repo: Repo, tmp_path: Path) -> None:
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
        code, out, _err = run(
            ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
        )
        res = json.loads(out)  # 2026-12-01: rebuilt from the 3b-unread lines (none here)
        assert code == 0 and res["source"] == "health" and "fence" in res["block_problem"], opener
        assert res["items"] == [] and res["unparsed"] == [], opener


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


# --- ChatGPT review of 2026-11-29: spelling families (INV-PR71-002) -----------------------------

FULL, SHORT = "invest-mine confirm", "`confirm"
FAMILY = [FULL, SHORT]
CMD = "Run `invest-mine confirm --run R1` after mining."


def confirm_repo(repo: Repo) -> str:
    return repo.write(
        {
            "README.md": [*PAD, CMD, "end"],
            "docs/guide.md": ["# Guide", "intro"],
        }
    )


@pytest.mark.parametrize(
    "case,files,want",
    [
        # the reported case: the full spelling becomes the short one, and no full spelling is
        # left anywhere at the target
        (
            "short_edit",
            {"README.md": [*PAD, "Run `confirm --run R1` after mining.", "end"]},
            ("changed", [("README.md", 30)]),
        ),
        (
            "short_move",
            {
                "README.md": [*PAD, "end"],
                "docs/guide.md": ["# Guide", "intro", "Then `confirm --run R1`."],
            },
            ("changed", [("docs/guide.md", 3)]),
        ),
        # controls
        ("unchanged", {"README.md": ["new", *PAD, CMD, "end"]}, ("mapped", [("README.md", 31)])),
        (
            "same_literal",
            {"README.md": [*PAD, "Run `invest-mine confirm --run R2`.", "end"]},
            ("changed", [("README.md", 30)]),
        ),
        ("removed", {"README.md": [*PAD, "end"]}, ("closed", [])),
        (
            "respelled_elsewhere",
            {"README.md": [*PAD, "Run the confirm step.", "end"]},
            ("closed", []),
        ),
    ],
)
def test_full_to_short_spelling_is_followed(
    repo: Repo, tmp_path: Path, case: str, files: dict[str, list[str]], want: tuple[str, list]
) -> None:
    c = confirm_repo(repo)
    recs = record(repo, c, ["README.md:30"], name=FULL, search=FAMILY)
    assert recs[0]["search"] == FAMILY
    repo.write(files)  # type: ignore[arg-type]
    if case.startswith("short"):
        hits = subprocess.run(
            ["git", "-C", str(repo.root), "grep", "-F", "-e", FULL, "HEAD"],
            capture_output=True,
            env=ENV,
        )
        assert hits.returncode == 1, "the full spelling must be gone everywhere"
    code, res = map_(repo, recs, tmp_path)
    assert code == 0 and (status(res), locs(res)) == want, res
    # a record with only the full spelling (what 5fb3ceb could carry) loses the short cases
    _, alone = map_(repo, record(repo, c, ["README.md:30"], name=FULL), tmp_path)
    if case.startswith("short"):
        assert status(alone) == "closed"


def test_cap_exhausted_respelled_passage_is_kept(repo: Repo, tmp_path: Path) -> None:
    """ChatGPT 2026-11-29: an unread passage rewritten to another spelling while its name's cap
    is exhausted stays in the backlog: it is recorded again with the name's spellings, at its new
    line, and read on the next run."""
    row = "| `invest-mine confirm` | step |"
    lines = [row] * 45
    c = repo.write({"README.md": lines})
    backlog: list[object] = list(
        record(repo, c, [f"README.md:{i}" for i in range(21, 46)], name=FULL, search=FAMILY)
    )
    read_ids = set(range(1, 21))  # run 1 read README.md:1-20; ids are the original lines
    lines[44] = "| `confirm --run R1` | step |"  # the last unread row: full -> short spelling
    repo.write({"README.md": lines})
    for run_no in (2, 3):
        _, res = map_(repo, backlog, tmp_path)
        order = res["check_order"]
        assert isinstance(order, list)
        assert all(o["name"] == FULL and o["search"] == FAMILY for o in order)
        now = [o["line"] for o in order[:20]]  # line numbers did not move: they are the ids
        assert not (set(now) & read_ids), f"run {run_no} re-read a passage"
        read_ids |= set(now)
        left = order[20:]
        head = sh(repo.root, "rev-parse", "HEAD").strip()
        backlog = []
        for o in left:  # record the rest again with the name and spellings check_order gives
            backlog += record(repo, head, [f"{o['path']}:{o['line']}"], o["name"], o["search"])
        if run_no == 2:
            assert [o["line"] for o in left][-1] == 45 and len(left) == 5
            assert backlog[-1]["text"] == "| `confirm --run R1` | step |"
    assert read_ids == set(range(1, 46)) and backlog == []


def test_record_spellings(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": ["a `confirm` b", "c invest-mine confirm d", "neither"]})
    recs = record(repo, c, ["R.md:1", "R.md:2"], name=FULL, search=[FULL, SHORT, FULL])
    assert [r["search"] for r in recs] == [FAMILY, FAMILY]  # duplicates dropped, order kept
    for extra in (["--search="], ["--search=a\nb"], ["--search=x\ud800"]):
        code, out, err = run(
            [
                "record",
                "--repo",
                str(repo.root),
                "--commit",
                c,
                f"--name={FULL}",
                *extra,
                "--",
                "R.md:1",
            ]
        )
        assert code == 2 and out == "" and err, extra
    for name in ("", "x\ud800"):
        code, out, _ = run(
            [
                "record",
                "--repo",
                str(repo.root),
                "--commit",
                c,
                f"--name={name}",
                f"--search={SHORT}",
                "--",
                "R.md:1",
            ]
        )
        assert code == 2 and out == "", name
    code, out, err = run(
        [
            "record",
            "--repo",
            str(repo.root),
            "--commit",
            c,
            f"--name={FULL}",
            f"--search={SHORT}",
            "--",
            "R.md:3",
        ]
    )
    assert code == 2 and "holds none of" in err


def test_record_search_forms_in_a_backlog(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": ["a `confirm` b", "end"]})
    good = record(repo, c, ["R.md:1"], name=FULL, search=FAMILY)[0]
    recs: list[object] = [
        {**good, "search": SHORT},  # one spelling as a string
        {**good, "search": [SHORT, SHORT]},
        {**good, "search": []},
        {**good, "search": [SHORT, ""]},
        {**good, "search": [SHORT, 5]},
        {**good, "search": {"a": 1}},
        {**good, "search": ["a\nb", SHORT]},
        {**good, "search": [SHORT, "x\0"]},
        {**good, "search": [SHORT, "x\ud800"]},
        {**good, "search": [FULL]},  # the line holds none of these spellings: resync
        {**good, "text": ""},  # an empty saved text matches any line (a hand-written record)
    ]
    code, res = map_(repo, recs, tmp_path)
    got = [status(res, i) for i in range(len(recs))]
    assert code == 1 and got == ["mapped", "mapped", *["error"] * 7, "resync", "mapped"], got
    items = res["items"]
    assert isinstance(items, list) and items[0]["search"] == [SHORT] == items[1]["search"]
    assert co.spellings("x") == ("x",) and co.names_any("ab", ("z", "b"))


HEAD_33 = "# Invest docs audit 2026-12-05\nMain at abc1234 (3 commits). Run: m, e, skill v3.3. U\n"


@pytest.mark.parametrize(
    "text,source",
    [
        (HEAD_33 + "\n## Health\nnothing\n", "health"),  # a v3.3 report must have the block
        (HEAD_33.replace("v3.3", "v3.10") + "\n## Health\n", "health"),
        (HEAD_33.replace("v3.3", "v4.0") + "\n## Health\n", "health"),
        (HEAD_33.replace("v3.3", "v3.2.1") + "\n## Health\n", "none"),  # an older report
        (HEAD_33.replace(", skill v3.3", "") + "\n## Health\n", "none"),
        ("# Report\nThe draft skill v3.3 is proposed.\nMain at abc1234. Run: m, e.\n", "none"),
        (HEAD_33.replace("v3.3", "v3.12345") + "\n", "none"),  # not a version this script reads
        (HEAD_33 + "\n## Health\n```json 3b-backlog\n[]\n```\n", "block"),
    ],
)
def test_missing_block_in_a_current_report_rebuilds(
    repo: Repo, tmp_path: Path, text: str, source: str
) -> None:
    repo.write({"R.md": BASE})
    rep = tmp_path / "report.md"
    rep.write_text(text)
    code, out, err = run(
        ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
    )
    res = json.loads(out)
    assert code == 0 and res["source"] == source and res["items"] == [], err
    if source == "health":  # 2026-12-01: rebuilt from 3b-unread lines (none here), not exit 2
        ver = re.search(r"skill (v[0-9.]+)\.", text)
        assert (
            ver and f"from skill {ver.group(1)} but has no 3b-backlog block" in res["block_problem"]
        )


# --- blind second review of the spelling-family change (2026-11-29) ----------------------------


@pytest.mark.parametrize("checks", ["1", ""])
def test_record_refuses_a_record_map_would_reject(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, checks: str
) -> None:
    """A path with a newline used to give exit 0 and a record that map calls a bad record every
    week (and a traceback in test mode); now exit 2 in both modes, nothing printed."""
    monkeypatch.setenv("CONTRACT_CHECKS", checks)
    c = repo.write({"a\nb.md": ["x `bundle.py`"]})
    code, out, err = run(
        ["record", "--repo", str(repo.root), "--commit", c, f"--name={NAME}", "--", "a\nb.md:1"]
    )
    assert code == 2 and out == "" and "cannot hold this record" in err


def test_sha256_repository(tmp_path: Path) -> None:
    root = tmp_path / "s"
    root.mkdir()
    sh(root, "init", "-q", "-b", "main", "--object-format=sha256")
    repo = Repo.__new__(Repo)
    repo.root = root
    c = repo.write({"R.md": BASE})
    assert len(c) == 64
    recs = record(repo, c, ["R.md:31"])
    assert recs[0]["commit"] == c
    repo.write({"R.md": ["new", *BASE]})
    code, res = map_(repo, recs, tmp_path)
    assert code == 0 and status(res) == "mapped" and locs(res) == [("R.md", 32)]


def test_contract_check_sees_a_dropped_entry(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:31"]) + record(repo, c, ["R.md:30"])
    repo.write({"R.md": [*PAD, A, "B now `bundle.py`", "end"]})
    real = co.check_order
    monkeypatch.setattr(co, "check_order", lambda items: real(items)[:-1])
    with pytest.raises(AssertionError, match="check_order"):
        co.map_backlog(str(repo.root), "HEAD", list(recs), co.PATHSPEC)


def test_record_empty_name_says_name(repo: Repo) -> None:
    c = repo.write({"R.md": BASE})
    code, out, err = run(
        ["record", "--repo", str(repo.root), "--commit", c, "--name=", "--", "R.md:31"]
    )
    assert code == 2 and out == "" and "name is empty" in err


# --- ChatGPT reviews of 2026-11-30 and 2026-12-01: rebuilding the backlog from Health -----------
# 2026-11-30 (INV-PR71-002): a report that lost its block must still carry every unread passage,
# alias-only ones included, at its own commit and with all its spellings. 2026-12-01
# (INV-PR71-003): the same when the block is there but cannot be read; and (optional O3) a
# multiword name with a path holding spaces must stay apart.

SKILL = Path(__file__).resolve().parent.parent / "SKILL.v3.3.md"
BLOCK_RE = re.compile(r"```json 3b-backlog\n.*?\n```\n", re.S)
PROBLEM = {
    "removed": "the report is from skill v3.3 but has no 3b-backlog block",
    "cut short": "the report's 3b-backlog block cannot be read: backlog is not valid JSON",
    "two blocks": "the report has more than one 3b-backlog block",
    "unreadable fence": (
        "the report has a 3b-backlog fence this script cannot read, or no closing fence"
    ),
    "not an array": "the report's 3b-backlog block cannot be read: backlog is not a JSON array",
}
DAMAGE = {
    "removed": lambda b: "",
    "cut short": lambda b: b[: len(b) // 2] + "\n```\n",
    "two blocks": lambda b: b + "\n" + b,
    "unreadable fence": lambda b: b.replace("```json", "````json", 1),
    "not an array": lambda b: "```json 3b-backlog\n{}\n```\n",
}


def health_cmd(tmp: Path, *arrays: object) -> tuple[int, str, str]:
    argv = ["health"]
    for i, arr in enumerate(arrays):
        f = tmp / f"health{i}.json"
        f.write_text(json.dumps(arr))
        argv += ["--backlog", str(f)]
    return run(argv)


def report(tmp: Path, commit: str, recs: list[dict[str, object]], damage: str = "") -> Path:
    """A v3.3 report whose Health holds health's output for the records, its block damaged."""
    code, sec, err = health_cmd(tmp, recs)
    assert code == 0 and err == "", err
    if damage:
        block = BLOCK_RE.findall(sec)[-1]
        sec = sec.replace(block, DAMAGE[damage](block))
    f = tmp / "report.md"
    f.write_text(
        f"# Invest docs audit\nMain at {commit[:7]} (1 commits). Run: m, e, skill v3.3. U\n\n"
        f"## Health\n\n{sec}"
    )
    return f


def map_report(repo: Repo, rep: Path) -> tuple[int, dict[str, object]]:
    code, out, err = run(
        ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
    )
    assert code in (0, 1), err
    res: dict[str, object] = json.loads(out)
    return code, res


@pytest.mark.parametrize("damage", list(DAMAGE))
def test_lost_or_broken_block_alias_only_passage_is_recovered(
    repo: Repo, tmp_path: Path, damage: str
) -> None:
    """ChatGPT 2026-11-30 and 2026-12-01: remove the block, or leave it there but unreadable, in
    a prior report with an unread alias-only passage; the backlog comes back at its saved commit
    with all its spellings, stays searchable and counts toward the name's cap, also with a full
    spelling changed to an alias on the new target. 45 rows of FULL under a cap of 20, row 45
    written only as SHORT; rows 21-45 are unread."""
    rows = {k: f"| `invest-mine confirm` | step {k} |" for k in range(45)}
    rows[44] = "| `confirm --run R0` | step 44 |"
    model: list[int | None] = list(range(45))  # identity of each line; None: a filler line

    def text() -> list[str]:
        return [rows[k] if k is not None else "filler" for k in model]

    c1 = repo.write({"README.md": text()})
    unread = record(repo, c1, [f"README.md:{i}" for i in range(21, 46)], FULL, FAMILY)
    rep = report(tmp_path, c1, unread, damage)
    assert co.report_backlog(rep.read_text()).raw == unread  # the same records, own commit
    model.insert(0, None)  # the new target: a line above every row ...
    rows[30] = "| `confirm --run R30` | step 30 |"  # ... and one unread row respelled
    repo.write({"README.md": text()})
    code, res = map_report(repo, rep)
    assert code == 0 and res["source"] == "health" and res["unparsed"] == []
    got = str(res["block_problem"])
    assert (
        got.startswith(PROBLEM[damage] + ": ") if damage == "cut short" else got == PROBLEM[damage]
    )
    read = set(range(20))  # run 1 read rows 0-19
    for _ in range(2):
        order = res["check_order"]
        assert isinstance(order, list)
        assert all(o["name"] == FULL and o["search"] == FAMILY for o in order)
        now = [model[o["line"] - 1] for o in order[:20]]
        assert now and None not in now and not (set(now) & read), now
        read |= set(now)
        head = sh(repo.root, "rev-parse", "HEAD").strip()
        backlog: list[object] = []
        for o in order[20:]:
            backlog += record(repo, head, [f"{o['path']}:{o['line']}"], o["name"], o["search"])
        if not backlog:
            break
        _, res = map_(repo, backlog, tmp_path)
    assert read == set(range(45)), sorted(set(range(45)) - read)


def test_intact_block_is_read_and_lines_it_lacks_are_added(repo: Repo, tmp_path: Path) -> None:
    """Blind review 2026-12-01: a readable block wins, but a 3b-unread line whose record it lacks
    (an emptied or hand-edited block, lines copied without their block) is added, never dropped."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30", "R.md:31"])
    rep = report(tmp_path, c, recs)
    code, res = map_report(repo, rep)
    assert code == 0 and res["source"] == "block" and "lines_added" not in res
    assert len(res["items"]) == 2  # type: ignore[arg-type]
    text = rep.read_text()
    block = BLOCK_RE.findall(text)[-1]
    rep.write_text(text.replace(block, "```json 3b-backlog\n" + json.dumps(recs[:1]) + "\n```\n"))
    code, res = map_report(repo, rep)
    assert code == 0 and res["source"] == "block" and res["unparsed"] == []
    assert locs(res, 0) == [("R.md", 30)] and locs(res, 1) == [("R.md", 31)]
    assert res["lines_added"] == [7]
    bad = [{**recs[0], "line": "30"}]  # one record edited by hand: an error, its line added
    rep.write_text(text.replace(block, "```json 3b-backlog\n" + json.dumps(bad) + "\n```\n"))
    code, res = map_report(repo, rep)
    assert code == 1 and [status(res, i) for i in range(3)] == ["error", "mapped", "mapped"]


@pytest.mark.parametrize(
    "header,quote,marker,read",
    [
        ("**Main at** abc1234. Run: m, e, skill v3.3.", "", "- ", True),  # header not matched
        ("", "", "- ", True),  # no header at all
        ("Main at abc1234. Run: m, e, skill v3.3.", "> ", "- ", True),  # section quoted
        ("Main at abc1234. Run: m, e, skill v3.3.", "", "+ ", True),
        ("Main at abc1234. Run: m, e, skill v3.3.", "", "1. ", True),
        ("Main at abc1234. Run: m, e, skill v3.3.", "", "- `", False),  # in backticks: unparsed
    ],
)
def test_lines_without_a_readable_block_are_never_dropped_silently(
    repo: Repo, tmp_path: Path, header: str, quote: str, marker: str, read: bool
) -> None:
    """Blind review 2026-12-01: with the block lost, 3b-unread lines are rebuilt also when the
    header is not one this script reads, the section is quoted or the list marker rewritten; a
    line that holds an entry it cannot read is named under unparsed."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30", "R.md:31"])
    _, sec, _ = health_cmd(tmp_path, recs)
    lines = [x for x in sec.split("\n") if x.startswith("- 3b-unread")]
    lines = [quote + marker + x[2:] + ("`" if marker.endswith("`") else "") for x in lines]
    rep = tmp_path / "report.md"
    rep.write_text(f"# Invest docs audit\n{header}\n\n## Health\n\n" + "\n".join(lines) + "\n")
    code, res = map_report(repo, rep)
    assert res["source"] == "health"
    assert res["block_problem"] == (
        "the report is from skill v3.3 but has no 3b-backlog block"
        if header.startswith("Main at")
        else "the report has 3b-unread lines but no 3b-backlog block"
    )
    if read:
        assert code == 0 and len(res["items"]) == 2 and res["unparsed"] == []  # type: ignore[arg-type]
    else:
        why = "a 3b-unread entry not at the start of the line"
        assert code == 1 and res["items"] == []
        assert res["unparsed"] == [{"line": 6, "reason": why}, {"line": 7, "reason": why}]


@pytest.mark.parametrize("damage", ["removed", "cut short"])
def test_rebuilt_record_kept_from_an_older_commit(repo: Repo, tmp_path: Path, damage: str) -> None:
    """A record the report kept unchanged (after an error or an exit 2) keeps its own commit, not
    the report's: its line number belongs to that commit."""
    two = ["Run `invest-mine confirm` A.", "Run `invest-mine confirm` B.", "end"]
    c0 = repo.write({"README.md": [*PAD[:9], *two]})
    kept = record(repo, c0, ["README.md:11"], FULL, FAMILY)  # B
    c1 = repo.write({"README.md": ["new", *PAD[:9], *two]})
    rep = report(tmp_path, c1, kept, damage)
    code, res = map_report(repo, rep)
    assert code == 0 and res["source"] == "health"
    assert status(res) == "mapped" and locs(res) == [("README.md", 12)]


def test_rebuilt_entry_from_a_crlf_file(repo: Repo, tmp_path: Path) -> None:
    """Blind review of 2026-11-30: a line from a CRLF file ends in a carriage return; the 3b-unread
    line escapes it, so no reader splits the line and the record comes back exactly."""
    c = repo.write({"README.md": ["Run `invest-mine confirm` A.", "end"]}, crlf=True)
    recs = record(repo, c, ["README.md:1"], FULL, FAMILY)
    assert str(recs[0]["text"]).endswith("\r")
    rep = report(tmp_path, c, recs, "removed")
    assert "\r" not in rep.read_text() and rep.read_text().isascii()
    assert co.report_backlog(rep.read_text()).raw == recs
    code, res = map_report(repo, rep)
    assert code == 0 and status(res) == "mapped"


def test_rebuilt_multiword_name_and_paths_with_spaces(repo: Repo, tmp_path: Path) -> None:
    """ChatGPT 2026-12-01, optional O3: a multiword name with a path holding spaces, and fields
    holding the line's own separators, come back apart and exactly."""
    odd = 'docs/a "q" @b: spellings x text y.md'
    c = repo.write(
        {
            "docs/Quick Start.md": ["# Quick", "Run `invest-mine confirm` now.", "end"],
            odd: ['say " spellings ["y"] text "z" @1: `confirm` here', "end"],
        }
    )
    recs = record(repo, c, ["docs/Quick Start.md:2"], FULL, FAMILY)
    recs += record(repo, c, [f"{odd}:1"], FULL, FAMILY)
    rep = report(tmp_path, c, recs, "removed")
    assert co.report_backlog(rep.read_text()).raw == recs
    repo.write(
        {
            "docs/Quick Start.md": ["new", "# Quick", "Run `invest-mine confirm` now.", "end"],
            odd: ["new", 'say " spellings ["y"] text "z" @1: `confirm` here', "end"],
        }
    )
    code, res = map_report(repo, rep)
    assert code == 0 and locs(res, 0) == [("docs/Quick Start.md", 3)] and locs(res, 1) == [(odd, 2)]


def test_unreadable_lines_are_named_and_the_rest_rebuilt(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": BASE})
    recs = (
        record(repo, c, ["R.md:30"]) + record(repo, c, ["R.md:31"]) + record(repo, c, ["R.md:30"])
    )
    rep = report(tmp_path, c, recs, "removed")
    lines = rep.read_text().split("\n")
    i = next(k for k, ln in enumerate(lines) if ":31 @" in ln)
    lines[i] = lines[i][: len(lines[i]) // 2]  # the second line cut short
    rep.write_text("\n".join(lines))
    code, res = map_report(repo, rep)
    unparsed = res["unparsed"]
    assert isinstance(unparsed, list) and [u["line"] for u in unparsed] == [i + 1]
    assert set(unparsed[0]) == {"line", "reason"} and "at column" in unparsed[0]["reason"]
    assert code == 1 and len(res["items"]) == 2  # type: ignore[arg-type]
    assert locs(res, 0) == [("R.md", 30)] and locs(res, 1) == [("R.md", 30)]


def test_health_command(repo: Repo, tmp_path: Path) -> None:
    c = repo.write({"R.md": [*BASE, "Café `bundle.py`"]})
    a = record(repo, c, ["R.md:30"])
    b = record(repo, c, ["R.md:33"])
    one = {**b[0], "search": NAME}  # one spelling as a string: written as a list
    code, out, err = health_cmd(tmp_path, a, [one])
    assert code == 0 and err == "" and out.isascii()
    lines = out.split("\n")
    assert lines[0] == "- " + co.entry_line(co.parse_record(a[0])) and lines[2] == ""
    assert lines[1].startswith("- 3b-unread ") and "Caf\\u00e9" in lines[1]
    back = co.report_backlog(out)
    assert back.source == "block" and back.raw == [a[0], b[0]]
    assert co.health_records(out) == ([a[0], b[0]], [])
    code, out, err = run(["health", "--backlog", str(tmp_path / "missing.json")])
    assert code == 2 and out == "" and "cannot read" in err
    for bad, why in (
        ({}, "health1.json: backlog is not a JSON array"),
        ([{**a[0], "line": 0}], "health1.json: record 0: line is not a positive integer"),
        ([a[0], {**a[0], "search": []}], "health1.json: record 1: search is not a string"),
        ([{**a[0], "path": "a\nb"}], "health1.json: record 0: path is not a relative"),
    ):
        code, out, err = health_cmd(tmp_path, a, bad)
        assert code == 2 and out == "" and why in err, bad


@pytest.mark.parametrize("checks", ["1", ""])
def test_health_output_is_the_same_with_checks_off(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, checks: str
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30", "R.md:31"])
    monkeypatch.setenv("CONTRACT_CHECKS", checks)
    code, out, err = health_cmd(tmp_path, recs)
    lines = "".join(f"- {co.entry_line(co.parse_record(r))}\n" for r in recs)
    block = "```json 3b-backlog\n" + json.dumps(recs, indent=1) + "\n```\n"
    assert (code, out, err) == (0, lines + "\n" + block, "")


def test_health_with_no_records(tmp_path: Path) -> None:
    code, out, err = health_cmd(tmp_path, [], [])
    assert (code, out, err) == (0, "```json 3b-backlog\n[]\n```\n", "")
    assert run(["health"]) == (0, "```json 3b-backlog\n[]\n```\n", "")  # no file: no records


GOOD = co.Record(FULL, (FULL, SHORT), "docs/Quick Start.md", 12, "a95aacc", 'say "hi"')


@pytest.mark.parametrize(
    "line,why",
    [
        ("3b-unread", "no record after the 3b-unread mark"),
        ("- x 3b-unread " + co.entry_line(GOOD)[10:], "not a 3b-unread line"),
        (co.entry_line(GOOD).replace(" at ", " in "), "'at'"),
        (co.entry_line(GOOD).replace('"invest-mine confirm" at', "invest-mine at"), "name"),
        (co.entry_line(GOOD).replace('"docs/Quick Start.md"', "docs/Quick"), "path"),
        (co.entry_line(GOOD).replace(":12 @", ": @"), "line number"),
        (co.entry_line(GOOD).replace(":12 @", ":0 @"), "positive"),
        (co.entry_line(GOOD).replace("@a95aacc", "@A95AACC"), "commit"),
        (co.entry_line(GOOD).replace(" spellings [", " spelling ["), "'spellings'"),
        (
            co.entry_line(GOOD).replace(
                'spellings ["invest-mine confirm", "`confirm"]', 'spellings "x"'
            ),
            "array",
        ),
        (
            co.entry_line(GOOD).replace(
                'spellings ["invest-mine confirm", "`confirm"]', "spellings " + "[" * 100000
            ),
            "spellings",
        ),
        (
            co.entry_line(GOOD).replace(
                'spellings ["invest-mine confirm", "`confirm"]', "spellings []"
            ),
            "search",
        ),
        (co.entry_line(GOOD) + " x", "more text"),
        (co.entry_line(GOOD) + "X", "more text"),
        (co.entry_line(GOOD) + "\x0b", "more text"),  # only spaces, tabs and a CR may trail
        (co.entry_line(GOOD).replace(' text "say', " text say"), "text"),
        (co.entry_line(GOOD).replace('"invest-mine confirm" at', "12 at"), "name"),
        (co.entry_line(GOOD).replace('"docs/Quick Start.md"', '"../x.md"'), "relative"),
    ],
)
def test_parse_entry_rejects(line: str, why: str) -> None:
    with pytest.raises(ValueError, match=re.escape(why)):
        co.parse_entry(line)


def test_parse_entry_messages() -> None:
    line = co.entry_line(GOOD)
    for bad, msg in (
        ("3b-unread x", "no JSON name at column 11"),
        ("- x 3b-unread x", "not a 3b-unread line"),
        (line.replace(" at ", " in "), "expected 'at' at column 32"),
        (line.replace(":12 @", ":x @"), "no line number at column 58"),
        (line.replace("@a95aacc", "@G"), "no commit at column 62"),
        (line.replace(' text "say', " text say"), "no JSON text at column 121"),
        (line.replace('"docs/Quick', "docs/Quick"), "no JSON path at column 36"),
        (
            line.replace('spellings ["invest-mine confirm", "`confirm"]', "spellings x"),
            "no JSON spellings at column 80",
        ),
        (
            line.replace('spellings ["invest-mine confirm", "`confirm"]', 'spellings "x"'),
            "the spellings are not a JSON array",
        ),
        (line + " x", f"more text after the record at column {len(line) + 1}"),
    ):
        with pytest.raises(ValueError) as e:
            co.parse_entry(bad)
        assert str(e.value) == msg, (bad, str(e.value))


def test_contract_checks_of_health_and_rebuild(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The test mode catches a health output that would not read back, and a rebuilt record that
    breaks precondition 1; with it off, neither check runs."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])
    f = tmp_path / "r.json"
    f.write_text(json.dumps(recs))
    real = co.report_backlog
    monkeypatch.setattr(co, "report_backlog", lambda d: co.Backlog(real(d).raw, "none"))
    with pytest.raises(AssertionError, match="block reads back"):
        co.health([str(f)])
    monkeypatch.setattr(co, "report_backlog", real)
    monkeypatch.setattr(co, "health_records", lambda d: ([], []))
    with pytest.raises(AssertionError, match="lines read back"):
        co.health([str(f)])
    monkeypatch.setenv("CONTRACT_CHECKS", "")
    assert co.health([str(f)]).endswith("\n```\n")
    monkeypatch.setattr(co, "report_backlog", lambda d: co.Backlog([{"name": 1}], "health", "x"))
    rep = tmp_path / "rep.md"
    rep.write_text("x\n")
    argv = ["map", "--repo", str(repo.root), "--target", "HEAD", "--report", str(rep)]
    assert run(argv)[0] == 1  # checks off: the bad record is an error item
    monkeypatch.setenv("CONTRACT_CHECKS", "1")
    with pytest.raises(ValueError, match="name missing"):
        run(argv)


def test_parse_entry_accepts_list_markers_and_trailing_space() -> None:
    for pre in ("", "- ", "* ", "   - ", "\t* "):
        assert co.parse_entry(pre + co.entry_line(GOOD) + " \t\r") == GOOD
    assert co.parse_entry(co.entry_line(GOOD).replace(":12 @", ":012 @")) == GOOD
    big = co.Record(GOOD.name, GOOD.search, GOOD.path, 10**9, GOOD.commit, GOOD.text)
    assert co.parse_entry(co.entry_line(big)) == big  # Hypothesis's shrunk case: 10 digits
    with pytest.raises(ValueError):
        co.parse_entry(co.entry_line(GOOD).replace(":12 @", ":" + "9" * 5000 + " @"))


def test_error_item_gives_its_record(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-12-01: an error item gives the record to keep (also when the backlog was rebuilt from
    3b-unread lines, which the reader cannot copy from a block); a bad record gives none."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])

    def boom(*_a: object) -> None:
        raise co.GitError("git diff exit 128: boom")

    monkeypatch.setattr(co, "name_status", boom)
    repo.write({"R.md": ["new", *BASE]})
    code, res = map_report(repo, report(tmp_path, c, recs, "removed"))
    items = res["items"]
    assert isinstance(items, list) and code == 1
    assert items[0]["status"] == "error" and items[0]["record"] == recs[0]
    _, res = map_(repo, [{"name": NAME}], tmp_path)
    items = res["items"]
    assert isinstance(items, list) and items[0]["status"] == "error" and "record" not in items[0]


def test_contract_check_sees_an_error_item_without_its_record(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])

    def boom(*_a: object) -> None:
        raise co.GitError("git diff exit 128: boom")

    monkeypatch.setattr(co, "name_status", boom)
    repo.write({"R.md": ["new", *BASE]})
    real = co.Item
    monkeypatch.setattr(co, "Item", lambda *a: real(*a[:6]))  # an Item that drops its record
    with pytest.raises(AssertionError):
        co.map_backlog(str(repo.root), "HEAD", list(recs), co.PATHSPEC)


def test_skill_writes_and_reads_the_section_with_the_helper() -> None:
    """Lesson L113: the steps these tests model are the skill's own words."""
    text = SKILL.read_text(encoding="utf-8")
    step = next(x for x in text.splitlines() if x.startswith("- **3b. The week"))
    health = next(x for x in text.splitlines() if x.startswith("<sources skipped"))
    assert "`python3 -I OUT/tools/carry_over.py health --backlog <file> ...`" in step
    assert "paste what it prints as it is" in step
    assert "rebuilds the records from the report's `3b-unread` lines" in step
    assert "Never edit the previous report." in step
    assert "Keep each `error` item's `record`" in step
    assert "exactly as `carry_over.py health` prints them" in health
    assert "lost.json" not in step and "Health entry names" not in step


NAMES = st.text(st.characters(blacklist_categories=("Cs",), blacklist_characters="\0"), min_size=1)
PARTS = st.text(
    st.characters(blacklist_categories=("Cs",), blacklist_characters="\0\n/"), min_size=1
).filter(lambda p: p != "..")
SPELL = st.text(
    st.characters(blacklist_categories=("Cs",), blacklist_characters="\0\n"), min_size=1
)


@settings(max_examples=int(os.environ.get("CARRY_EXAMPLES", "150")), deadline=None)
@given(
    name=NAMES,
    parts=st.lists(PARTS, min_size=1, max_size=3),
    line=st.integers(1, 10**12),
    commit=st.from_regex(r"\A[0-9a-f]{7,64}\Z"),
    search=st.lists(SPELL, min_size=1, max_size=4),
    text=st.text(max_size=90),
    marker=st.sampled_from(["", "- ", "* ", "  - "]),
)
def test_generated_entries_read_back(
    tmp_path_factory: pytest.TempPathFactory,
    name: str,
    parts: list[str],
    line: int,
    commit: str,
    search: list[str],
    text: str,
    marker: str,
) -> None:
    """Rule 19, postconditions 12 and 13: any record precondition 1 accepts reads back from its
    3b-unread line, and health's output reads back, block and lines alike."""
    rec = co.parse_record(
        {
            "name": name,
            "search": search,
            "path": "/".join(parts),
            "line": line,
            "commit": commit,
            "text": text,
        }
    )
    for kind, hit in (
        ("entry:name with space", " " in name),
        ("entry:path with space", " " in rec.path),
        ("entry:quote or backslash", any(c in name + rec.path + text for c in '"\\')),
        ("entry:carriage return", "\r" in text + name + rec.path),
        (
            "entry:separator in a field",
            any(w in name + rec.path + text for w in (" at ", " spellings ", " text ", "@", ":")),
        ),
        ("entry:non-ASCII", not (name + rec.path + text).isascii()),
    ):
        if hit:
            KINDS[kind] = KINDS.get(kind, 0) + 1
    assert co.parse_entry(marker + co.entry_line(rec)) == rec
    tmp = tmp_path_factory.mktemp("h")
    f = tmp / "r.json"
    f.write_text(json.dumps([co.record_json(rec)]))
    out = co.health([str(f)])
    assert out.isascii() and co.report_backlog(out).raw == [co.record_json(rec)]
    assert co.health_records(out) == ([co.record_json(rec)], [])


# --- generated edits (rule 19) -------------------------------------------------------------------

OPS = st.sampled_from(
    [
        "insert",
        "insert_name",
        "delete",
        "edit_keep",
        "edit_drop",
        "edit_add",
        "edit_respell",
        "move_within",
        "move_other",
        "rename",
        "rewrite_file",
        "new_file",
    ]
)
KINDS: dict[str, int] = {}
ALT = "invest_data.bundle"  # a second spelling of NAME in the generated edits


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
    It is recorded with two spellings, NAME and ALT. Random edits, one commit; "edit_respell"
    writes a line's NAME as ALT. If the tracked line still holds either spelling at the target,
    its location is among the result's locations; "mapped" only when it is unchanged; never
    "error" or "resync"."""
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
    recs = record(repo, c, [f"{tf}:{ti + 1}"], search=[NAME, ALT])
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
        elif op == "edit_respell" and lines:
            j = r % len(lines)
            lines[j] = (lines[j][0], lines[j][1].replace(NAME, ALT))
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
    if where and (NAME in where[0][2] or ALT in where[0][2]):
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


# --- ChatGPT review of 2026-12-02: unreadable lines next to a block that reads -------------------
# INV-PR71-004: a 3b-unread line that cannot be read was dropped when the block itself was read, so
# a passage missing from an emptied or partial block could vanish with exit 0. Optional O4: a lone
# mark (a line cut short to "3b-unread") is named too, and a commit must match in full: a trailing
# newline would split its 3b-unread line.

HEAD_LINES = (
    "# Invest docs audit\nMain at {c} (1 commits). Run: m, e, skill v3.3. U\n\n## Health\n\n"
)


def health_report(tmp: Path, c: str, lines: list[str], block: str) -> Path:
    """A report whose Health holds the given lines (from line 6 on) and then the given block."""
    rep = tmp / "report.md"
    rep.write_text(HEAD_LINES.format(c=c[:7]) + "\n".join(lines) + "\n\n" + block)
    return rep


@pytest.mark.parametrize("case", ["empty block", "partial block", "unreadable block"])
def test_unreadable_line_is_named_whether_the_block_reads_or_not(
    repo: Repo, tmp_path: Path, case: str
) -> None:
    """ChatGPT 2026-12-02 (INV-PR71-004): a readable empty block plus a cut-short line for a
    passage it lacks; a partial block plus an intact duplicate line and a cut-short one; an
    unreadable block with a recoverable line and a cut-short one. The cut-short line is named
    under unparsed (exit 1) in every case, and the duplicate is not added twice."""
    c = repo.write({"R.md": BASE})
    a, b = record(repo, c, ["R.md:30"]), record(repo, c, ["R.md:31"])
    _, sec, _ = health_cmd(tmp_path, a + b)
    line_a, line_b = [x for x in sec.split("\n") if x.startswith("- 3b-unread")]
    cut_b = line_b[: len(line_b) // 2]
    if case == "empty block":
        lines, body = [cut_b], "[]"
    elif case == "partial block":
        lines, body = [line_a, cut_b], json.dumps(a, indent=1)
    else:
        lines, body = [line_a, cut_b], json.dumps(a, indent=1)[:20]
    rep = health_report(tmp_path, c, lines, f"```json 3b-backlog\n{body}\n```\n")
    code, res = map_report(repo, rep)
    bad = 6 if case == "empty block" else 7
    unparsed = res["unparsed"]
    assert isinstance(unparsed, list) and [u["line"] for u in unparsed] == [bad]
    # cut inside the commit (columns 41 to 80 of 138): the token stops where " spellings " is due
    assert unparsed[0]["reason"] == "expected 'spellings' at column 70"
    assert code == 1 and "lines_added" not in res
    if case == "empty block":
        assert res["source"] == "block" and res["items"] == []
    else:
        assert res["source"] == ("block" if case == "partial block" else "health")
        assert len(res["items"]) == 1 and locs(res) == [("R.md", 30)]  # type: ignore[arg-type]


@pytest.mark.parametrize("mark", ["- 3b-unread", "- 3b-unread \r", "3b-unread", "> 1. 3b-unread\t"])
@pytest.mark.parametrize("with_block", [True, False])
def test_lone_mark_is_named(repo: Repo, tmp_path: Path, mark: str, with_block: bool) -> None:
    """O4: a line cut short down to its mark is named, with the block read or rebuilt."""
    c = repo.write({"R.md": BASE})
    rep = health_report(tmp_path, c, [mark], "```json 3b-backlog\n[]\n```\n" if with_block else "")
    code, res = map_report(repo, rep)
    assert code == 1 and res["items"] == []
    assert res["source"] == ("block" if with_block else "health")
    assert res["unparsed"] == [{"line": 6, "reason": "no record after the 3b-unread mark"}]


def test_words_that_only_look_like_a_mark_are_not_entries(repo: Repo, tmp_path: Path) -> None:
    """Control: prose about the lines, or a longer word, is neither an entry nor unparsed."""
    c = repo.write({"R.md": BASE})
    lines = ["- 3b-unreadable passages: none", "the `3b-unread` lines and the block", "3b-unread-x"]
    rep = health_report(tmp_path, c, lines, "```json 3b-backlog\n[]\n```\n")
    code, res = map_report(repo, rep)
    assert code == 0 and res["source"] == "block" and res["unparsed"] == [] and res["items"] == []


def test_commit_must_match_in_full(repo: Repo, tmp_path: Path) -> None:
    """O4: a commit with a trailing newline (which "$" in re.match lets through), another
    character, a leading space or capitals breaks precondition 1 everywhere: parse_record,
    health (exit 2, so no line is split) and map (a bad record)."""
    c = repo.write({"R.md": BASE})
    good = record(repo, c, ["R.md:30"])[0]
    for bad in (c[:12] + "\n", c[:12] + "x", " " + c[:12], c[:12].upper()):
        obj = {**good, "commit": bad}
        with pytest.raises(ValueError) as e:
            co.parse_record(obj)
        assert str(e.value) == "commit is not a hex id"
        code, out, err = health_cmd(tmp_path, [obj])
        assert code == 2 and out == "" and "record 0: commit is not a hex id" in err, bad
        code, res = map_(repo, [obj], tmp_path)
        assert code == 1 and status(res) == "error" and "record" not in res["items"][0]  # type: ignore[index]


def test_hand_written_record_round_trips(repo: Repo, tmp_path: Path) -> None:
    """O4 control: a record written by hand as JSON (one spelling as a string, an abbreviated
    commit), not by record, reads back from health's line and block as the same record, and
    map finds its line with the block read and with it removed."""
    c = repo.write({"R.md": BASE})
    hand = json.loads(
        '{"name": "`bundle.py`", "search": "`bundle.py`", "path": "R.md", "line": 30,'
        f' "commit": "{c[:12]}", "text": "A uses `bundle.py` here"}}'
    )
    want = {**hand, "search": ["`bundle.py`"]}
    code, sec, err = health_cmd(tmp_path, [hand])
    assert code == 0 and err == ""
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    assert co.record_json(co.parse_entry(line)) == want
    assert co.report_backlog(sec).raw == [want] and co.health_records(sec) == ([want], [])
    for damage in ("", "removed"):
        code, res = map_report(repo, report(tmp_path, c, [hand], damage))
        assert code == 0 and res["unparsed"] == [] and status(res) == "mapped"
        assert locs(res) == [("R.md", 30)]


@pytest.mark.parametrize(
    "change,msg",
    [
        (None, "record is not an object"),
        ({"path": 5}, "path missing or not a string"),
        ({"commit": None}, "commit missing or not a string"),
        ({"name": "a\0b"}, "name has a NUL"),
        ({"path": "a\0b"}, "path has a NUL"),
        ({"name": "a\ud800b"}, "name cannot be passed to git"),
        ({"path": "a\ud800b"}, "path cannot be passed to git"),
    ],
)
def test_bad_record_messages(change: dict[str, object] | None, msg: str) -> None:
    """The reason a bad record gives (printed in its error item) names the field exactly."""
    good = co.record_json(GOOD)
    obj: object = ["not", "an", "object"] if change is None else {**good, **change}
    with pytest.raises(ValueError) as e:
        co.parse_record(obj)
    assert str(e.value) == msg


# --- blind second review of 2026-12-02 ------------------------------------------------------------


@pytest.mark.parametrize("sep", ["", " ", "\x0c"])
@pytest.mark.parametrize("block", ["[]", "unreadable"])
def test_mark_without_its_space_is_named(repo: Repo, tmp_path: Path, sep: str, block: str) -> None:
    """A full record whose space after the mark was lost or became a non-breaking space is
    named under unparsed, next to an empty block or an unreadable one, never dropped."""
    c = repo.write({"R.md": BASE})
    _, sec, _ = health_cmd(tmp_path, record(repo, c, ["R.md:30"]))
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    body = "[]" if block == "[]" else "[{"
    rep = health_report(
        tmp_path,
        c,
        [line.replace("3b-unread ", "3b-unread" + sep)],
        f"```json 3b-backlog\n{body}\n```\n",
    )
    code, res = map_report(repo, rep)
    assert code == 1 and res["items"] == []
    assert [u["line"] for u in res["unparsed"]] == [6]  # type: ignore[union-attr]


def test_text_ending_in_the_mark_reads_back_clean(repo: Repo, tmp_path: Path) -> None:
    """A passage whose saved text ends in "3b-unread ": health's block line is a JSON string,
    not an entry, so health's output reads back with nothing unparsed (exit 0)."""
    c = repo.write({"R.md": [*PAD, "C uses `bundle.py` 3b-unread ", "end"]})
    recs = record(repo, c, ["R.md:30"])
    code, sec, err = health_cmd(tmp_path, recs)
    assert code == 0 and err == ""
    assert co.health_records(sec) == (recs, [])
    rep = health_report(tmp_path, c, [], sec)
    code, res = map_report(repo, rep)
    assert code == 0 and res["unparsed"] == [] and status(res) == "mapped"


def test_line_numbers_ignore_a_lone_carriage_return(repo: Repo, tmp_path: Path) -> None:
    """A lone CR earlier in the report does not shift unparsed or lines_added numbers: they are
    the file's LF lines, as sed -n and git grep -n count them."""
    c = repo.write({"R.md": BASE})
    _, sec, _ = health_cmd(tmp_path, record(repo, c, ["R.md:30"]))
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    rep = tmp_path / "cr.md"
    rep.write_bytes(
        (
            HEAD_LINES.format(c=c[:7])
            + 'Says "pad 3\r" here\n'
            + line[:40]
            + "\n"
            + line
            + "\n\n```json 3b-backlog\n[]\n```\n"
        ).encode()
    )
    code, res = map_report(repo, rep)
    assert code == 1 and [u["line"] for u in res["unparsed"]] == [7]  # type: ignore[union-attr]
    assert res["lines_added"] == [8]
    raw = rep.read_bytes().split(b"\n")
    assert raw[6].startswith(b"- 3b-unread") and raw[7] == line.encode()


@pytest.mark.parametrize("loc", ["R.md:³", "R.md:" + "1" * 5000])
def test_record_location_not_ascii_digits_is_exit_2(repo: Repo, loc: str) -> None:
    """Postcondition 10: a location that is not PATH:LINE is exit 2, never a traceback."""
    c = repo.write({"R.md": BASE})
    code, out, err = run(
        ["record", "--repo", str(repo.root), "--commit", c, f"--name={NAME}", "--", loc]
    )
    assert code == 2 and out == "" and "not PATH:LINE" in err


@pytest.mark.parametrize("loc", ["R.md:+30", "R.md: 30", "R.md:3_0", "R.md:30 "])
def test_record_location_only_plain_digits(repo: Repo, loc: str) -> None:
    """int() would read these as 30; a location's line is plain ASCII digits only (exit 2)."""
    c = repo.write({"R.md": BASE})
    code, out, err = run(
        ["record", "--repo", str(repo.root), "--commit", c, f"--name={NAME}", "--", loc]
    )
    assert (code, out, err) == (2, "", f"carry_over.py: not PATH:LINE: {loc!r}\n")


@pytest.mark.parametrize(
    "name,loc,msg",
    [
        ("", "R.md:30", "the name is empty"),
        ("a\0b", "R.md:30", "name has a NUL"),
        ("a\ud800b", "R.md:30", "name cannot be passed to git"),
        (NAME, "R.md:1", "R.md:1 holds none of ['`bundle.py`'] at {c}"),
    ],
)
def test_record_error_messages(repo: Repo, name: str, loc: str, msg: str) -> None:
    """record's refusals (exit 2) say exactly what is wrong, with the commit to 12 digits."""
    c = repo.write({"R.md": BASE})
    code, out, err = run(
        ["record", "--repo", str(repo.root), "--commit", c, f"--name={name}", "--", loc]
    )
    assert (code, out, err) == (2, "", f"carry_over.py: {msg.format(c=c[:12])}\n")


@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"])
def test_report_line_endings_read_the_same(repo: Repo, tmp_path: Path, eol: str) -> None:
    """A report saved with LF, CRLF or (old Mac) CR line ends gives the same backlog, the same
    unparsed line number and the same exit."""
    c = repo.write({"R.md": BASE})
    _, sec, _ = health_cmd(tmp_path, record(repo, c, ["R.md:30"]))
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    text = HEAD_LINES.format(c=c[:7]) + line[:40] + "\n" + sec
    rep = tmp_path / "eol.md"
    rep.write_bytes(text.replace("\n", eol).encode())
    code, res = map_report(repo, rep)
    assert code == 1 and res["source"] == "block" and locs(res) == [("R.md", 30)]
    assert [u["line"] for u in res["unparsed"]] == [6]  # type: ignore[union-attr]


# --- ChatGPT review of 2026-12-03: the read block's own lines, and fences with longer labels ------
# INV-PR71-005: a block written as compact JSON on one line, holding a text that ends in
# "3b-unread ", was scanned as a report line and named under unparsed (exit 1). INV-PR71-006: a
# fence labelled "json 3b-backlog-example" counted as a 3b-backlog fence, so a good block was
# called unreadable and a report holding only the block lost its backlog.

LAYOUTS = {
    "pretty": lambda recs: json.dumps(recs, indent=1),
    "compact": lambda recs: json.dumps(recs),
    "tight": lambda recs: json.dumps(recs, separators=(",", ":")),
}


@pytest.mark.parametrize("layout", list(LAYOUTS))
@pytest.mark.parametrize("bad_row", [False, True])
def test_block_in_any_json_layout_is_not_scanned(
    repo: Repo, tmp_path: Path, layout: str, bad_row: bool
) -> None:
    """ChatGPT 2026-12-03 (INV-PR71-005): health's round trip with the block in each JSON layout
    and, outside it, a cut-short row: only that row is named, never a line of the block."""
    c = repo.write({"R.md": [*PAD, "C uses `bundle.py` 3b-unread ", "end"]})
    recs = record(repo, c, ["R.md:30"])
    _, sec, _ = health_cmd(tmp_path, recs)
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    lines = [line, line[:40]] if bad_row else [line]
    block = f"```json 3b-backlog\n{LAYOUTS[layout](recs)}\n```\n"
    code, res = map_report(repo, health_report(tmp_path, c, lines, block))
    assert res["source"] == "block" and status(res) == "mapped" and len(res["items"]) == 1  # type: ignore[arg-type]
    if bad_row:
        assert code == 1 and [u["line"] for u in res["unparsed"]] == [7]  # type: ignore[union-attr]
    else:
        assert code == 0 and res["unparsed"] == []


@pytest.mark.parametrize(
    "other,source,problem",
    [
        ("", "block", None),  # control: the block alone
        ('```json 3b-backlog-example\n[{"x": 1}]\n```\n', "block", None),
        ("```json 3b-backlog_v2\n[]\n```\n", "block", None),
        ("~~~JSON 3b-backlog.old\n[]\n~~~\n", "block", None),
        (None, "health", "the report has more than one 3b-backlog block"),  # the marker twice
        (
            "```json 3b-backlog extra\n[]\n```\n",
            "health",
            "the report has a 3b-backlog fence this script cannot read, or no closing fence",
        ),
    ],
)
def test_only_the_full_label_is_a_backlog_fence(
    repo: Repo, tmp_path: Path, other: str | None, source: str, problem: str | None
) -> None:
    """ChatGPT 2026-12-03 (INV-PR71-006): a report holding only the block (no 3b-unread lines)
    keeps its backlog next to a fence with a longer label; a real second marker, or the marker
    with other text after it, still makes the block one that cannot be read, and the records of
    each block that reads are still kept, once (blind review of that fix)."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])
    block = f"```json 3b-backlog\n{json.dumps(recs, indent=1)}\n```\n"
    extra = block if other is None else other
    code, res = map_report(repo, health_report(tmp_path, c, [], extra + "\n" + block))
    assert code == 0 and res["source"] == source and res["unparsed"] == []
    assert res.get("block_problem") == problem and locs(res) == [("R.md", 30)]
    assert len(res["items"]) == 1  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "case",
    [
        "two blocks",
        "lines and two blocks",
        "lines and a hand-written block",
        "a broken block",
        "a broken block first",
        "bad records",
        "compact",
    ],
)
def test_blocks_that_read_keep_their_records(repo: Repo, tmp_path: Path, case: str) -> None:
    """Blind review of the 2026-12-03 fix: when the blocks cannot be used as one (two markers),
    the records of each block that reads still join the lines' records, each once (a record
    written by hand compared as read), and the lines of those blocks are not scanned; a bad
    record goes to map as an error item. Some cases come from mutation testing."""
    c = repo.write({"R.md": [*PAD, A, "B uses `bundle.py` 3b-unread ", "end"]})
    r30, r31 = record(repo, c, ["R.md:30", "R.md:31"])
    _, sec, _ = health_cmd(tmp_path, [r30])
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))

    def fence(body: object) -> str:
        text = json.dumps(body, indent=None if case == "compact" else 1)
        return f"```json 3b-backlog\n{text}\n```\n"

    broken = "```json 3b-backlog\n[{\n```\n"
    lines, first, second, want, extra = [], fence([r30]), fence([r31]), [30, 31], 2
    if case == "lines and two blocks":
        lines, first, second, extra = [line], fence([r30, r31]), fence([r31, r30]), 1
    elif case == "lines and a hand-written block":
        hand = {**r30, "search": NAME}  # one spelling as a string: the same record once read
        lines, first, second, extra = [line], fence([hand, r31]), fence([r31, hand]), 1
    elif case == "a broken block":
        second, want, extra = broken, [30], 1
    elif case == "a broken block first":
        first, second, want, extra = broken, fence([r30, r31]), [30, 31], 2
    elif case == "bad records":
        second, extra = fence([r31, {"name": "x"}, {"name": "y"}]), 4
    elif case == "compact":
        first = second = fence([r30, r31])
    rep = health_report(tmp_path, c, lines, first + "\n" + second)
    assert co.report_backlog(rep.read_text()).from_blocks == extra
    code, res = map_report(repo, rep)
    assert res["source"] == "health" and res["unparsed"] == []
    assert res["block_problem"] == "the report has more than one 3b-backlog block"
    items = res["items"]
    assert isinstance(items, list)
    got = [it["locations"][0]["line"] for it in items if it["status"] != "error"]
    assert got == want
    if case == "bad records":
        assert code == 1 and [it["status"] for it in items] == ["mapped"] * 2 + ["error"] * 2
    else:
        assert code == 0 and len(items) == len(want)


@pytest.mark.parametrize("bad_first", [True, False])
def test_a_bad_copy_never_hides_a_good_record(repo: Repo, tmp_path: Path, bad_first: bool) -> None:
    """ChatGPT 2026-12-04 (INV-PR71-007): two blocks hold the same record, one copy with
    "line": true for 1 (equal in Python, rejected by precondition 1). In either order the good
    record is mapped once and the bad copy is an error item; two good copies stay one item."""
    c = repo.write({"R.md": [A, *PAD, "end"]})
    (good,) = record(repo, c, ["R.md:1"])
    bad = {**good, "line": True}
    blocks = [bad, good] if bad_first else [good, bad]
    text = "".join(f"```json 3b-backlog\n{json.dumps([b], indent=1)}\n```\n\n" for b in blocks)
    code, res = map_report(repo, health_report(tmp_path, c, [], text))
    assert res["source"] == "health" and res["unparsed"] == []
    items = res["items"]
    assert isinstance(items, list)
    got = sorted((it["status"], it.get("reason", "")[:10]) for it in items)
    assert code == 1 and got == [("error", "bad record"), ("mapped", "")]
    assert [it["locations"] for it in items if it["status"] == "mapped"] == [
        [{"path": "R.md", "line": 1, "text": A}]
    ]
    twice = f"```json 3b-backlog\n{json.dumps([good])}\n```\n\n" * 2  # control: two good copies
    code, res = map_report(repo, health_report(tmp_path, c, [], twice))
    assert code == 0 and len(res["items"]) == 1 and status(res) == "mapped"  # type: ignore[arg-type]
    # the same bad value with its keys in another order is one value (mutation testing)
    turned = dict(reversed(list(bad.items())))
    both = "".join(f"```json 3b-backlog\n{json.dumps([b])}\n```\n\n" for b in (bad, turned))
    code, res = map_report(repo, health_report(tmp_path, c, [], both))
    assert code == 1 and [it["status"] for it in res["items"]] == ["error"]  # type: ignore[union-attr]


@pytest.mark.parametrize("order", ["unclosed first", "unclosed last", "closed broken first"])
def test_an_unclosed_fence_does_not_hide_a_whole_block(
    repo: Repo, tmp_path: Path, order: str
) -> None:
    """ChatGPT 2026-12-04 (INV-PR71-008): an opening fence left without its closing fence, before
    or after a whole block, in a report with no 3b-unread lines: each opening line is tried on
    its own, so the whole block's records survive; a closed broken block is the control."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30", "R.md:31"])
    whole = f"```json 3b-backlog\n{json.dumps(recs, indent=1)}\n```\n"
    cut = "```json 3b-backlog\n[{\n" + ("```\n" if order == "closed broken first" else "")
    text = whole + "\n" + cut if order == "unclosed last" else cut + "\n" + whole
    code, res = map_report(repo, health_report(tmp_path, c, [], text))
    problem = (
        "the report has more than one 3b-backlog block"
        if order == "closed broken first"
        else "the report has a 3b-backlog fence this script cannot read, or no closing fence"
    )
    assert code == 0 and res["source"] == "health" and res["block_problem"] == problem
    assert res["unparsed"] == [] and [locs(res, i) for i in (0, 1)] == [
        [("R.md", 30)],
        [("R.md", 31)],
    ]


@pytest.mark.parametrize(
    "obj,name,search",
    [
        ({"search": [NAME, "", 5, NAME, "`b"]}, NAME, [NAME, "`b"]),
        ({"search": "`b"}, NAME, ["`b"]),
        ({"search": 5}, NAME, [NAME]),
        ({"search": ["a\nb", "x\0", "\ud800", "`b"]}, NAME, ["`b"]),
        ({"search": ["a\nb"]}, NAME, [NAME]),
        ({"name": "a\nb"}, "a\nb", []),
        ({"name": "a\0b"}, None, None),
        ({"name": "\ud800"}, None, None),
        ({"name": ""}, None, None),
        ({"name": 5}, None, None),
        ([NAME], None, None),
    ],
)
def test_a_bad_record_still_gives_its_name(
    repo: Repo, tmp_path: Path, obj: object, name: str | None, search: list[str] | None
) -> None:
    """ChatGPT 2026-12-04 (plausible follow-up): a block-only record missing its line is an error
    item that still gives its name and spellings, so the reader can search the name again; a
    value with no usable name gives none. Blind review: only a name git can be given and only
    spellings precondition 1 accepts are given, the name alone when none is left."""
    c = repo.write({"R.md": BASE})
    base = {"name": NAME, "path": "R.md", "commit": c, "text": ""}
    bad = {**base, **obj} if isinstance(obj, dict) else obj
    code, res = map_(repo, [bad], tmp_path)
    items = res["items"]
    assert isinstance(items, list) and code == 1 and items[0]["status"] == "error"
    assert items[0].get("name") == name and items[0].get("search") == search
    assert "record" not in items[0] and items[0]["reason"].startswith("bad record: ")


def test_only_the_block_lines_are_skipped(repo: Repo, tmp_path: Path) -> None:
    """Mutation testing, 2026-12-03: the lines skipped are the block's own, counted from the
    report's first line even when that line is blank, so cut-short rows right before the opening
    fence, right after the closing fence and further down are each named."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])
    _, sec, _ = health_cmd(tmp_path, recs)
    line = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))
    block = f"```json 3b-backlog\n{json.dumps(recs, indent=1)}\n```"
    n = block.count("\n")
    rep = tmp_path / "report.md"
    rep.write_text(
        "\n" + HEAD_LINES.format(c=c[:7]) + "\n".join([line[:40], block, line[:41], "", line[:42]])
    )
    code, res = map_report(repo, rep)
    assert code == 1 and res["source"] == "block" and len(res["items"]) == 1  # type: ignore[arg-type]
    assert [u["line"] for u in res["unparsed"]] == [7, 9 + n, 11 + n]  # type: ignore[union-attr]


@pytest.mark.parametrize("layout", list(LAYOUTS))
@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_rows_touching_the_read_block_are_still_named(
    repo: Repo, tmp_path: Path, layout: str, eol: str
) -> None:
    """Blind review of the 2026-12-03 fix: only the block's own lines are skipped. A cut-short row
    on the line right before the opening fence and one right after the closing fence (no blank
    line between) are both named, with their own line numbers, in each layout and line end."""
    c = repo.write({"R.md": [*PAD, "C uses `bundle.py` 3b-unread ", "end"]})
    recs = record(repo, c, ["R.md:30"])
    _, sec, _ = health_cmd(tmp_path, recs)
    cut = next(x for x in sec.split("\n") if x.startswith("- 3b-unread"))[:40]
    body = LAYOUTS[layout](recs).split("\n")
    lines = [cut, "```json 3b-backlog", *body, "```", cut]
    rep = tmp_path / "report.md"
    text = HEAD_LINES.format(c=c[:7]) + "\n".join(lines) + "\n"
    rep.write_bytes(text.replace("\n", eol).encode())
    code, res = map_report(repo, rep)
    assert res["source"] == "block" and status(res) == "mapped"  # type: ignore[arg-type]
    assert code == 1 and [u["line"] for u in res["unparsed"]] == [6, 5 + len(lines)]  # type: ignore[union-attr]


ROW = "| `invest-mine confirm` | step |"


def unread_lines(tmp: Path, recs: list[dict[str, object]]) -> list[str]:
    _, sec, _ = health_cmd(tmp, recs)
    return [x for x in sec.split("\n") if x.startswith("- 3b-unread")]


def backlog_fence(recs: list[dict[str, object]]) -> str:
    return f"```json 3b-backlog\n{json.dumps(recs, indent=1)}\n```\n"


@pytest.mark.parametrize(
    "case",
    [
        "two blocks, narrow first",
        "two blocks, wide first",
        "block narrow, line wide",
        "block wide, lines narrow",
        "backlog, narrow first",
        "two identical blocks",
    ],
)
def test_records_of_one_name_carry_every_spelling(repo: Repo, tmp_path: Path, case: str) -> None:
    """ChatGPT 2026-12-05 (INV-PR71-009): two records of one passage, one with the alias
    `confirm the other lacks, in either order and either recovery mode: check_order lists the
    passage once, and it and every other passage of the name carry both spellings, so the
    passage the cap leaves unread is recorded again with both and a later rewrite to the alias
    alone is changed, not closed. Two identical copies stay one record each (control)."""
    c = repo.write({"README.md": [ROW] * 21})
    narrow = record(repo, c, [f"README.md:{i}" for i in range(1, 22)], name=FULL, search=[FULL])
    (wide,) = record(repo, c, ["README.md:21"], name=FULL, search=FAMILY)
    lines: list[str] = []
    if case.startswith("two blocks"):
        first, second = ([wide], narrow) if "wide first" in case else (narrow, [wide])
        text = backlog_fence(first) + "\n" + backlog_fence(second)
    elif case == "block narrow, line wide":
        lines, text = unread_lines(tmp_path, [wide]), backlog_fence(narrow)
    elif case == "block wide, lines narrow":
        lines, text = unread_lines(tmp_path, narrow), backlog_fence([wide])
    elif case == "two identical blocks":
        text = backlog_fence(narrow) + "\n" + backlog_fence(narrow)
    if case.startswith("backlog"):
        code, res = map_(repo, [*narrow, wide], tmp_path)
    else:
        code, res = map_report(repo, health_report(tmp_path, c, lines, text))
    want = [FULL] if case == "two identical blocks" else FAMILY
    order = res["check_order"]
    assert isinstance(order, list) and code == 0 and res.get("unparsed", []) == []
    assert sorted(o["line"] for o in order) == list(range(1, 22))  # each passage once
    assert all(o["name"] == FULL and o["search"] == want for o in order), order
    if case == "two identical blocks":
        assert len(res["items"]) == 21  # type: ignore[arg-type]
        return
    # the cap of 20 leaves one passage unread: record it again with check_order's spellings,
    # then rewrite its line to the alias alone
    (left,) = order[20:]
    again = record(repo, c, [f"README.md:{left['line']}"], left["name"], left["search"])
    rows = [ROW] * 21
    rows[left["line"] - 1] = "| `confirm --run R1` | step |"
    repo.write({"README.md": rows})
    code, res = map_report(repo, report(tmp_path, c, again))
    assert code == 0 and res["source"] == "block" and status(res) == "changed", res
    assert locs(res) == [("README.md", left["line"])]
    assert [o["search"] for o in res["check_order"]] == [FAMILY]  # type: ignore[union-attr]


# --- ChatGPT review of 2026-12-06: an alias another record holds, on the first map ---------------
# INV-PR71-011: map looked for a changed passage's successor with only its own record's spellings,
# so a passage rewritten to an alias only another record of its name held was closed on the first
# map, before check_order could carry the union forward.

ROW_A = "| `invest-mine confirm` | first step |"
ROW_B = "| `invest-mine confirm` | second step |"
ROW_B_ALIAS = "| `confirm --run R1` | second step |"  # the alias `confirm, not the full name


def item(res: dict[str, object], i: int) -> dict[str, object]:
    items = res["items"]
    assert isinstance(items, list)
    got: dict[str, object] = items[i]
    return got


@pytest.mark.parametrize(
    "case",
    [
        "backlog, A first",
        "backlog, B first",
        "block, A first",
        "block, B first",
        "health lines, A first",
        "health lines, B first",
        "B holds the alias too",
        "no record holds the alias",
        "B's saved line holds only the alias",
    ],
)
def test_alias_of_another_record_is_followed_on_the_first_map(
    repo: Repo, tmp_path: Path, case: str
) -> None:
    """ChatGPT 2026-12-06 (INV-PR71-011): rows A and B of one name; A holds the full name and the
    alias `confirm, B the full name alone. A commit rewrites B to the alias before the first map,
    with no added line holding the full name. In either record order and every source, A is mapped,
    B is changed at its own line, and check_order lists each once with both spellings. Controls:
    B holds the alias itself (changed); no record holds it (closed); and a record's saved line is
    checked with its own spellings only, so a line holding only another record's alias is resync."""
    pad = [f"pad {i}" for i in range(3)]
    c = repo.write({"README.md": [ROW_A, *pad, ROW_B]})
    a_search = [FULL] if case == "no record holds the alias" else FAMILY
    (a,) = record(repo, c, ["README.md:1"], name=FULL, search=a_search)
    if case == "B's saved line holds only the alias":
        c2 = repo.write({"README.md": [ROW_A, *pad, ROW_B_ALIAS]})
        (b,) = record(repo, c2, ["README.md:5"], name=FULL, search=FAMILY)
        b = {**b, "search": [FULL]}  # edited by hand: its own spellings miss its line
        pair: list[object] = [a, b]
        code, res = map_(repo, pair, tmp_path)
        assert code == 0 and [status(res, i) for i in (0, 1)] == ["mapped", "resync"], res
        assert item(res, 1)["reason"] == "the record does not match its commit"
        return
    b_search = FAMILY if case == "B holds the alias too" else [FULL]
    (b,) = record(repo, c, ["README.md:5"], name=FULL, search=b_search)
    repo.write({"README.md": [ROW_A, *pad, ROW_B_ALIAS]})
    recs = [b, a] if "B first" in case else [a, b]
    if case.startswith("block"):
        code, res = map_report(repo, report(tmp_path, c, recs))
        assert res["source"] == "block"
    elif case.startswith("health lines"):
        code, res = map_report(repo, health_report(tmp_path, c, unread_lines(tmp_path, recs), ""))
        assert res["source"] == "health" and res["unparsed"] == []
    else:
        code, res = map_(repo, list(recs), tmp_path)
    ia, ib = (1, 0) if "B first" in case else (0, 1)
    assert code == 0 and status(res, ia) == "mapped" and locs(res, ia) == [("README.md", 1)], res
    order = res["check_order"]
    assert isinstance(order, list)
    if case == "no record holds the alias":
        assert status(res, ib) == "closed", res
        assert [(o["line"], o["search"]) for o in order] == [(1, [FULL])], order
        return
    assert status(res, ib) == "changed" and locs(res, ib) == [("README.md", 5)], res
    assert [(o["name"], o["path"], o["line"]) for o in order] == [
        (FULL, "README.md", 1),
        (FULL, "README.md", 5),
    ], order
    assert all(o["search"] == FAMILY for o in order), order


def test_a_bad_records_spellings_do_not_widen_its_name(repo: Repo, tmp_path: Path) -> None:
    """Blind review of 2026-12-06: only records that meet precondition 1 give a name its
    spellings. A bad record (its line a boolean) holding the alias next to B, rewritten to the
    alias before the first map: B is closed, and the error item hands the alias to the reader,
    who searches it again (step 3b)."""
    pad = [f"pad {i}" for i in range(3)]
    c = repo.write({"README.md": [ROW_A, *pad, ROW_B]})
    (a,) = record(repo, c, ["README.md:1"], name=FULL, search=FAMILY)
    (b,) = record(repo, c, ["README.md:5"], name=FULL, search=[FULL])
    repo.write({"README.md": [ROW_A, *pad, ROW_B_ALIAS]})
    bad: list[object] = [{**a, "line": True}, b]
    code, res = map_(repo, bad, tmp_path)
    assert code == 1 and [status(res, i) for i in (0, 1)] == ["error", "closed"], res
    assert item(res, 0)["search"] == FAMILY and res["check_order"] == [], res


def test_changed_lines_hold_a_spelling_as_text_not_as_bytes(repo: Repo, tmp_path: Path) -> None:
    """Blind review of 2026-12-06: a spelling that is an undecodable byte (precondition 1 lets it
    through) matches inside a valid character for git grep -F, but not for names_any, which record
    and the test mode use. map must not call such a line changed: record would refuse it, and with
    CONTRACT_CHECKS=1 the run would stop on an assertion."""
    (repo.root / "R.md").write_bytes(b"pad\nname \xc3x here\n")
    c = repo.write({})
    rec: list[object] = [
        {
            "name": "N",
            "search": ["\udcc3"],
            "path": "R.md",
            "line": 2,
            "commit": c,
            "text": "name \udcc3x here",
        }
    ]
    (repo.root / "R.md").write_bytes(b"pad\nname \xc3\xa9 here\n")  # valid UTF-8 now
    repo.write({})
    code, res = map_(repo, rec, tmp_path)  # conftest sets CONTRACT_CHECKS=1
    assert code == 0 and status(res) == "closed" and res["check_order"] == [], res


def test_each_resync_and_closed_reason_is_stated(repo: Repo, tmp_path: Path) -> None:
    """Mutation testing of 2026-12-06: each reason map gives a resync or closed item, which the
    reader reports under Health, is the one for its cause."""
    c = repo.write({"R.md": BASE, "runs/x.md": [A]})
    sh(repo.root, "checkout", "-q", "-b", "side")
    side = repo.write({"S.md": [B]})
    sh(repo.root, "checkout", "-q", "main")
    repo.write({"R.md": [*PAD, B, "end"]})  # A removed; nothing added names the name

    def rec(path: str, line: int, commit: str, text: str) -> dict[str, object]:
        return {"name": NAME, "search": [NAME], "path": path, "line": line, "commit": commit,
                "text": text}  # fmt: skip

    cases = {
        "the saved commit is not in this clone": rec("R.md", 30, "0123abc" * 5 + "01234", A),
        "the saved commit is not an ancestor of the target": rec("S.md", 1, side, B),
        "the path does not exist at the saved commit": rec("nope.md", 1, c, A),
        "the line does not exist at the saved commit": rec("R.md", 99, c, A),
        "the path is not one of the searched Markdown files at the commit": rec(
            "runs/x.md", 1, c, A
        ),
        "the line was changed or removed and no added line names it": rec("R.md", 30, c, A),
    }
    code, res = map_(repo, list(cases.values()), tmp_path)
    got = [(item(res, i)["status"], item(res, i)["reason"]) for i in range(len(cases))]
    want = [("closed" if "removed" in r else "resync", r) for r in cases]
    assert code == 0 and got == want, got


MARKERS = {
    "dash": ("- ", "health"),
    "star": ("* ", "health"),
    "plus": ("+ ", "health"),
    "number dot": ("1. ", "health"),
    "number paren": ("12) ", "health"),
    "dash tab": ("-\t", "health"),
    "quoted item": ("> - ", "health"),
    "nested items": ("  - 1. ", "health"),
    "quote in item": ("- > ", "health"),
    "dash, no space": ("-", "block"),  # not a list item, so not a fence (control)
    "number, no space": ("1.", "block"),  # the same (mutation testing)
    "indented": ("  ", "block"),  # an indented block is read (control)
}


@pytest.mark.parametrize("kind", list(MARKERS))
@pytest.mark.parametrize("ordinary", [False, True], ids=["empty block", "block with a record"])
def test_a_backlog_fence_after_a_list_marker_is_flagged(
    repo: Repo, tmp_path: Path, kind: str, ordinary: bool
) -> None:
    """ChatGPT 2026-12-05 (INV-PR71-010): a block opened right after a list marker, next to an
    ordinary block, in a report with no 3b-unread lines, is a fence the script cannot read: the
    rebuild runs and says so, and the ordinary block's records are kept. An indented block is
    read, and a dash with no space after it is no list marker (controls)."""
    marker, source = MARKERS[kind]
    c = repo.write({"R.md": BASE})
    r30, r31 = record(repo, c, ["R.md:30", "R.md:31"])
    body = "\n".join("  " + x for x in json.dumps([r30], indent=1).split("\n"))
    listed = f"{marker}```json 3b-backlog\n{body}\n  ```\n"
    plain = backlog_fence([r31] if ordinary else [])
    text = listed if kind == "indented" else listed + "\n" + plain
    code, res = map_report(repo, health_report(tmp_path, c, [], text))
    assert code == 0 and res["source"] == source and res["unparsed"] == [], res
    items = res["items"]
    assert isinstance(items, list)
    got = [it["locations"][0]["line"] for it in items]
    if source == "health":
        problem = "the report has a 3b-backlog fence this script cannot read, or no closing fence"
        assert res["block_problem"] == problem and got == ([31] if ordinary else [])
    elif kind == "indented":
        assert got == [30]
    else:  # the line is prose: the ordinary block is the backlog
        assert got == ([31] if ordinary else [])


@pytest.mark.parametrize(
    "case",
    [
        "listed fence",
        "listed fence, blank first line",
        "unclosed fence",
        "closed broken block",
        "four backticks",
        "not an array",
        "two good blocks",
        "no block",
        "one block",
    ],
)
def test_unread_fences_name_each_block_not_read(repo: Repo, tmp_path: Path, case: str) -> None:
    """Blind review of the 2026-12-05 fix: a block the script cannot read can hold passages of a
    name an item already gives, so the reader reads each such block by hand; with health,
    unread_fences gives the report line of every fence naming 3b-backlog whose block was not
    read, and only those ([] when every block read)."""
    c = repo.write({"R.md": BASE})
    r30, r31 = record(repo, c, ["R.md:30", "R.md:31"])
    body = "\n".join("  " + x for x in json.dumps([r30], indent=1).split("\n"))
    other = {
        "listed fence": f"- ```json 3b-backlog\n{body}\n  ```\n",
        "listed fence, blank first line": f"- ```json 3b-backlog\n{body}\n  ```\n",
        "unclosed fence": "```json 3b-backlog\n[{\n",
        "closed broken block": "```json 3b-backlog\n[{\n```\n",
        "four backticks": f"````json 3b-backlog\n{json.dumps([r30])}\n````\n",
        "not an array": "```json 3b-backlog\n{}\n```\n",
        "two good blocks": backlog_fence([r30]),
        "no block": "",
        "one block": "",
    }[case]
    lines = unread_lines(tmp_path, [r30]) if case == "no block" else []
    text = other + "\n" + ("" if case == "no block" else backlog_fence([r31]))
    rep = health_report(tmp_path, c, lines, text)
    if "blank first line" in case:  # lines counted from the first, blank or not (mutation testing)
        rep.write_text("\n" + rep.read_text())
    code, res = map_report(repo, rep)
    report_lines = rep.read_text().split("\n")
    first = next(i for i, x in enumerate(report_lines, 1) if "3b-backlog" in x or "3b-unread" in x)
    if case == "one block":
        assert res["source"] == "block" and "unread_fences" not in res
        return
    want = [] if case in ("two good blocks", "no block") else [first]
    assert res["source"] == "health" and res["unread_fences"] == want, res
    assert code == 0 and res["unparsed"] == []


@pytest.mark.parametrize(
    "line",
    [
        "- ```json 3b-backlog-example",
        "- ```json 3b-backlog_v2",
        "- ``` `json 3b-backlog`",
        "- see ```json 3b-backlog",
        "- `3b-backlog` block",
    ],
)
def test_list_lines_that_only_mention_the_label_are_not_fences(
    repo: Repo, tmp_path: Path, line: str
) -> None:
    """INV-PR71-010's controls: a list item with a longer label, or one that mentions the label
    in prose or code, is not a backlog fence, so the block is read as usual."""
    c = repo.write({"R.md": BASE})
    recs = record(repo, c, ["R.md:30"])
    text = line + "\n\n" + backlog_fence(recs)
    code, res = map_report(repo, health_report(tmp_path, c, [], text))
    assert code == 0 and res["source"] == "block" and locs(res) == [("R.md", 30)]


SPELL_POOL = [FULL, SHORT, "`ledger", "invest-mine ledger"]
LOC_POOL = [co.Loc("R.md", i, f"line {i} {FULL} {SHORT}") for i in range(1, 5)]


@settings(max_examples=int(os.environ.get("CARRY_EXAMPLES", "150")) * 2, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["n1", "n2"]),
            st.sampled_from(["mapped", "changed", "closed", "resync", "error", "bad"]),
            st.lists(st.sampled_from(SPELL_POOL), min_size=1, max_size=3, unique=True),
            st.lists(st.sampled_from(LOC_POOL), min_size=1, max_size=3, unique=True),
        ),
        max_size=8,
    )
)
def test_generated_check_order_spellings(
    rows: list[tuple[str, str, list[str], list[co.Loc]]],
) -> None:
    """Rule 19, postcondition 6 (INV-PR71-009): for generated items, check_order lists each
    (name, path, line) once, and each with every spelling of every record of its name that reads
    (any status but a bad record), in backlog order."""
    items: list[co.Item] = []
    for i, (name, st_, search, where) in enumerate(rows):
        KINDS[f"order:{st_}"] = KINDS.get(f"order:{st_}", 0) + 1
        if st_ == "bad":  # a bad record: a salvaged name and spellings, no record
            items.append(co.Item(i, "error", [], "bad record: x", name, tuple(search)))
            continue
        rec = co.Record(name, tuple(search), "R.md", 1, "abcdef0", "")
        status_: co.Status = st_  # type: ignore[assignment]
        got = where[:1] if st_ == "mapped" else where if st_ == "changed" else []
        items.append(co.Item(i, status_, got, "" if got else "r", name, rec.search, rec))
    order = co.check_order(items)
    keys = [(o.name, o.path, o.line) for o in order]
    assert len(keys) == len(set(keys))
    reach = {
        (it.name, loc.path, loc.line)
        for it in items
        if it.status in ("mapped", "changed")
        for loc in it.locations
    }
    assert set(keys) == reach
    for o in order:
        want: list[str] = []
        for it in items:
            if it.rec is not None and it.name == o.name:
                want += [s for s in it.rec.search if s not in want]
        assert list(o.search) == want


ROW_SPELLS = {"full": [NAME], "alt": [ALT], "both": [NAME, ALT]}
ROW_REWRITES = {
    "keep": None,
    "full": NAME,
    "alt": ALT,
    "both": f"{NAME} {ALT}",
    "neither": "bundle",
}


@settings(
    max_examples=int(os.environ.get("CARRY_EXAMPLES", "60")) // 2,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    rows=st.lists(
        st.tuples(st.sampled_from(sorted(ROW_SPELLS)), st.sampled_from(sorted(ROW_REWRITES))),
        min_size=1,
        max_size=6,
    ),
    gaps=st.lists(st.integers(0, 2), min_size=6, max_size=6),
    perm=st.randoms(use_true_random=False),
)
@example(rows=[("alt", "alt"), ("full", "alt")], gaps=[0] * 6, perm=random.Random(0))  # shrunk
def test_generated_same_name_rewrites_follow_every_spelling(
    tmp_path_factory: pytest.TempPathFactory,
    rows: list[tuple[str, str]],
    gaps: list[int],
    perm: random.Random,
) -> None:
    """Rule 19, postconditions 4 to 6 (INV-PR71-011): records of one name, each on its own line
    with its own spellings (NAME, ALT or both); one commit rewrites some lines to hold NAME, ALT,
    both or neither, in a shuffled backlog order. An unchanged line is mapped to itself; any other
    record is changed at exactly the added lines holding any spelling of any record of the name, or
    closed when there is none; check_order lists each passage once, with that union."""
    tmp = tmp_path_factory.mktemp("s")
    repo = Repo(tmp / "r")
    lines: list[str] = []
    where: list[int] = []
    for i, (sp, _rw) in enumerate(rows):
        lines += [f"pad {i}.{g}" for g in range(gaps[i])]
        lines.append(f"row {i} " + " ".join(ROW_SPELLS[sp]))
        where.append(len(lines))
    c = repo.write({"R.md": lines})
    recs = [
        record(repo, c, [f"R.md:{where[i]}"], name=NAME, search=ROW_SPELLS[sp])[0]
        for i, (sp, _rw) in enumerate(rows)
    ]
    after = list(lines)
    for i, (_sp, rw) in enumerate(rows):
        if ROW_REWRITES[rw] is not None:
            after[where[i] - 1] = f"row {i} now {ROW_REWRITES[rw]}"
    repo.write({"R.md": after})
    order_ = list(range(len(rows)))
    perm.shuffle(order_)
    _, res = map_(repo, [recs[k] for k in order_], tmp)
    union = list(dict.fromkeys(s for k in order_ for s in ROW_SPELLS[rows[k][0]]))
    added = {
        where[i]
        for i, (_sp, rw) in enumerate(rows)
        if ROW_REWRITES[rw] is not None and any(s in after[where[i] - 1] for s in union)
    }
    for pos, k in enumerate(order_):
        sp, rw = rows[k]
        got = status(res, pos)
        now = ROW_REWRITES[rw]
        own = [s for s in ROW_SPELLS[sp] if now is not None and s in now]
        kind = f"same-name:{got}:{'own' if own else 'other' if added else 'none'}"
        KINDS[kind] = KINDS.get(kind, 0) + 1
        if ROW_REWRITES[rw] is None:
            assert got == "mapped" and locs(res, pos) == [("R.md", where[k])], res
        elif added:
            assert got == "changed" and {ln for _p, ln in locs(res, pos)} == added, res
        else:
            assert got == "closed", res
    order = res["check_order"]
    assert isinstance(order, list)
    keys = [(o["name"], o["path"], o["line"]) for o in order]
    assert len(keys) == len(set(keys))
    assert all(o["search"] == union for o in order), (union, order)
    reach = {where[k] for k in order_ if ROW_REWRITES[rows[k][1]] is None} | added
    assert {o["line"] for o in order} == reach


def test_zz_report_generated_kinds() -> None:
    """Rule 19: report which input kinds the generator produced (printed with -s)."""
    print("generated kinds:", json.dumps(dict(sorted(KINDS.items()))))
