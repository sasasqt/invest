"""Model historical RECORD metadata checks with synthetic inputs only.

This is a contract oracle plus a model of scripts/save_run.py:131-152.
It never imports or executes repository code, publishes files, or loads data.
"""
from copy import deepcopy
from hashlib import sha256
import json

source = "c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6"
market = {"id": "synthetic-market", "sha256": sha256(b"synthetic bars").hexdigest()}
signals = {"id": "synthetic-signals", "sha256": sha256(b"synthetic scores").hexdigest()}
benchmark = {"id": "synthetic-bench", "sha256": sha256(b"synthetic ETF").hexdigest()}
config = {"execution": {"min_price": 0.0}, "strategy": {"min_names": 10}}
factor_id = "f_" + sha256(b"close|-1|synthetic-operator-version").hexdigest()[:12]
factor = {"expression": "close", "orientation": -1, "horizon_days": 5,
          "operator_version": "synthetic-operator-version", "factor_id": factor_id}
baseline = {
    "eval": {"market_dataset": market, "signals": signals, "external_benchmark": benchmark,
             "code_revision": source, "code_dirty": False},
    "quantiles": {"market_dataset": market, "signals": signals,
                  "code_revision": source, "code_dirty": False},
    "market": market, "signals": signals, "benchmark": benchmark,
    "eval_config": config, "quantiles_backtest_config": config,
    "frozen_factor": factor, "exported_factor": factor,
    "diagnostics": {"dataset_id": market["id"], "dataset_sha256": market["sha256"],
                    "horizon": 5, "orientation": -1, "expression": "close"},
    "required_complete": True,
}


def source_gate_model(record):
    evaluation = record["eval"]
    return (
        record["required_complete"]
        and (not evaluation["external_benchmark"] or record["benchmark"] is not None)
        and all(record[name]["code_revision"] and record[name]["code_dirty"] is False
                for name in ("eval", "quantiles"))
    )


def correspondence_errors(record):
    errors = []
    evaluation, quantiles = record["eval"], record["quantiles"]
    if evaluation["code_revision"] != quantiles["code_revision"]:
        errors.append("code revision")
    if any(item["market_dataset"] != record["market"] for item in (evaluation, quantiles)):
        errors.append("market input")
    if any(item["signals"] != record["signals"] for item in (evaluation, quantiles)):
        errors.append("signal input")
    if evaluation["external_benchmark"] != record["benchmark"]:
        errors.append("benchmark input")
    if record["eval_config"] != record["quantiles_backtest_config"]:
        errors.append("resolved backtest config")
    if record["frozen_factor"] != record["exported_factor"]:
        errors.append("full frozen factor")
    diagnostics = record["diagnostics"]
    recorded_factor = record["frozen_factor"]
    if (diagnostics["dataset_id"], diagnostics["dataset_sha256"]) != (
        record["market"]["id"], record["market"]["sha256"]
    ):
        errors.append("diagnostics market input")
    if (diagnostics["horizon"], diagnostics["orientation"], diagnostics["expression"]) != (
        recorded_factor["horizon_days"], recorded_factor["orientation"], recorded_factor["expression"]
    ):
        errors.append("diagnostics factor settings")
    return errors


def with_change(path, value):
    record = deepcopy(baseline)
    parent = record
    for segment in path[:-1]:
        parent = parent[segment]
    # Replace the whole named object when changing it. The coherent fixture shares references.
    parent[path[-1]] = value
    return record


def check():
    cases = {
        "coherent": (baseline, []),
        "same-ID horizon-only frozen factor": (
            with_change(("frozen_factor",), {**factor, "horizon_days": 10}),
            ["full frozen factor", "diagnostics factor settings"],
        ),
        "same-ID new evaluator signal hash": (
            with_change(("quantiles", "signals"), {**signals, "sha256": "0" * 64}),
            ["signal input"],
        ),
        "quantiles different backtest config": (
            with_change(("quantiles_backtest_config",), {**config, "strategy": {"min_names": 12}}),
            ["resolved backtest config"],
        ),
        "diagnostics market hash-only": (
            with_change(("diagnostics", "dataset_sha256"), "2" * 64),
            ["diagnostics market input"],
        ),
        "benchmark manifest swapped": (
            with_change(("benchmark",), {**benchmark, "sha256": "3" * 64}),
            ["benchmark input"],
        ),
    }
    rows = []
    for name, (record, expected) in cases.items():
        modeled = source_gate_model(record)
        differences = correspondence_errors(record)
        assert modeled is True and differences == expected, (name, modeled, differences)
        rows.append({"case": name, "source_gate_model_accepts": modeled,
                     "contract_inconsistencies": differences})
    missing = with_change(("required_complete",), False)
    assert source_gate_model(missing) is False
    rows.append({"case": "missing required artifact", "source_gate_model_accepts": False})
    return {"scope": "standalone synthetic metadata model; no product execution",
            "source": source, "cases": rows}


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
