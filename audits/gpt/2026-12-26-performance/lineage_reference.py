"""Audit-only synth-S lineage worksheet. No product modules or actual bundles.

Uses small projected records with fictional IDs, not complete bundle schemas.
Relative equality stands in for equality of semantically compared projections.
"""
from copy import deepcopy
import json

EXPECTED_PROPOSALS = 27  # 20 attempts + seven fixed templates
COUNT_PATHS = ("proposal_rows", "ledger_count", "factor_count", "signal_count",
               "eval_count", "dsr_count")
BASE = dict(
    random_attempts=20, proposal_rows=27, ledger_count=27, factor_count=27,
    signal_count=27, eval_count=27, dsr_count=27,
    family=["first", "second"], confirmation_order=["first", "second"],
    factor_files=["first", "second"], selected="first", signal_factor="first",
    verdict_factor="first", factor_status="rejected", verdict_status="rejected",
    ledger_experiment="experiment-a", config_experiment="experiment-a",
    factor_experiment="experiment-a", signal_experiment="experiment-a",
    verdict_experiment="experiment-a", market_id="market-a", signal_market="market-a",
    market_digest="market-content-a", ledger_market_digest="market-content-a",
    config_market_digest="market-content-a", factor_market_digest="market-content-a",
    eval_market_digest="market-content-a", quantile_market_digest="market-content-a",
    universe_bundle_digest="universe-content-a", ledger_universe_digest="universe-content-a",
    config_universe_digest="universe-content-a", confirmation_horizon=5,
    factor_horizon=5, signal_horizon=5, evidence_horizon=5,
    signal_digest="signals-a", eval_signal_digest="signals-a", quantile_signal_digest="signals-a",
    experiment_records=1, confirmation_use="confirmatory",
    confirmation_start="2020-05-04", first_signal="2020-05-05",
)

def validate(record):
    failures = []
    def require(label, predicate):
        if not predicate:
            failures.append(label)
    def same(*labels):
        return len({record[label] for label in labels}) == 1

    require("proposal_count", record["random_attempts"] == 20 and all(
        type(record[key]) is int and record[key] == EXPECTED_PROPOSALS for key in COUNT_PATHS))
    family = record["family"]
    require("ordered_family", bool(family) and len(family) == len(set(family))
            and family == record["confirmation_order"])
    require("factor_inventory", sorted(family) == sorted(record["factor_files"]))
    require("rank_one", bool(family) and record["selected"] == family[0]
            and same("selected", "signal_factor", "verdict_factor"))
    require("verdict_preservation", same("factor_status", "verdict_status"))
    require("experiment", record["experiment_records"] == 1 and same(
        "ledger_experiment", "config_experiment", "factor_experiment",
        "signal_experiment", "verdict_experiment"))
    require("fresh_ledger", record["confirmation_use"] == "confirmatory")
    require("market", same("market_id", "signal_market") and same(
        "market_digest", "ledger_market_digest", "config_market_digest",
        "factor_market_digest", "eval_market_digest", "quantile_market_digest"))
    require("universe", same("universe_bundle_digest", "ledger_universe_digest",
                             "config_universe_digest"))
    require("signals", same("signal_digest", "eval_signal_digest", "quantile_signal_digest"))
    require("horizon", same("confirmation_horizon", "factor_horizon", "signal_horizon",
                            "evidence_horizon"))
    require("signal_start", record["first_signal"] >= record["confirmation_start"])
    return failures

def variant(**changes):
    return {**deepcopy(BASE), **changes}

def compare(case, warmup, sample, relative, failures):
    assert (warmup == sample) is relative
    assert validate(sample) == failures
    return dict(case=case, relative_equal=relative, acceptance_failures=failures)

if __name__ == "__main__":
    cases = [
        ("valid_rank_one_rejected_confirmation", BASE, BASE, True, []),
        ("valid_rank_one_later_first_available_score", variant(first_signal="2020-05-07"),
         variant(first_signal="2020-05-07"), True, []),
        ("equal_wrong_rank", variant(selected="second", signal_factor="second", verdict_factor="second"),
         variant(selected="second", signal_factor="second", verdict_factor="second"), True, ["rank_one"]),
        ("equal_reordered_confirmation", variant(confirmation_order=["second", "first"]),
         variant(confirmation_order=["second", "first"]), True, ["ordered_family"]),
        ("equal_wrong_experiment", variant(signal_experiment="old", verdict_experiment="old"),
         variant(signal_experiment="old", verdict_experiment="old"), True, ["experiment"]),
        ("equal_stale_eval_signal", variant(eval_signal_digest="stale"),
         variant(eval_signal_digest="stale"), True, ["signals"]),
        ("equal_mismatched_universe", variant(ledger_universe_digest="stale"),
         variant(ledger_universe_digest="stale"), True, ["universe"]),
        ("equal_horizon_change", variant(evidence_horizon=10),
         variant(evidence_horizon=10), True, ["horizon"]),
        ("equal_training_period_score", variant(first_signal="2020-05-01"),
         variant(first_signal="2020-05-01"), True, ["signal_start"]),
        ("one_sided_stale_eval_signal", BASE, variant(eval_signal_digest="stale"), False, ["signals"]),
        ("coherent_but_globally_wrong_rank", variant(family=["second", "first"],
         confirmation_order=["second", "first"], selected="second", signal_factor="second", verdict_factor="second"),
         variant(family=["second", "first"], confirmation_order=["second", "first"],
                 selected="second", signal_factor="second", verdict_factor="second"), True, []),
    ]
    print(json.dumps({"scope": "synthetic projected objects; neither product nor full semantic gate executed",
                      "cases": [compare(*case) for case in cases],
                      "limits": "Cross-output agreement cannot establish the true development ranking, reproduction of scores, typed payload validity or true digests."}, indent=2))
