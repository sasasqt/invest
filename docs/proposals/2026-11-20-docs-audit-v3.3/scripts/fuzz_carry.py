"""Atheris fuzz target for carry_over.py's parsers of untrusted input (rule 19).

Run: CONTRACT_CHECKS=1 .venv/bin/python fuzz_carry.py -atheris_runs=200000 corpus/
Property: parse_backlog_text returns a list or raises InputError; parse_record returns a Record that
satisfies CONTRACT.md precondition 1, or raises ValueError. Any other exception is a finding.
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
    assert co.HEX.match(rec.commit)


KEYS = ["name", "search", "path", "line", "commit", "text"]
SEEN: set[str] = set()


def value(fdp: "atheris.FuzzedDataProvider") -> object:
    kind = fdp.ConsumeIntInRange(0, 7)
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


def one(data: bytes) -> None:
    fdp = atheris.FuzzedDataProvider(data)
    if fdp.ConsumeBool():
        structured(fdp)
        return
    is_report = fdp.ConsumeBool()
    text = fdp.ConsumeUnicodeNoSurrogates(len(data))
    if fdp.ConsumeBool():
        text = "# r\n```json 3b-backlog\n" + text + "\n```\n"
        is_report = True
    try:
        items = co.parse_backlog_text(text, is_report)
    except co.InputError:
        SEEN.add("backlog:rejected")
        return
    SEEN.add(
        "backlog:accepted"
        + (":report" if is_report else ":json")
        + (":nonempty" if items else ":empty")
    )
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
