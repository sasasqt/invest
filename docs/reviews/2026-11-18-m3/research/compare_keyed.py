"""Compares two output folders of `run_cli.sh` or `run_cli_y.sh` up to a cut date, by key.

Usage: python compare_keyed.py <base outputs> <other outputs> <cut date>
       [--rtol R] [--atol A] [--rescaled-prices]

Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-03). The comparers of
2026-11-18, `perturb/compare.py` and `yahoo/compare_y.py`, are kept, apart from their exit code
and the refusal of a cut that leaves nothing to compare; this one adds what they leave out. For
every dated table both runs wrote it matches rows by key, reports keys only one side has, and
compares every other column, text exactly and numbers within `--rtol` and `--atol` (default 0
each: equal values after the CSV round trip).

Rows compared: signals, memberships, daily rows and trades dated up to the cut; daily IC and
bucket returns whose label interval (open t+1 to open t+1+h) ends by the cut; episodes closed
by the cut. Not compared, and listed in the output: tables and files that summarise the whole
sample, which must differ when the data after the cut differs.

`--rescaled-prices` is for a later corporate action that rescales the bars before the cut:
trades then record other prices and shares by design. Instead of equality it checks that each
instrument's prices moved by one constant factor and its shares by the inverse; where a trade
has no price, its shares must be equal.

Exit code 1 when anything differs, when a table has no row to compare (a cut so early that no
label is complete by then, since 2027-01-01, INV-PR61-003), or when no signals or diagnostics
were found. Check the number of tables too: a run whose exports failed has fewer.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias

import numpy as np
import numpy.typing as npt
import pandas as pd

from invest_data.schemas import read_signals

Mask: TypeAlias = npt.NDArray[np.bool_]


@dataclass(frozen=True)
class Tolerance:
    relative: float
    absolute: float


@dataclass(frozen=True)
class Table:
    name: str
    key: tuple[str, ...]
    base: pd.DataFrame
    other: pd.DataFrame


def _csv(path: Path, dates: list[str]) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=dates, float_precision="round_trip")


def _label_cut(base: pd.DataFrame, diag: Path, cut: pd.Timestamp) -> pd.Timestamp | None:
    """The last decision date whose label [t+1, t+1+h] ends by the cut; None if there is none."""
    horizon = int(json.loads((diag / "config.json").read_text(encoding="utf-8"))["horizon"])
    sessions = base["date"].sort_values().reset_index(drop=True)
    complete = int((sessions <= cut).sum()) - 1 - horizon
    return pd.Timestamp(sessions.iloc[complete - 1]) if complete > 0 else None


def tables(a: Path, b: Path, cut: pd.Timestamp) -> Iterator[Table]:
    """Every dated table of either run, cut to the rows known at the cut."""

    def folders(pattern: str) -> list[str]:
        return sorted({p.name for root in (a, b) for p in root.glob(pattern)})

    pair = ("decision_date", "instrument")
    for sig in folders("sig*"):
        x, y = (read_signals(root / sig)[1] for root in (a, b))
        yield Table(sig, pair, x[x["decision_date"] <= cut], y[y["decision_date"] <= cut])
    for diag in folders("diag*"):
        for name in ("daily_ic.csv", "quantile_returns.csv"):
            x, y = (_csv(root / diag / "tables" / name, ["date"]) for root in (a, b))
            last = _label_cut(x, a / diag, cut)
            known = [f.iloc[:0] if last is None else f[f["date"] <= last] for f in (x, y)]
            yield Table(f"{diag}/{name}", ("date",), *known)
    dated: list[tuple[str, tuple[str, ...], str, list[str]]] = [
        ("eval/tables/daily.csv", ("date",), "date", ["date"]),
        ("eval/tables/trades.csv", ("date", "instrument"), "date", ["date", "decision_date"]),
        (
            "eval/tables/episodes.csv",
            ("instrument", "side", "entry_date"),
            "exit_date",
            ["entry_date", "exit_date"],
        ),
        ("quant/tables/daily_returns.csv.gz", ("date",), "date", ["date"]),
        (
            "quant/tables/memberships.csv.gz",
            ("decision_date", "instrument"),
            "decision_date",
            ["decision_date"],
        ),
    ]
    for path, key, col, dates in dated:
        x, y = (_csv(root / path, dates) for root in (a, b))
        yield Table(path, key, x[x[col] <= cut], y[y[col] <= cut])


def _cells(x: pd.Series, y: pd.Series, tol: Tolerance) -> Mask:
    """True where two aligned columns differ."""
    if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
        p, q = x.to_numpy(float), y.to_numpy(float)
        far: Mask = ~np.isclose(p, q, rtol=tol.relative, atol=tol.absolute, equal_nan=True)
        return far
    gone = x.isna().to_numpy() | y.isna().to_numpy()
    both = x.isna().to_numpy() & y.isna().to_numpy()
    text: Mask = np.where(gone, ~both, x.astype(str).to_numpy() != y.astype(str).to_numpy())
    return text


def _rescale_problems(x: pd.DataFrame, y: pd.DataFrame, tol: Tolerance) -> list[str]:
    """Filled trades: one price factor per instrument, and the same notional."""
    factor = (y["price"] / x["price"]).dropna()
    spread = factor.groupby(level="instrument").agg(lambda f: f.max() / f.min() - 1)
    bad = int((spread > tol.relative).sum())
    out = [f"{bad} instruments without one constant price factor"] if bad else []
    for c in ("price", "shares"):
        one_side = x[c].isna().to_numpy() != y[c].isna().to_numpy()
        if one_side.any():
            out.append(f"{int(one_side.sum())} rows with {c} on one side only")
    unpriced = x["price"].isna().to_numpy()
    product = _cells(x["price"] * x["shares"], y["price"] * y["shares"], tol)
    unequal = np.where(unpriced, _cells(x["shares"], y["shares"], tol), product)
    return out + ([f"{int(unequal.sum())} price x shares differ"] if unequal.any() else [])


def compare(table: Table, tol: Tolerance, rescaled: bool) -> tuple[list[str], int, int]:
    """Problems, rows compared and columns compared for one table."""
    key = list(table.key)
    x, y = (f.set_index(key).sort_index() for f in (table.base, table.other))
    if not x.index.is_unique or not y.index.is_unique:
        return [f"key {key} is not unique"], 0, 0
    problems = []
    only_x, only_y = x.index.difference(y.index), y.index.difference(x.index)
    if len(only_x) or len(only_y):
        problems.append(f"{len(only_x)} keys only in base, {len(only_y)} only in other")
    if set(x.columns) != set(y.columns):
        problems.append(f"columns differ: {sorted(set(x.columns) ^ set(y.columns))}")
    common = x.index.intersection(y.index)
    x, y = x.loc[common], y.loc[common]
    skip = {"price", "shares"} if rescaled and table.name.endswith("trades.csv") else set()
    columns = [c for c in x.columns if c in y.columns and c not in skip]
    for c in columns:
        bad = _cells(x[c], y[c], tol)
        if bad.any():
            problems.append(
                f"{c}: {int(bad.sum())} differ, first at {common[int(np.flatnonzero(bad)[0])]}"
            )
    if skip:
        problems += _rescale_problems(x, y, tol)
    return problems, len(common), len(columns)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("other", type=Path)
    parser.add_argument("cut", type=pd.Timestamp)
    parser.add_argument("--rtol", type=float, default=0.0)
    parser.add_argument("--atol", type=float, default=0.0)
    parser.add_argument("--rescaled-prices", action="store_true")
    args = parser.parse_args()
    tol = Tolerance(args.rtol, args.atol)
    print(f"base {args.base.name}, other {args.other.name}")
    failed = compared = missing = 0
    names = []
    for table in tables(args.base, args.other, args.cut):
        problems, rows, columns = compare(table, tol, args.rescaled_prices)
        compared += rows
        names.append(table.name)
        if problems or not rows:
            failed += 1
            print(f"DIFF {table.name}: {'; '.join(problems) or 'no comparable row up to the cut'}")
        else:
            on = "+".join(table.key)
            print(f"same {table.name}: {rows} rows matched on {on}, {columns} columns")
    for kind in ("sig", "diag"):
        if not any(name.startswith(kind) for name in names):
            missing += 1
            print(f"DIFF {kind}*: no such output on either side")
    if args.rescaled_prices:
        print("trades.csv: price and shares checked for one factor per instrument, not equality")
    print("not compared (whole-sample summaries): eval metrics, statistics, verdict and report;")
    print("  diagnostics metrics, quantile_summary and tail_returns; quantiles portfolios.csv,")
    print("  quantiles.json and report; episodes still open or closed after the cut")
    print(f"cut {args.cut.date()}, rtol {args.rtol:g}, atol {args.atol:g}:")
    print(f"  {failed} of {len(names)} tables differ, {compared} rows compared")
    return 1 if failed or missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
