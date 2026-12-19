"""Audit-only synth-S evidence model. No product modules or actual output bytes."""

import csv
import gzip
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

BUNDLES = ("data/market", "data/universe", "data/fundamentals", "signals")
BUNDLE_FILES = {"manifest.json", "data.parquet"}
COUNT_EXPECTED = 20 + 7  # pinned synth-S request plus stage's seven seed templates
MEMBERSHIP = "quantiles/tables/memberships.csv.gz"
FUNDAMENTALS = "data/fundamentals"
FIGURES = {
    "eval/figures/equity_drawdown.png",
    "eval/figures/diagnostics.png",
    "eval/figures/scenarios.png",
    "quantiles/figures/quantile_portfolios.png",
}
REPORT_FILES = {
    "mining/ledger.jsonl",
    "mining/search/config.json",
    "mining/search/ledger.csv",
    "mining/search/confirmation.csv",
    "eval/config.json",
    "eval/manifest.json",
    "eval/metrics.json",
    "eval/statistics.json",
    "eval/verdict.json",
    "eval/report.md",
    "eval/tables/daily.csv",
    "eval/tables/trades.csv",
    "eval/tables/episodes.csv",
    "eval/tables/scenarios.csv",
    "quantiles/config.json",
    "quantiles/manifest.json",
    "quantiles/quantiles.json",
    "quantiles/report.md",
    "quantiles/tables/portfolios.csv",
    "quantiles/tables/daily_returns.csv.gz",
    MEMBERSHIP,
}
REQUIRED = REPORT_FILES | FIGURES | {f"{p}/{f}" for p in BUNDLES for f in BUNDLE_FILES}
FACTOR = "mining/search/factors/fixture-factor.json"


def fixture(root: Path, *, mtime=1, missing=(), trials=COUNT_EXPECTED, membership=b"A,1\n"):
    """Deliberately minimal toy records, with opaque Parquet and figure placeholders."""
    records = {name: b"fixture\n" for name in REQUIRED | {FACTOR}}
    for name in FIGURES:
        records[name] = b"nonempty figure placeholder"
    for name in REPORT_FILES:
        if name.endswith(".json"):
            records[name] = b"{}"
    for prefix in BUNDLES:
        records[f"{prefix}/manifest.json"] = b"{}"
    records["mining/ledger.jsonl"] = json.dumps(
        {"kind": "experiment", "family": ["fixture-factor"], "n_proposals": trials}
    ).encode() + b"\n"
    records["mining/search/ledger.csv"] = (
        "trial\n" + "".join(f"{i}\n" for i in range(trials))
    ).encode()
    records["signals/manifest.json"] = json.dumps({"metadata": {"n_trials": trials}}).encode()
    records["eval/manifest.json"] = json.dumps({"n_trials": trials}).encode()
    records["eval/statistics.json"] = json.dumps({"deflated_sharpe": {"n_trials": trials}}).encode()
    records["quantiles/tables/daily_returns.csv.gz"] = gzip.compress(b"day,return\n1,0\n", mtime=mtime)
    records[MEMBERSHIP] = gzip.compress(b"instrument,bucket\n" + membership, mtime=mtime)
    for name, content in records.items():
        if name in missing:
            continue
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


def read_artifacts(root: Path) -> dict[str, bytes]:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}


def model_relative_manifest(records: dict[str, bytes]) -> dict[str, bytes]:
    """Model the W5 comparison only for these plain paths and stable toy documents.

    No product implementation is loaded. PNG bytes are outside comparison scope.
    Parsed JSON declarations in these fixtures have no volatile fields.
    """
    assert records and any(k.endswith(".png") and records[k] for k in records)
    normalized = {}
    for path, data in records.items():
        if path.endswith(".csv.gz"):
            normalized[path] = gzip.decompress(data)
        elif path.endswith(".png"):
            assert data
            normalized[path] = b"<present>"
        else:
            normalized[path] = data
    return normalized


def closure_problems(records: dict[str, bytes]) -> list[str]:
    """Audit model of a separate producer-anchored acceptance precondition."""
    problems = [f"missing {name}" for name in sorted(REQUIRED - records.keys())]
    if problems:
        return problems
    row, = [json.loads(line) for line in records["mining/ledger.jsonl"].splitlines()]
    for factor in row["family"]:
        if f"mining/search/factors/{factor}.json" not in records:
            problems.append(f"missing declared factor {factor}")
    proposal_rows = len(list(csv.DictReader(io.StringIO(records["mining/search/ledger.csv"].decode()))))
    counts = {
        "search CSV rows": proposal_rows,
        "experiment n_proposals": row["n_proposals"],
        "signal metadata n_trials": json.loads(records["signals/manifest.json"])["metadata"]["n_trials"],
        "evaluation manifest n_trials": json.loads(records["eval/manifest.json"])["n_trials"],
        "DSR n_trials": json.loads(records["eval/statistics.json"])["deflated_sharpe"]["n_trials"],
    }
    problems.extend(f"{label} = {count}; expected {COUNT_EXPECTED}" for label, count in counts.items()
                    if type(count) is not int or count != COUNT_EXPECTED)
    for fig in sorted(FIGURES):
        if not records[fig]:
            problems.append(f"empty {fig}")
    return problems


def main():
    omitted = tuple(f"{FUNDAMENTALS}/{name}" for name in sorted(BUNDLE_FILES))
    cases = (
        ("complete; gzip timestamps differ", {}, {"mtime": 2}, True, True, True),
        ("both omit required bundle", {"missing": omitted}, {"missing": omitted}, True, False, False),
        ("only measured run omits bundle", {}, {"missing": omitted}, False, True, False),
        ("both omit quantile memberships", {"missing": (MEMBERSHIP,)},
         {"missing": (MEMBERSHIP,)}, True, False, False),
        ("same paths, changed membership content", {}, {"membership": b"A,2\n"}, False, True, True),
        ("both agree on shortened trial budget", {"trials": 26}, {"trials": 26}, True, False, False),
        ("only measured run omits declared factor", {}, {"missing": (FACTOR,)}, False, True, False),
    )
    observations = []
    with TemporaryDirectory(prefix="invest-audit-fixtures-") as directory:
        root = Path(directory)
        for i, (name, left, right, repeat, warm_ok, measured_ok) in enumerate(cases):
            a = read_artifacts(fixture(root / f"{i}-a", **left))
            b = read_artifacts(fixture(root / f"{i}-b", **right))
            same = model_relative_manifest(a) == model_relative_manifest(b)
            pa, pb = closure_problems(a), closure_problems(b)
            assert (same, not pa, not pb) == (repeat, warm_ok, measured_ok), name
            observations.append(dict(case=name, relative_agreement=same,
                                     closure_warmup=pa, closure_measured=pb))
    print(json.dumps({
        "scope": "audit-authored model and toy bytes, not pinned runner execution",
        "expected_proposals": COUNT_EXPECTED,
        "static_required_file_set": sorted(REQUIRED),
        "dynamic_rule": "a file for each family member declared in the experiment ledger",
        "cases": observations
    }, indent=2))


if __name__ == "__main__":
    main()
