"""Audit-only state-table check. Imports no repository packages or data."""
import json

ABSENT = ("absent", None)
UNKNOWN = ("supplied", None)
A = ("supplied", "verified-logical-content-A")
B = ("supplied", "verified-logical-content-B")
MISSING = {"key": "missing"}
options = ("universe", "fundamentals")
tests = []


def digest(state):
    return state[1]


def observable_legacy(state):
    return {"key": "present", "value": digest(state)}


def legacy_record_accepts(record, export):
    supplied, value = export
    return (
        record["key"] == "present"
        and (supplied == "absent" or value is not None)
        and record["value"] == value
    )


def provenance_proved(producer, export):
    if producer == ABSENT:
        return export == ABSENT
    return digest(producer) is not None and producer == export


for opt in options:
    for label, producer, current, expected in (
        ("true omission", ABSENT, ABSENT, (True, True)),
        ("legacy hashless vs omitted", UNKNOWN, ABSENT, (True, False)),
        ("legacy hashless still supplied", UNKNOWN, UNKNOWN, (False, False)),
        ("hashed supplied vs omitted", A, ABSENT, (False, False)),
        ("matching hashed supplied", A, A, (True, True)),
        ("different hashed supplied", A, B, (False, False)),
        ("omitted vs supplied", ABSENT, A, (False, False)),
    ):
        result = legacy_record_accepts(observable_legacy(producer), current), provenance_proved(producer, current)
        assert result == expected, (opt, label, result)
        tests.append(dict(option=opt, case=label, current_equality=result[0], exact_input_proved=result[1]))
    assert not legacy_record_accepts(MISSING, ABSENT)
    tests.append(dict(option=opt, case="missing key vs omitted", current_equality=False, exact_input_proved=False))

assert observable_legacy(ABSENT) == observable_legacy(UNKNOWN)
with_membership = sorted({"A", "B", "C"} & {"A", "B"})
without_membership = sorted({"A", "B", "C"})
assert set(without_membership) - set(with_membership) == {"C"}
assert set(with_membership) <= set(without_membership)
# Integer sessions here are stand-ins for disjoint date windows. This explicitly
# models the exact-repeat shortcut and, independently, which sessions were tested.
previous_development = {1, 2}
confirmation = {4, 5}
assert not previous_development & confirmation
ledger_controls = []
for title, same_identity, previous_family_tested, expected in (
    ("legacy identity alias, previous empty", True, False, "repeat"),
    ("distinct identity, previous empty", False, False, "confirmatory"),
    ("distinct identity, previous nonempty", False, True, "overlap"),
    ("same identity, previous nonempty", True, True, "repeat"),
):
    observed = previous_development | (confirmation if previous_family_tested else set())
    reason = "repeat" if same_identity else "overlap" if confirmation & observed else "confirmatory"
    assert reason == expected
    ledger_controls.append({"case": title, "classification": reason})

print(json.dumps({
    "scope": "Synthetic record and membership relationships only; no product execution.",
    "observations": tests,
    "ledger_controls": ledger_controls,
    "same_observed_legacy_record": observable_legacy(ABSENT),
    "scores_keys_if_nonmissing": {"members_only": with_membership, "no_membership": without_membership},
}, indent=2))
