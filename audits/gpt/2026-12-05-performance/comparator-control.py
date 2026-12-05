"""Standalone value controls. This does not import or execute the repository."""

import hashlib
import json


ROOT_A = "/work/workflow-cases/S-0"
ROOT_B = "/work/workflow-cases/S-1"
CHILD = "/mining/ledger.jsonl"


def canonical(kind, value):
    if kind == "json":
        return json.dumps({"ledger": value}, sort_keys=True).encode()
    if kind == "jsonl":
        return json.dumps([{"ledger": value}], sort_keys=True).encode()
    return f"ledger: {value}\n".encode()


def checked_pairs():
    return [
        ("literal-placeholder-alias", ROOT_A + CHILD, "$RUN" + CHILD, False),
        ("sibling-path-alias", ROOT_A + "-archive" + CHILD, ROOT_B + "-archive" + CHILD, False),
        ("stable-sibling-path", ROOT_A + "-archive" + CHILD, ROOT_A + "-archive" + CHILD, True),
        ("same-relative-child", ROOT_A + CHILD, ROOT_B + CHILD, True),
        (
            "different-relative-child",
            ROOT_A + CHILD,
            ROOT_B + "/mining/other.jsonl",
            False,
        ),
        ("outside-root", "/outside/first.jsonl", "/outside/second.jsonl", False),
    ]


observations = []
for _ in range(2):
    for kind in ("json", "jsonl", "text"):
        for case, before, after, expect_equal in checked_pairs():
            left = canonical(kind, before.replace(ROOT_A, "$RUN"))
            right = canonical(kind, after.replace(ROOT_B, "$RUN"))
            observations.append(
                {
                    "kind": kind,
                    "case": case,
                    "expected_equal": expect_equal,
                    "observed_equal": left == right,
                    "left_sha256": hashlib.sha256(left).hexdigest(),
                    "right_sha256": hashlib.sha256(right).hexdigest(),
                }
            )

half = len(observations) // 2
first, second = observations[:half], observations[half:]
assert first == second
assert {row["case"] for row in first if row["expected_equal"] != row["observed_equal"]} == {
    "literal-placeholder-alias",
    "sibling-path-alias",
    "stable-sibling-path",
}
assert sum(row["expected_equal"] != row["observed_equal"] for row in first) == 9
print(json.dumps({"identical_repeats": 2, "format_cases_per_repeat": first}, indent=2))
