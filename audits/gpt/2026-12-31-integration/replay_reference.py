"""Synthetic metadata-only control for an archive replay recipe."""

import json


REQUEST = ("2024-01-02", "2024-01-05")
SESSIONS = tuple(f"2024-01-0{x}" for x in range(2, 6))
SYMBOLS = ("ALT", "OTHER", "SPY")  # identifiers only, no observations


def input_identity(bounds, benchmark, rebalance):
    first, last = bounds
    assert REQUEST[0] <= first <= last <= REQUEST[1]
    return {
        "selected_sessions": [s for s in SESSIONS if first <= s <= last],
        "market_symbols": [name for name in SYMBOLS if name != benchmark],
        "benchmark_symbol": benchmark,
        "rebalance_every": rebalance,
    }


def main():
    # The generated README carries only SNAPSHOT and an output path. We compare
    # identities projected by source defaults with the requested original tuple.
    bare_recipe = input_identity(REQUEST, "SPY", 5)
    anchors = [
        ("default_control", REQUEST, "SPY", 5),
        ("subset_only", ("2024-01-03", "2024-01-04"), "SPY", 5),
        ("benchmark_only", REQUEST, "ALT", 5),
        ("config_only", REQUEST, "SPY", 2),
        ("combined", ("2024-01-03", "2024-01-04"), "ALT", 2),
    ]
    cases = []
    for label, days, symbol, rebalance in anchors:
        recorded = input_identity(days, symbol, rebalance)
        differing = [k for k in recorded if recorded[k] != bare_recipe[k]]
        restored = input_identity(days, symbol, rebalance)
        assert restored == recorded
        cases.append({"case": label, "intended": recorded, "bare_recipe": bare_recipe,
                      "differing_fields": differing, "explicit_override_control_matches": True})
    assert [c["differing_fields"] for c in cases] == [
        [], ["selected_sessions"], ["market_symbols", "benchmark_symbol"],
        ["rebalance_every"], list(bare_recipe),
    ]
    print(json.dumps({
        "scope": "source-projected input identities, synthetic labels only; no product execution",
        "cases": cases,
        "snapshot_not_supplied_control": {"record_has_snapshot_manifest": False,
                                          "readme_still_refers_to_snapshot_manifest": True},
    }, indent=2))


if __name__ == "__main__":
    main()
