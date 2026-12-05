"""Atheris fuzz target for carry_over.py's parsers of untrusted input (rule 19).

Run: CONTRACT_CHECKS=1 .venv/bin/python fuzz_carry.py -atheris_runs=200000 corpus/
Properties: report_backlog returns a Backlog whose records (from the block, or rebuilt from
the 3b-unread lines plus those of any block that reads) are a list, and json_array a list or
ValueError; parse_record and parse_entry return a Record that satisfies CONTRACT.md
precondition 1, or raise ValueError; a record parse_record accepts reads back from its 3b-unread
line unchanged (postcondition 12).
Any other exception is a finding.
"""

import os
import sys

import atheris

os.environ["CONTRACT_CHECKS"] = "1"
with atheris.instrument_imports():
    import carry_over as co


def check(rec: "co.Record") -> None:
    assert rec.line >= 1 and not isinstance(rec.line, bool)
    assert (
        rec.name
        and rec.search
        and rec.path
        and not rec.path.startswith("/")
        and ".." not in rec.path.split("/")
    )
    assert "\n" not in rec.path and "\0" not in rec.path
    assert co.HEX.fullmatch(rec.commit)
    assert isinstance(rec.search, tuple) and len(set(rec.search)) == len(rec.search)
    assert all(isinstance(s, str) and s and "\n" not in s and "\0" not in s for s in rec.search)


KEYS = ["name", "search", "path", "line", "commit", "text"]
OPENING = co.re.compile(r"^[ \t]*```json 3b-backlog[ \t]*\n", co.re.M)


def exact(v: object) -> str:
    return co.json.dumps(v, sort_keys=True)  # JSON types kept apart: true is not 1


FULL = "invest-mine confirm"
SEEN: set[str] = set()


def value(fdp: "atheris.FuzzedDataProvider") -> object:
    kind = fdp.ConsumeIntInRange(0, 8)
    SEEN.add(f"value:{kind}")
    if kind == 0:
        return fdp.ConsumeIntInRange(-3, 10**6)
    if kind == 1:
        return fdp.ConsumeBool()
    if kind == 2:
        return None
    if kind == 3:
        return [fdp.ConsumeUnicodeNoSurrogates(5)]
    if kind == 4:
        return fdp.ConsumeFloat()
    if kind == 8:  # a spelling list: several strings, some empty, repeated or with a newline
        pool = ["`confirm", "invest-mine confirm", "", "a\nb", "x\0", "`confirm"]
        return [
            fdp.PickValueInList(pool) if fdp.ConsumeBool() else fdp.ConsumeUnicodeNoSurrogates(6)
            for _ in range(fdp.ConsumeIntInRange(0, 4))
        ]
    if kind == 5:
        return fdp.PickValueInList(
            [
                "R.md",
                "a/../b",
                "/abs",
                "docs/x y.md",
                "a\nb",
                "a\0b",
                "..",
                "0123abc",
                "ABCDEF0",
                "abcdef01234567890abcdef01234567890abcdef0",
                "",
            ]
        )
    return fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 50))


def structured(fdp: "atheris.FuzzedDataProvider") -> None:
    obj: dict[str, object] = {}
    for k in KEYS:
        if fdp.ConsumeIntInRange(0, 9) > 0:
            obj[k] = value(fdp)
    try:
        rec = co.parse_record(obj)
    except ValueError:
        SEEN.add("record:rejected")
        return
    SEEN.add("record:accepted")
    check(rec)
    back = co.parse_entry("- " + co.entry_line(rec))  # postcondition 12: the line reads back
    assert back == rec, (back, rec)


def entry(fdp: "atheris.FuzzedDataProvider") -> None:
    """A 3b-unread line: a real one with a fuzzed cut or splice, or fuzzed text after the mark."""
    if fdp.ConsumeBool():
        good = co.Record(
            "invest-mine confirm",
            ("invest-mine confirm", "`confirm"),
            "docs/Quick Start.md",
            12,
            "a95aacc",
            'say "hi" @x: spellings ',
        )
        ln = "- " + co.entry_line(good)
        cut = fdp.ConsumeIntInRange(0, len(ln))
        ln = ln[:cut] + fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 8)) + ln[cut:]
    else:
        ln = "3b-unread " + fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 200))
    try:
        rec = co.parse_entry(ln)
    except ValueError:
        SEEN.add("entry:rejected")
        return
    SEEN.add("entry:accepted")
    check(rec)


def one(data: bytes) -> None:
    fdp = atheris.FuzzedDataProvider(data)
    pick = fdp.ConsumeIntInRange(0, 3)
    if pick == 0:
        structured(fdp)
        return
    if pick == 1:
        entry(fdp)
        return
    # every choice before the text: ConsumeUnicodeNoSurrogates would use up the rest of the input
    is_report = fdp.ConsumeBool()
    wrap = fdp.ConsumeBool()
    ver = fdp.PickValueInList(["", "3.3", "3.2.1", "3.10", "4.0", "3.99999", "3"])
    lines = fdp.ConsumeIntInRange(0, 3)  # 3b-unread lines: none, real ones, real cut, fuzzed
    body = fdp.ConsumeIntInRange(0, 3)  # fuzzed text, "[]", a real record array, or compact JSON
    # 1: a longer-label fence before the block; 2: two blocks; 3: an opening fence without its
    # closing fence before the block (INV-PR71-008); 4: a second block holding a bad copy
    # (INV-PR71-007); 5: a block opened after a list marker before the block (INV-PR71-010)
    other = fdp.ConsumeIntInRange(0, 5)
    marker = fdp.PickValueInList(["- ", "* ", "+ ", "1. ", "9) ", "> - ", "  - 1. ", "-\t"])
    text = fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 300))
    good = co.Record(FULL, (FULL, "`confirm"), "docs/Quick Start.md", 12, "a95aacc", "x")
    if body == 1:
        text = "[]"
    elif body == 2:
        text = co.json.dumps([co.record_json(good), text], indent=1)
    elif body == 3:  # one line, its text ending in the mark (INV-PR71-005)
        late = co.Record(good.name, good.search, good.path, good.line, good.commit, "x 3b-unread ")
        text = co.json.dumps([co.record_json(late)])
    bad = {**co.record_json(good), "line": True}  # equal to line 1 in Python, not a record
    if wrap:
        blk = "```json 3b-backlog\n" + text + "\n```\n"
        fence = {
            1: "```json 3b-backlog-example\n[{}]\n```\n",
            3: "```json 3b-backlog\n[{\n",
            5: marker + "```json 3b-backlog\n  [{}]\n  ```\n",
        }
        after = {2: "\n" + blk, 4: "\n```json 3b-backlog\n" + co.json.dumps([bad]) + "\n```\n"}
        text = "# r\n" + fence.get(other, "") + blk + after.get(other, "")
        is_report = True
    if ver:  # a report header naming a skill version
        text = f"Main at abc1234. Run: m, e, skill v{ver}.\n" + text
    ln = "- " + co.entry_line(good)
    if lines == 1:
        text += f"\n{ln}\n{ln}\n"
    elif lines == 2:
        cut = fdp.ConsumeIntInRange(0, len(ln))
        text += f"\n{ln}\n{ln[:cut]}\n"
    elif lines == 3:
        text += "\n- 3b-unread " + fdp.ConsumeUnicodeNoSurrogates(60) + "\n"
    if is_report:
        bl = co.report_backlog(text)
        assert bl.source in ("block", "health", "none")
        assert (bl.source == "health") == bool(bl.problem)
        assert bl.source != "none" or not bl.unparsed
        items = bl.raw
        if bl.source == "health":
            for obj in items[: len(items) - bl.from_blocks]:
                check(co.parse_record(obj))  # every record rebuilt from a line meets precondition 1
            # every block that reads, from any opening line, keeps its records (compared as
            # exact JSON: true is not 1), and its own lines are never named
            for o in OPENING.finditer(text):
                m = co.BLOCK.match(text, o.start())
                if m is None:
                    continue
                try:
                    objs = co.json_array(m.group(1))
                except ValueError:
                    continue
                span = range(text.count("\n", 0, m.start()) + 1, text.count("\n", 0, m.end()) + 2)
                assert not any(u["line"] in span for u in bl.unparsed), (text, bl.unparsed)
                kept = {exact(x) for x in items}
                for obj in objs:
                    try:
                        key = co.record_json(co.parse_record(obj))
                    except ValueError:
                        key = obj
                    assert exact(key) in kept or exact(obj) in kept, (text, items)
        SEEN.add(f"report:{bl.source}" + (":unparsed" if bl.unparsed else ""))
        if bl.source == "block":  # the read block's own lines are never named (postcondition 12)
            m = co.BLOCK.search(text)
            assert m is not None
            span = range(text.count("\n", 0, m.start()) + 1, text.count("\n", 0, m.end()) + 2)
            assert not any(u["line"] in span for u in bl.unparsed), (text, bl.unparsed)
        if wrap and body == 3 and lines == 0 and other < 2:  # a good block alone is read,
            assert bl.source == "block" and len(bl.raw) == 1 and not bl.unparsed, bl  # any fence
            SEEN.add("report:compact-block" + (":other-fence" if other else ""))
        if wrap and body in (2, 3) and lines < 2 and other in (2, 3, 4):  # records kept
            assert bl.source == "health" and len(bl.raw) >= 1 and not bl.unparsed, bl
            SEEN.add(f"report:two-blocks:{other}:{body}")
            if other == 4:  # the bad copy is kept apart from any good record
                assert exact(bad) in {exact(x) for x in bl.raw}, bl
        if wrap and other == 5:  # a listed fence is one the script cannot read: rebuilt
            want = "the report has a 3b-backlog fence this script cannot read, or no closing fence"
            assert bl.source == "health" and bl.problem == want, bl
            SEEN.add(f"report:listed-fence:{body}")
    else:
        try:
            items = co.json_array(text)
        except ValueError:
            SEEN.add("backlog:rejected")
            return
        SEEN.add("backlog:accepted" + (":nonempty" if items else ":empty"))
    assert isinstance(items, list)
    for obj in items:
        try:
            rec = co.parse_record(obj)
        except ValueError:
            continue
        check(rec)


if __name__ == "__main__":
    import atexit

    atexit.register(lambda: print("generated kinds:", sorted(SEEN), file=sys.stderr))
    atheris.Setup(sys.argv, one)
    atheris.Fuzz()
