"""carry_over.py: step 3b's backlog of unread passages for the invest docs audit (skill v3.3).

Three subcommands, all read-only (they run only read-only git commands and write no file):

  record --repo REPO --commit SHA --name=NAME [--search=TEXT ...] -- PATH:LINE...
      Print a JSON array of backlog records for the passages a run left unread: each with the
      name, its spellings (one --search per spelling searched for the name; default: the name
      alone), the path, the line, the full commit and the first 80 characters of the line at
      that commit. Exit 2 if a location does not exist at that commit or its line holds none of
      the spellings. Write --name=NAME and --search=TEXT with "=" and put "--" before the
      locations: names such as --config start with a dash.

  map --repo REPO --target REF (--report FILE | --backlog FILE) [--pathspec SPEC ...]
      Read the backlog (a JSON array, or the single ```json 3b-backlog block of the previous
      report) and print where each passage is now. A passage whose line git's diff leaves
      unchanged maps to exactly one line ("mapped"). A passage whose line was edited, moved or
      removed gives every line the diff since its commit adds that holds any spelling the
      backlog's readable records give its name ("changed"), or none ("closed"). A record that
      cannot be checked against its commit (with its own spellings) is "resync" (search the name
      afresh); one that hit an error is "error" (keep it listed). When the report's block cannot
      be read (missing from a v3.3 or later report, two blocks, a fence this script cannot read,
      not a JSON array), the backlog is rebuilt from the report's "3b-unread" lines
      ("source": "health"), with "unread_fences" giving the report line of
      each 3b-backlog fence whose block it could not read; a 3b-unread line whose record a
      readable block lacks is added after the block's records ("lines_added"); 3b-unread lines
      that cannot be read are listed under "unparsed" whether or not the block is read; an older
      report without a block or 3b-unread lines gives an empty backlog. check_order lists the
      passages to read (name, search, path, line, text), mapped ones first, in backlog order, each
      (name, path, line) once, with every spelling the backlog's readable records give for its
      name; the reader applies the cap per name and records the rest again with that name and
      spellings.

  health [--backlog FILE ...]
      Print the report's backlog section for the records in the files (JSON arrays, such as
      record's output): one "- 3b-unread ..." line per record, a blank line, and the
      ```json 3b-backlog block of the same records. Each line alone, and the block alone, read
      back as the records. Exit 2 if a file is not a JSON array or a record is not one map reads.

Exit codes: 0 done; 1 done, but at least one record is "error" or a 3b-unread line could not be
read; 2 unusable input (nothing printed).
CONTRACT.md (section carry_over.py) states the rules; CONTRACT_CHECKS=1 asserts them.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Container
from dataclasses import dataclass, field
from typing import Literal

Status = Literal["mapped", "changed", "closed", "resync", "error"]
STATUSES: frozenset[str] = frozenset({"mapped", "changed", "closed", "resync", "error"})
PATHSPEC = ("*.md", ":!runs/", ":!docs/reviews/", ":!docs/audits/", ":!TODO.md")
TEXT_LEN = 80
TIMEOUT = 120
GIT = ("git", "-c", "core.quotePath=false", "-c", "color.ui=never", "-c", "diff.external=")
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
BLOCK = re.compile(r"^[ \t]*```json 3b-backlog[ \t]*\n(.*?)^[ \t]*```[ \t]*$", re.M | re.S)
# one opening line of such a block: in health mode each is tried on its own (INV-PR71-008)
OPENER = re.compile(r"^[ \t]*```json 3b-backlog[ \t]*\n", re.M)
# any line that opens a fence naming 3b-backlog, however written (one BLOCK cannot read makes the
# block unreadable), also inside quotes and list items ("- ```json 3b-backlog", INV-PR71-010); the
# label ends at white space or the line's end, so "3b-backlog-example" is another block's label
FENCE = re.compile(
    r"^(?:[ \t>]|[-*+][ \t]|[0-9]{1,9}[.)][ \t])*(?:`{3,}|~{3,})[ \t]*json[ \t]+3b-backlog(?!\S)",
    re.M | re.I,
)
# the report's header line ("Main at <sha> (...). Run: <model>, <effort>, skill v3.3. ...")
HEADER = re.compile(r"^Main at .*?\bskill v([0-9]{1,4})\.([0-9]{1,4})\b", re.M)
BLOCK_SINCE = (3, 3)  # the first skill version whose reports always carry the block
# a Health line carrying one record: "3b-unread", then JSON strings and arrays (postcondition 12)
# after quote marks and a list marker ("-", "*", "+", "1." or "1)"), as Markdown tools rewrite them;
# the mark ends at any whitespace (a non-breaking space included), a quote (the space after it
# lost) or the line's end, so a lone mark is caught too
ENTRY_MARK = re.compile(r"^[ \t>]*(?:(?:[-*+]|[0-9]{1,9}[.)])[ \t]+)?3b-unread(?![^\s\"])")
# a line that holds an entry elsewhere (in backticks, after other text): unparsed, never dropped
ENTRY_HINT = re.compile(r"3b-unread\s+\"")
# a whole line that is one JSON string or "key": "string" member (a line of a block that could
# not be read): its quotes are a string's own, never an entry's, even for a text ending in
# "3b-unread "
JSON_STRING_LINE = re.compile(
    r'^[ \t]*"(?:[^"\\]|\\.)*"(?:[ \t]*:[ \t]*"(?:[^"\\]|\\.)*")?[ \t]*,?[ \t]*\r?$'
)
ENTRY_LINE_NO = re.compile(r"[0-9]+")  # int() refuses over 4,300 digits: ValueError
ENTRY_COMMIT = re.compile(r"[0-9a-f]{7,64}")
DECODER = json.JSONDecoder()
# environment variables that would point git at another repository or change pathspec matching
ENV_DROP = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_NAMESPACE",
        "GIT_LITERAL_PATHSPECS",
        "GIT_GLOB_PATHSPECS",
        "GIT_NOGLOB_PATHSPECS",
        "GIT_ICASE_PATHSPECS",
        "GIT_EXTERNAL_DIFF",
        "GIT_DIFF_OPTS",
    }
)
HEX = re.compile(r"[0-9a-f]{7,64}")  # SHA-1 or SHA-256, full or abbreviated; use fullmatch


class InputError(Exception):
    """The whole input is unusable: exit 2."""


class GitError(Exception):
    """A git command failed for one record: that record becomes "error"."""


Spellings = tuple[str, ...]  # a name's spellings, at least one, each non-empty, in given order


@dataclass(frozen=True)
class Record:
    name: str
    search: Spellings
    path: str
    line: int
    commit: str
    text: str


@dataclass(frozen=True)
class Loc:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class Entry:
    """One passage to read: check_order's unit. The cap of about 20 is per name."""

    name: str
    search: Spellings
    path: str
    line: int
    text: str


def child_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in ENV_DROP}


def git(repo: str, *args: str) -> str:
    try:
        r = subprocess.run(
            [*GIT, "-C", repo, *args], capture_output=True, timeout=TIMEOUT, env=child_env()
        )
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise GitError(f"git {args[0]}: {e}") from e
    if r.returncode != 0:
        raise GitError(
            f"git {args[0]} exit {r.returncode}: "
            f"{r.stderr.decode('utf-8', 'replace').strip()[:200]}"
        )
    return r.stdout.decode("utf-8", "surrogateescape")


def git_ok(repo: str, *args: str) -> bool:
    try:
        r = subprocess.run(
            [*GIT, "-C", repo, *args], capture_output=True, timeout=TIMEOUT, env=child_env()
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def lines_of(blob: str) -> list[str]:
    out = blob.split("\n")
    if out and out[-1] == "":
        out.pop()
    return out


def parse_record(obj: object) -> Record:
    if not isinstance(obj, dict):
        raise ValueError("record is not an object")
    name, path, commit, text = obj.get("name"), obj.get("path"), obj.get("commit"), obj.get("text")
    line = obj.get("line")
    for key, val in (("name", name), ("path", path), ("commit", commit), ("text", text)):
        if not isinstance(val, str) or (key != "text" and not val):
            raise ValueError(f"{key} missing or not a string")
    assert isinstance(name, str) and isinstance(path, str)
    assert isinstance(commit, str) and isinstance(text, str)
    search = spellings(obj.get("search", [name]))
    if not isinstance(line, int) or isinstance(line, bool) or line < 1:
        raise ValueError("line is not a positive integer")
    for key, val in (("name", name), ("path", path)):
        git_safe(key, val)
    if path.startswith("/") or ".." in path.split("/") or "\n" in path:
        raise ValueError("path is not a relative repository path")
    if not HEX.fullmatch(commit):  # match() with "$" would let a trailing newline through
        raise ValueError("commit is not a hex id")
    return Record(name, search, path, line, commit, text)


def git_safe(key: str, val: str) -> None:
    try:
        os.fsencode(val)
    except UnicodeEncodeError as e:
        raise ValueError(f"{key} cannot be passed to git") from e
    if "\0" in val:
        raise ValueError(f"{key} has a NUL")


def spellings(raw: object) -> Spellings:
    """A record's spellings: a string (one spelling) or a non-empty list of them, each non-empty,
    with no newline (git grep would split it into patterns); duplicates dropped, order kept."""
    vals = [raw] if isinstance(raw, str) else raw
    if not isinstance(vals, list) or not vals:
        raise ValueError("search is not a string or a non-empty list")
    for val in vals:
        if not isinstance(val, str) or not val:
            raise ValueError("search has an empty or non-string spelling")
        git_safe("search", val)
        if "\n" in val:
            raise ValueError("search has a newline")
    return tuple(dict.fromkeys(vals))


def names_any(line: str, search: Spellings) -> bool:
    return any(s in line for s in search)


def record_json(rec: Record) -> dict[str, object]:
    return {
        "name": rec.name,
        "search": list(rec.search),
        "path": rec.path,
        "line": rec.line,
        "commit": rec.commit,
        "text": rec.text,
    }


def entry_line(rec: Record) -> str:
    """The record as one 3b-unread line (postcondition 12): JSON strings with ASCII escapes, so
    no field can end the line or be read as a separator."""
    return (
        f"3b-unread {json.dumps(rec.name)} at {json.dumps(rec.path)}:{rec.line} @{rec.commit}"
        f" spellings {json.dumps(list(rec.search))} text {json.dumps(rec.text)}"
    )


def parse_entry(line: str) -> Record:
    """The record of one 3b-unread line; ValueError if the line does not give one."""
    m = ENTRY_MARK.match(line)
    if not m:
        raise ValueError("not a 3b-unread line")
    s = line.rstrip(" \t\r")
    pos = m.end()
    if pos >= len(s):
        raise ValueError("no record after the 3b-unread mark")

    def lit(word: str) -> None:
        nonlocal pos
        if not s.startswith(word, pos):
            raise ValueError(f"expected {word.strip() or word!r} at column {pos + 1}")
        pos += len(word)

    def value(what: str) -> object:
        nonlocal pos
        try:
            val, pos = DECODER.raw_decode(s, pos)
        except (ValueError, RecursionError) as e:
            raise ValueError(f"no JSON {what} at column {pos + 1}") from e
        return val

    def token(rx: re.Pattern[str], what: str) -> str:
        nonlocal pos
        t = rx.match(s, pos)
        if not t:
            raise ValueError(f"no {what} at column {pos + 1}")
        pos = t.end()
        return t.group()

    lit(" ")
    name = value("name")
    lit(" at ")
    path = value("path")
    lit(":")
    num = int(token(ENTRY_LINE_NO, "line number"))
    lit(" @")
    commit = token(ENTRY_COMMIT, "commit")
    lit(" spellings ")
    search = value("spellings")
    lit(" text ")
    text = value("text")
    if pos != len(s):
        raise ValueError(f"more text after the record at column {pos + 1}")
    if not isinstance(search, list):
        raise ValueError("the spellings are not a JSON array")
    obj = {
        "name": name,
        "search": search,
        "path": path,
        "line": num,
        "commit": commit,
        "text": text,
    }
    return parse_record(obj)


def entries(
    data: str, skip: Container[int] = range(0)
) -> tuple[list[tuple[int, dict[str, object]]], list[dict[str, object]]]:
    """The 3b-unread lines: (line number, record) in order, and the lines that give none; the
    line numbers in skip (the lines of a block that was read) are not scanned."""
    recs: list[tuple[int, dict[str, object]]] = []
    unparsed: list[dict[str, object]] = []
    for i, ln in enumerate(data.split("\n"), 1):
        if i in skip:
            continue
        if ENTRY_MARK.match(ln):
            try:
                recs.append((i, record_json(parse_entry(ln))))
            except ValueError as e:
                unparsed.append({"line": i, "reason": str(e)})
        elif ENTRY_HINT.search(ln) and not JSON_STRING_LINE.match(ln):
            unparsed.append({"line": i, "reason": "a 3b-unread entry not at the start of the line"})
    return recs, unparsed


def health_records(data: str) -> tuple[list[object], list[dict[str, object]]]:
    """The records of the report's 3b-unread lines, in order, and the lines that give none."""
    recs, unparsed = entries(data)
    return [r for _i, r in recs], unparsed


@dataclass
class Backlog:
    raw: list[object]
    source: Literal["block", "health", "none", "backlog"]
    problem: str = ""
    unparsed: list[dict[str, object]] = field(default_factory=list)
    added: list[int] = field(default_factory=list)  # lines whose record the read block lacks
    from_blocks: int = 0  # health: records added, after the lines', from blocks that read
    unread: list[int] = field(
        default_factory=list
    )  # health: lines of fences whose block was not read


def json_array(data: str) -> list[object]:
    try:
        items = json.loads(data)
    except (ValueError, RecursionError) as e:  # ValueError: also an over-long integer
        raise ValueError(f"backlog is not valid JSON: {e}") from e
    if not isinstance(items, list):
        raise ValueError("backlog is not a JSON array")
    return items


def record_key(obj: object) -> tuple[bool, str]:
    """What makes two backlog values the same: a good record as it reads, any other value as its
    exact JSON, types included (true is not 1), and the two kinds never the same (INV-PR71-007)."""
    try:
        return True, json.dumps(record_json(parse_record(obj)), sort_keys=True)
    except ValueError:
        return False, json.dumps(obj, sort_keys=True)


def usable(val: str, newline_ok: bool = False) -> bool:
    """Whether precondition 1 accepts val as a name (newline_ok) or a spelling: non-empty, no NUL,
    one git can be given, and for a spelling no newline (git grep would split it)."""
    try:
        git_safe("value", val)
    except ValueError:
        return False
    return bool(val) and (newline_ok or "\n" not in val)


def salvage(obj: object) -> tuple[str, Spellings]:
    """The name and spellings a bad record still gives, so the reader can search the name again:
    a name git can be given, and only the spellings precondition 1 accepts; the name alone when
    none is left (precondition 1's default), unless the name itself has a newline."""
    if not isinstance(obj, dict):
        return "", ()
    name = obj.get("name")
    if not isinstance(name, str) or not usable(name, newline_ok=True):
        return "", ()
    s = obj.get("search")
    given = [s] if isinstance(s, str) else s if isinstance(s, list) else []
    kept = tuple(dict.fromkeys(x for x in given if isinstance(x, str) and usable(x)))
    return name, kept or ((name,) if usable(name) else ())


def block_lines(data: str, m: re.Match[str]) -> range:
    """The report line numbers of a block, its fences included."""
    return range(data.count("\n", 0, m.start()) + 1, data.count("\n", 0, m.end()) + 2)


def report_backlog(data: str) -> Backlog:
    """A report's backlog: its single 3b-backlog block, or, when that cannot be read, the records
    of its 3b-unread lines and then of any block that reads; an empty one for a report from
    before v3.3 without a block."""
    found = list(BLOCK.finditer(data))
    blocks = [m.group(1) for m in found]
    if len(FENCE.findall(data)) != len(blocks):
        problem = "the report has a 3b-backlog fence this script cannot read, or no closing fence"
    elif len(blocks) > 1:
        problem = "the report has more than one 3b-backlog block"
    elif not blocks:
        head = HEADER.search(data)
        if not head or (int(head.group(1)), int(head.group(2))) < BLOCK_SINCE:
            if health_records(data) == ([], []):
                return Backlog([], "none")  # a report from before v3.3: no backlog block yet
            # 3b-unread lines exist only from v3.3 on, whatever the header says
            problem = "the report has 3b-unread lines but no 3b-backlog block"
        else:
            problem = (
                f"the report is from skill v{head.group(1)}.{head.group(2)}"
                " but has no 3b-backlog block"
            )
    else:
        try:
            raw = json_array(blocks[0])
        except ValueError as e:
            problem = f"the report's 3b-backlog block cannot be read: {e}"
        else:
            # a record in either copy is kept: a 3b-unread line whose record the block lacks
            # (a block edited by hand, or lines copied without their block) is added after it
            have = {record_key(obj) for obj in raw}
            # a line that cannot be read is named whatever the block holds: the block may lack
            # its record, and the reader searches its name again; the block's own lines (in any
            # JSON layout) are not scanned, so a text ending in "3b-unread " is no entry
            recs, unparsed = entries(data, block_lines(data, found[0]))
            added = [(i, r) for i, r in recs if record_key(r) not in have]
            return Backlog(
                raw + [r for _i, r in added],
                "block",
                unparsed=unparsed,
                added=[i for i, _r in added],
            )
    # every block that reads still keeps its records, after the lines' and each record once,
    # and its lines are not scanned: a backlog held only in its blocks is not lost
    # each opening line is tried on its own, up to the first closing fence after it, so one left
    # without its closing fence does not swallow a whole block after it (a span holding another
    # opening line is never valid JSON)
    skip: set[int] = set()
    read_at: set[int] = set()  # the opening lines of the blocks that read
    extra: list[object] = []
    for o in OPENER.finditer(data):
        m = BLOCK.match(data, o.start())
        if m is None:
            continue
        try:
            extra += json_array(m.group(1))
        except ValueError:
            continue
        span = block_lines(data, m)
        skip.update(span)
        read_at.add(span.start)
    # every other fence naming 3b-backlog is one the reader reads by hand: its records may be in
    # no line and no item, also for a name an item gives
    fences = (data.count("\n", 0, f.start()) + 1 for f in FENCE.finditer(data))
    unread = [n for n in fences if n not in read_at]
    if os.environ.get("CONTRACT_CHECKS") == "1":  # postcondition 2: each one a fence's line
        rows = data.split("\n")
        assert all(FENCE.match(rows[n - 1]) for n in unread), unread
        assert unread == sorted(set(unread)), unread
    recs, unparsed = entries(data, skip)
    kept: list[object] = [r for _i, r in recs]
    seen = {record_key(r) for r in kept}
    for obj in extra:
        key = record_key(obj)
        if key not in seen:
            seen.add(key)
            kept.append(obj)
    return Backlog(
        kept, "health", problem, unparsed, from_blocks=len(kept) - len(recs), unread=unread
    )


def read_text(src: str, lf_lines: bool = False) -> str:
    """The file's text. With lf_lines, only CRLF becomes LF: a lone carriage return stays inside
    its line, so report line numbers are those of the file's LF lines (sed -n, git grep -n)."""
    try:
        with open(src, encoding="utf-8", newline="" if lf_lines else None) as f:
            data = f.read()
        if not lf_lines:
            return data
        # CRLF ends a line; so does a lone CR, but only in a file with no LF at all (old Mac)
        return data.replace("\r\n", "\n") if "\n" in data else data.replace("\r", "\n")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {src}: {e}") from e


def read_json_file(src: str) -> list[object]:
    try:
        return json_array(read_text(src))
    except ValueError as e:
        raise InputError(f"{src}: {e}") from e


def read_backlog(report: str | None, backlog: str | None) -> Backlog:
    if report is not None:
        return report_backlog(read_text(report, lf_lines=True))
    assert backlog is not None
    return Backlog(read_json_file(backlog), "backlog")


def health(files: list[str]) -> str:
    """The report's backlog section (postcondition 13): one 3b-unread line per record, then the
    3b-backlog block of the same records."""
    recs: list[Record] = []
    for src in files:
        for i, obj in enumerate(read_json_file(src)):
            try:
                recs.append(parse_record(obj))
            except ValueError as e:
                raise InputError(f"{src}: record {i}: {e}") from e
    dicts = [record_json(r) for r in recs]
    lines = "".join(f"- {entry_line(r)}\n" for r in recs)
    out = (
        (lines + "\n" if lines else "")
        + "```json 3b-backlog\n"
        + json.dumps(dicts, indent=1)
        + "\n```\n"
    )
    if os.environ.get("CONTRACT_CHECKS") == "1":
        back = report_backlog(out)
        assert back.source == "block" and back.raw == dicts, "health: the block reads back"
        assert health_records(out) == (dicts, []), "health: the lines read back"
        assert out.isascii(), "health: ASCII"
    return out


def name_status(
    repo: str, commit: str, target: str, spec: tuple[str, ...]
) -> tuple[dict[str, str | None], set[str]]:
    """Map each changed old path to its new path (None: deleted); also return the added paths."""
    out = git(
        repo,
        "diff",
        "--name-status",
        "-z",
        "-M",
        "--no-ext-diff",
        "--no-color",
        "--no-relative",
        commit,
        target,
        "--",
        *spec,
    )
    parts = out.split("\0")
    if parts and parts[-1] == "":
        parts.pop()
    moved: dict[str, str | None] = {}
    added: set[str] = set()
    i = 0
    while i < len(parts):
        st = parts[i]
        if st[:1] in ("R", "C"):
            if i + 2 >= len(parts):
                raise GitError("truncated name-status output")
            if st[0] == "R":
                moved[parts[i + 1]] = parts[i + 2]
            added.add(
                parts[i + 2]
            )  # a copy is a new file; a rename's changed lines come from its hunks
            i += 3
            continue
        if i + 1 >= len(parts) or st[:1] not in ("A", "D", "M", "T"):
            raise GitError(f"unexpected name-status entry {st!r}")
        p = parts[i + 1]
        if st[0] == "A":
            added.add(p)
        elif st[0] == "D":
            moved[p] = None
        else:
            moved[p] = p
            added.add(p)
        i += 2
    return moved, added


def hunks(repo: str, old: str, new: str) -> list[tuple[int, int, int, int]] | None:
    """Hunks (old_start, old_count, new_start, new_count) of a blob diff; None if it is binary."""
    out = git(
        repo,
        "diff",
        "-U0",
        "--inter-hunk-context=0",
        "--diff-algorithm=myers",
        "--indent-heuristic",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--no-relative",
        old,
        new,
    )
    res: list[tuple[int, int, int, int]] = []
    for ln in out.split("\n"):
        if ln.startswith("Binary files "):
            return None
        m = HUNK.match(ln)
        if m:
            a, b, c, d = m.groups()
            res.append((int(a), 1 if b is None else int(b), int(c), 1 if d is None else int(d)))
    return res


def map_line(line: int, hs: list[tuple[int, int, int, int]]) -> int | None:
    """New line number of an old line that the hunks leave unchanged, or None if they change it."""
    shift = 0
    for a, b, _c, d in hs:
        if b == 0:  # pure insertion after old line a
            if a < line:
                shift += d
            continue
        if a <= line <= a + b - 1:
            return None
        if a + b - 1 < line:
            shift += d - b
    return line + shift


def added_lines(
    repo: str, commit: str, target: str, moved: dict[str, str | None], added: set[str]
) -> dict[str, set[int]]:
    """Line numbers at target that the diff since commit adds, per target path ({-1}: all)."""
    back = {v: k for k, v in moved.items() if v is not None}
    res: dict[str, set[int]] = {}
    for p in sorted(added):
        old = back.get(p)
        if old is None:
            res[p] = {-1}  # a new file: every line is added
            continue
        hs = hunks(repo, f"{commit}:{old}", f"{target}:{p}")
        if hs is None:
            res[p] = {-1}
            continue
        s: set[int] = set()
        for _a, _b, c, d in hs:
            s.update(range(c, c + d))
        res[p] = s
    return res


def grep_hits(repo: str, target: str, search: Spellings, spec: tuple[str, ...]) -> list[Loc]:
    """Lines at target, over spec, that hold any of the spellings as text (names_any)."""
    pats = [arg for s in search for arg in ("-e", s)]
    try:
        r = subprocess.run(
            [
                *GIT,
                "-C",
                repo,
                "grep",
                "-n",
                "-F",
                "-z",
                "-I",
                "--no-column",
                "--no-color",
                *pats,
                target,
                "--",
                *spec,
            ],
            capture_output=True,
            timeout=TIMEOUT,
            env=child_env(),
        )
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise GitError(f"git grep: {e}") from e
    if r.returncode == 1 and not r.stdout:
        return []
    if r.returncode != 0:
        raise GitError(f"git grep exit {r.returncode}")
    res: list[Loc] = []
    prefix = f"{target}:"
    for rec in r.stdout.decode("utf-8", "surrogateescape").split("\n"):
        if not rec:
            continue
        f = rec.split("\0", 2)
        if len(f) != 3 or not f[0].startswith(prefix) or not f[1].isdigit():
            raise GitError(f"unexpected git grep line {rec[:80]!r}")
        # git grep -F matches bytes, so a spelling holding an undecodable byte can match inside a
        # valid character; only a line whose text holds it counts, as for record (blind review)
        if names_any(f[2], search):
            res.append(Loc(f[0][len(prefix) :], int(f[1]), f[2]))
    return res


@dataclass
class Item:
    index: int
    status: Status
    locations: list[Loc]
    reason: str = ""
    name: str = ""
    search: Spellings = ()
    rec: Record | None = None

    def to_json(self) -> dict[str, object]:
        d: dict[str, object] = {
            "index": self.index,
            "status": self.status,
            "locations": [loc.__dict__ for loc in self.locations],
        }
        if self.name:
            d.update(name=self.name, search=list(self.search))
        if self.reason:
            d["reason"] = self.reason
        if self.status == "error" and self.rec is not None:
            d["record"] = record_json(self.rec)  # to keep unchanged in the next report
        return d


Diffs = dict[str, tuple[dict[str, str | None], set[str], dict[str, set[int]]]]


class Memo:
    """Per-run cache of read-only git answers, keyed by full commit ids (they cannot change)."""

    def __init__(self, repo: str) -> None:
        self.repo = repo
        self.diffs: Diffs = {}
        self._ok: dict[tuple[str, ...], bool] = {}
        self._show: dict[str, list[str] | None] = {}
        self._hunks: dict[tuple[str, str], list[tuple[int, int, int, int]] | None] = {}
        self._full: dict[str, str] = {}
        self._grep: dict[tuple[str, Spellings, tuple[str, ...]], list[Loc]] = {}

    def ok(self, *args: str) -> bool:
        if args not in self._ok:
            self._ok[args] = git_ok(self.repo, *args)
        return self._ok[args]

    def full(self, commit: str) -> str:
        if commit not in self._full:
            self._full[commit] = git(
                self.repo, "rev-parse", "--verify", f"{commit}^{{commit}}"
            ).strip()
        return self._full[commit]

    def show(self, rev_path: str) -> list[str] | None:
        """Lines of COMMIT:PATH, or None if git cannot show it."""
        if rev_path not in self._show:
            try:
                self._show[rev_path] = lines_of(git(self.repo, "show", rev_path))
            except GitError:
                self._show[rev_path] = None
        return self._show[rev_path]

    def grep(self, target: str, search: Spellings, spec: tuple[str, ...]) -> list[Loc]:
        if (target, search, spec) not in self._grep:
            self._grep[(target, search, spec)] = grep_hits(self.repo, target, search, spec)
        return self._grep[(target, search, spec)]

    def hunks(self, old: str, new: str) -> list[tuple[int, int, int, int]] | None:
        if (old, new) not in self._hunks:
            self._hunks[(old, new)] = hunks(self.repo, old, new)
        return self._hunks[(old, new)]


def name_spellings(recs: list[Record]) -> dict[str, Spellings]:
    """Each name's spellings: every one its records give, in backlog order, each once."""
    known: dict[str, dict[str, None]] = {}
    for rec in recs:
        known.setdefault(rec.name, {}).update(dict.fromkeys(rec.search))
    return {name: tuple(spelled) for name, spelled in known.items()}


def check_order(items: list[Item]) -> list[Entry]:
    """Mapped passages in backlog order, then the changed items' locations round-robin (every
    item's first, then every item's second, ...); each (name, path, line) once, with every
    spelling the backlog's records give for its name, so two records of one passage with
    different spellings carry both forward (INV-PR71-009)."""
    known = name_spellings([it.rec for it in items if it.rec is not None])
    order: list[Entry] = []
    seen: set[tuple[str, str, int]] = set()

    def add(it: Item, loc: Loc) -> None:
        if (it.name, loc.path, loc.line) not in seen:
            seen.add((it.name, loc.path, loc.line))
            order.append(Entry(it.name, known[it.name], loc.path, loc.line, loc.text))

    for it in items:
        if it.status == "mapped":
            add(it, it.locations[0])
    changed = [it for it in items if it.status == "changed"]
    depth = 0
    while any(depth < len(it.locations) for it in changed):
        for it in changed:
            if depth < len(it.locations):
                add(it, it.locations[depth])
        depth += 1
    return order


def map_backlog(
    repo: str, target: str, raw: list[object], spec: tuple[str, ...]
) -> tuple[str, list[Item], list[Entry]]:
    tsha = git(repo, "rev-parse", "--verify", "--quiet", f"{target}^{{commit}}").strip()
    items: list[Item] = []
    memo = Memo(repo)
    parsed: list[Record | ValueError] = []
    for obj in raw:
        try:
            parsed.append(parse_record(obj))
        except ValueError as e:
            parsed.append(e)
    # a changed passage is looked for with every spelling of its name, so a passage rewritten to
    # an alias only another record of that name holds is followed on the first map (INV-PR71-011)
    family = name_spellings([r for r in parsed if isinstance(r, Record)])
    for idx, (obj, rec) in enumerate(zip(raw, parsed, strict=True)):
        if isinstance(rec, ValueError):
            name, search = salvage(obj)  # a name the reader can still search again
            items.append(Item(idx, "error", [], f"bad record: {rec}", name, search))
            continue
        try:
            status, locs, reason = map_one(memo, tsha, rec, family[rec.name], spec)
        except GitError as e:
            status, locs, reason = "error", [], str(e)
        items.append(Item(idx, status, locs, reason, rec.name, rec.search, rec))
    order = check_order(items)
    if os.environ.get("CONTRACT_CHECKS") == "1":
        check_contract(repo, tsha, raw, items, order)
    return tsha, items, order


def map_one(
    memo: Memo, tsha: str, rec: Record, family: Spellings, spec: tuple[str, ...]
) -> tuple[Status, list[Loc], str]:
    """Follow one record to the target. Its saved line is checked with its own spellings; an
    edited, moved or removed line's successors are the added lines holding any spelling of
    FAMILY (every spelling the backlog gives its name, its own among them)."""
    repo = memo.repo
    if not memo.ok("cat-file", "-e", f"{rec.commit}^{{commit}}"):
        return "resync", [], "the saved commit is not in this clone"
    full = memo.full(rec.commit)
    if not memo.ok("merge-base", "--is-ancestor", full, tsha):
        return "resync", [], "the saved commit is not an ancestor of the target"
    old_lines = memo.show(f"{full}:{rec.path}")
    if old_lines is None:
        return "resync", [], "the path does not exist at the saved commit"
    if rec.line > len(old_lines):
        return "resync", [], "the line does not exist at the saved commit"
    old = old_lines[rec.line - 1]
    if not names_any(old, rec.search) or not old.startswith(rec.text[:TEXT_LEN]):
        return "resync", [], "the record does not match its commit"
    if rec.path not in {h.path for h in memo.grep(full, rec.search, spec)}:
        return "resync", [], "the path is not one of the searched Markdown files at the commit"
    if full not in memo.diffs:
        moved, added = name_status(repo, full, tsha, spec)
        memo.diffs[full] = (moved, added, added_lines(repo, full, tsha, moved, added))
    moved, _added, adds = memo.diffs[full]
    new_path: str | None = rec.path
    new_line: int | None = rec.line
    guess: tuple[str, int, int, int] | None = None  # path, hunk start, hunk end, nearest line
    if rec.path in moved:
        new_path = moved[rec.path]
        new_line = None
        if new_path is not None:
            hs = memo.hunks(f"{full}:{rec.path}", f"{tsha}:{new_path}")
            new_line = None if hs is None else map_line(rec.line, hs)
            for a, b, c, d in hs if hs is not None and new_line is None else []:
                if b and a <= rec.line < a + b and d:  # the hunk that replaced the line
                    guess = (new_path, c, c + d, c + min(rec.line - a, d - 1))
                    break
    if new_path is not None and new_line is not None:
        new_lines = memo.show(f"{tsha}:{new_path}")
        if new_lines is None or new_line > len(new_lines) or new_lines[new_line - 1] != old:
            raise GitError("diff mapping disagrees with the target's text")
        return "mapped", [Loc(new_path, new_line, old)], ""
    cands = [
        h
        for h in memo.grep(tsha, family, spec)
        if h.path in adds and (-1 in adds[h.path] or h.line in adds[h.path])
    ]

    def near(h: Loc) -> tuple[int, int, str, int]:
        """The likeliest successor first: lines of the replacing hunk, nearest the old offset."""
        if guess and h.path == guess[0] and guess[1] <= h.line < guess[2]:
            return (0, abs(h.line - guess[3]), h.path, h.line)
        return (1, 0, h.path, h.line)

    cands.sort(key=near)
    if not cands:
        return "closed", [], "the line was changed or removed and no added line names it"
    return "changed", cands, ""


def check_contract(
    repo: str, tsha: str, raw: list[object], items: list[Item], order: list[Entry]
) -> None:
    """CONTRACT.md (carry_over.py) rules, asserted only when CONTRACT_CHECKS=1."""
    assert len(items) == len(raw), "one item per record"
    for i, it in enumerate(items):
        assert it.index == i and it.status in STATUSES, it
        if it.status == "mapped":
            assert len(it.locations) == 1, it
        elif it.status == "changed":
            assert len(it.locations) >= 1, it
        else:
            assert it.locations == [] and it.reason, it
        if it.status == "error":  # postcondition 3: the record to keep, when it can be read
            try:
                keep: Record | None = parse_record(raw[i])
            except ValueError:
                keep = None
            assert it.rec == keep, it
            if keep is None:  # the name of a bad record, given only when it is one
                obj = raw[i]
                given = obj.get("name") if isinstance(obj, dict) else None
                ok = isinstance(given, str) and usable(given, newline_ok=True)
                assert it.name == (given if ok else ""), it
                assert all(isinstance(s, str) and usable(s) for s in it.search), it
                assert it.search or not it.name or not usable(it.name), it  # name alone at least
                s = obj.get("search") if isinstance(obj, dict) else None
                offered = [s] if isinstance(s, str) else s if isinstance(s, list) else []
                good = [x for x in offered if isinstance(x, str) and usable(x)]
                if it.name:  # every usable spelling given, and nothing else but the name alone
                    assert list(it.search) == list(dict.fromkeys(good)) or (
                        not good and list(it.search) == [it.name]
                    ), it
    # postcondition 6, worked out apart from check_order(): the mapped items' locations in
    # backlog order, then the changed items' locations by (depth, backlog position); first kept
    keys = [(0, 0, it.index, it.locations[0]) for it in items if it.status == "mapped"]
    keys += [
        (1, d, it.index, loc)
        for it in items
        if it.status == "changed"
        for d, loc in enumerate(it.locations)
    ]
    want: dict[tuple[str, str, int], None] = {}
    for _g, _d, i, loc in sorted(keys, key=lambda k: k[:3]):
        want.setdefault((items[i].name, loc.path, loc.line))
    assert [(o.name, o.path, o.line) for o in order] == list(want), "check_order"
    assert len({(o.name, o.path, o.line) for o in order}) == len(order), (
        "check_order has duplicates"
    )
    # each passage's spellings: those of every record of its name that reads, worked out from
    # the backlog itself, in its order, each once
    spelled: dict[str, list[str]] = {}
    for obj in raw:
        try:
            rec = parse_record(obj)
        except ValueError:
            continue
        have = spelled.setdefault(rec.name, [])
        have += [s for s in rec.search if s not in have]
    cache: dict[str, list[str]] = {}
    for o in order:
        if o.path not in cache:
            cache[o.path] = lines_of(git(repo, "show", f"{tsha}:{o.path}"))
        assert cache[o.path][o.line - 1] == o.text, o
        assert any(
            Loc(o.path, o.line, o.text) in it.locations and it.name == o.name
            for it in items
            if it.status in ("mapped", "changed")
        ), o
        assert list(o.search) == spelled.get(o.name), o
        assert names_any(o.text, o.search), o
    for it in items:  # postcondition 5: a changed location holds a spelling of the item's name
        if it.status == "changed":
            assert all(names_any(loc.text, tuple(spelled[it.name])) for loc in it.locations), it


def record(
    repo: str, commit: str, name: str, search: list[str], locs: list[str]
) -> list[dict[str, object]]:
    if not name:
        raise InputError("the name is empty")
    try:
        git_safe("name", name)
        fam = spellings(search)
    except ValueError as e:
        raise InputError(str(e)) from e
    full = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}").strip()
    out: list[dict[str, object]] = []
    cache: dict[str, list[str]] = {}
    for spec in locs:
        path, sep, num = spec.rpartition(":")
        try:  # int() takes other scripts' digits and refuses over 4,300 digits
            line = int(num) if num.isascii() and num.isdigit() else 0
        except ValueError:
            line = 0
        if not sep or line < 1 or not path:
            raise InputError(f"not PATH:LINE: {spec!r}")
        if path not in cache:
            cache[path] = lines_of(git(repo, "show", f"{full}:{path}"))
        lines = cache[path]
        if line > len(lines) or not names_any(lines[line - 1], fam):
            raise InputError(f"{spec} holds none of {list(fam)!r} at {full[:12]}")
        rec: dict[str, object] = {
            "name": name,
            "search": list(fam),
            "path": path,
            "line": line,
            "commit": full,
            "text": lines[line - 1][:TEXT_LEN],
        }
        try:  # never print a record that map would read as a bad record (an error every week)
            parse_record(rec)
        except ValueError as e:
            raise InputError(f"{spec}: the backlog cannot hold this record: {e}") from e
        out.append(rec)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0] if __doc__ else None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--repo", required=True)
    r.add_argument("--commit", required=True)
    r.add_argument("--name", required=True)
    r.add_argument("--search", action="append")
    r.add_argument("locations", nargs="+")
    m = sub.add_parser("map")
    m.add_argument("--repo", required=True)
    m.add_argument("--target", required=True)
    g = m.add_mutually_exclusive_group(required=True)
    g.add_argument("--report")
    g.add_argument("--backlog")
    m.add_argument("--pathspec", action="append")
    h = sub.add_parser("health")
    h.add_argument("--backlog", action="append", default=[])
    a = ap.parse_args(argv)
    try:
        if a.cmd == "record":
            recs = record(a.repo, a.commit, a.name, a.search or [a.name], a.locations)
            print(json.dumps(recs, indent=1))
            return 0
        if a.cmd == "health":
            print(health(a.backlog), end="")
            return 0
        spec = tuple(a.pathspec) if a.pathspec else PATHSPEC
        bl = read_backlog(a.report, a.backlog)
        if not git_ok(a.repo, "rev-parse", "--verify", "--quiet", f"{a.target}^{{commit}}"):
            raise InputError(f"target {a.target!r} is not a commit in {a.repo!r}")
        if os.environ.get("CONTRACT_CHECKS") == "1":
            if bl.source == "health":
                rebuilt = bl.raw[: len(bl.raw) - bl.from_blocks]
            else:
                rebuilt = bl.raw[len(bl.raw) - len(bl.added) :]
            for obj in rebuilt:
                parse_record(obj)  # each record rebuilt or added from the lines meets precond. 1
            # postcondition 2: what the source says agrees with what was read
            assert (bl.source == "health") == bool(bl.problem), bl
            assert bl.source in ("block", "health") or not bl.unparsed, bl
            assert bl.source == "block" or not bl.added, bl
            assert bl.source == "health" or not bl.from_blocks, bl
            assert bl.source == "health" or not bl.unread, bl
        tsha, items, order = map_backlog(a.repo, a.target, bl.raw, spec)
    except (InputError, GitError) as e:
        print(f"carry_over.py: {e}", file=sys.stderr)
        return 2
    out: dict[str, object] = {"target": tsha, "source": bl.source}
    if bl.source == "health":
        out["block_problem"] = bl.problem
        out["unread_fences"] = bl.unread
    if bl.source in ("block", "health"):
        out["unparsed"] = bl.unparsed
    if bl.added:
        out["lines_added"] = bl.added
    out.update(items=[it.to_json() for it in items], check_order=[o.__dict__ for o in order])
    print(json.dumps(out, indent=1))
    return 1 if bl.unparsed or any(it.status == "error" for it in items) else 0


if __name__ == "__main__":
    sys.exit(main())
