"""Independent, stdlib-only control for relative agreement and required-path checks."""

import base64
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

MEMBERSHIPS = "quantiles/tables/memberships.csv.gz"
METRICS = "eval/metrics.json"
FIGURE = "eval/figures/equity_drawdown.png"
# This intentionally small expectation is sourced from the quantile writer and test.
EXPECTED = {MEMBERSHIPS, METRICS, FIGURE}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC"
)


def write_fixture(root, repetition, with_memberships):
    paths = {METRICS: b'{"rows": 1}\n', FIGURE: PNG}
    if with_memberships:
        csv = b"decision_date,instrument,score,pct,pct_from_top,bucket\n2024-01-02,S1,1,0.5,0.5,1\n"
        paths[MEMBERSHIPS] = gzip.compress(csv, mtime=repetition)
    for name, payload in paths.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)


def read_fixture(root):
    records, figures = {}, set()
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        name = path.relative_to(root).as_posix()
        if path.suffix == ".png":
            assert path.stat().st_size
            figures.add(name)
        elif path.name.endswith(".csv.gz"):
            records[name] = gzip.decompress(path.read_bytes())
        elif path.suffix == ".json":
            records[name] = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise AssertionError(f"Unexpected fixture path {name}")
    assert records and figures
    return records, figures


def measure(root, memberships):
    relative, required = [], []
    reference = None
    for repetition, included in enumerate(memberships):
        output = root / str(repetition)
        write_fixture(output, repetition, included)
        observed = read_fixture(output)
        if reference is None:
            reference = observed
        relative.append(observed == reference)
        paths = observed[0].keys() | observed[1]
        required.append(EXPECTED <= paths)
    return relative, required


with TemporaryDirectory() as directory:
    root = Path(directory)
    outcomes = {
        "complete": measure(root / "complete", [True] * 8),
        "common omission": measure(root / "common", [False] * 8),
        "one-run removal": measure(root / "single", [True] * 4 + [False] + [True] * 3),
    }
    assert outcomes["complete"] == ([True] * 8, [True] * 8)
    assert outcomes["common omission"] == ([True] * 8, [False] * 8)
    one_miss = [True] * 4 + [False] + [True] * 3
    assert outcomes["one-run removal"] == (one_miss, one_miss)
    for label, (relative, required) in outcomes.items():
        print(f"{label}: relative={relative}; expected paths={required}")
