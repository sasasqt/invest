"""Audit-only state-table reference for synthetic optional input identities."""
import itertools
import json

STATES = {
    "absent": (False, None),
    "legacy_unknown": (True, None),
    "verified_A": (True, "logical-content-A"),
    "verified_B": (True, "logical-content-B"),
}

def sourced_comparison(recorded, exported):
    _, recorded_value = recorded
    supplied, export_value = exported
    if supplied and export_value is None:
        return "refuse_hashless_export"
    return "match" if export_value == recorded_value else "refuse_mismatch"

def provenance_expectation(recorded, exported):
    if recorded == (False, None) and exported == (False, None):
        return "match"
    if recorded[0] and exported[0] and recorded[1] and recorded[1] == exported[1]:
        return "match"
    return "refuse_or_unbound"

def main():
    pairs = []
    for sidecar in ("universe", "fundamentals"):
        for (previous, previous_state), (current, current_state) in itertools.product(STATES.items(), repeat=2):
            pairs.append({"sidecar": sidecar, "recorded": previous, "exported": current,
                          "sourced": sourced_comparison(previous_state, current_state),
                          "expected": provenance_expectation(previous_state, current_state)})
    false_equivalence = sorted((p["sidecar"], p["recorded"], p["exported"]) for p in pairs
                               if p["sourced"] == "match" and p["expected"] != "match")
    assert false_equivalence == [("fundamentals", "legacy_unknown", "absent"),
                                 ("universe", "legacy_unknown", "absent")]
    bars = {"SyntheticA", "SyntheticB"}
    later_membership = {"SyntheticA"}
    example = {"on_boundary_close": "January 3 (synthetic session)", "observed_bar_names": sorted(bars),
               "with_membership": sorted(bars & later_membership), "without_membership": sorted(bars)}
    assert example["with_membership"] == ["SyntheticA"] and len(example["without_membership"]) == 2
    print(json.dumps({"test_kind": "standalone reference; no repository modules or product execution",
                      "comparison_only": pairs, "false_equivalence": false_equivalence,
                      "membership_control": example}, indent=2))

if __name__ == "__main__":
    main()
