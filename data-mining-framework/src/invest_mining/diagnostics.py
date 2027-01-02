# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Factor diagnostics with the date as the statistical unit (ALPHA_VALIDATION.md §3).

Timing convention (shared with strategy evaluation): a factor value at decision date ``t``
uses data through the close of ``t``; the position is entered at the open of ``t+1`` and
exited at the open of ``t+1+h``. The label interval of decision ``t`` is therefore
sessions ``[t+1, t+1+h]``.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from numbers import Integral
from statistics import NormalDist
from typing import Any, Literal

import numpy as np
import pandas as pd

from invest_mining._typing import unhandled

MIN_CROSS_SECTION = 5
ICMethod = Literal["spearman", "pearson"]
# Recorded with tail tables; before this rule, top f held p > 1 - f (sometimes one name
# more than the bottom tail).
TAIL_RULE = (
    "average-rank percentiles; bottom f holds p <= f; top f holds q <= f, "
    "with q counted from the highest score"
)
# Recorded with decile tables; before this rule, bucket k held ceil(p * n) == k, so the top
# bucket held up to one name more than the bottom bucket.
BUCKET_RULE = (
    "average-rank percentiles; names with p <= q get bucket ceil(p * n), the others "
    "n + 1 - ceil(q * n), so bucket 1 and bucket n mirror each other"
)


def forward_returns(open_: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Open(t+1) -> open(t+1+h) return, indexed by decision date t.

    Instruments that stop trading before the exit have a missing label; coverage is
    reported rather than silently treated as zero.
    """
    if horizon < 1:
        raise ValueError("horizon must be >= 1")
    entry = open_.shift(-1)
    exit_ = open_.shift(-(1 + horizon))
    return (exit_ / entry - 1.0).replace([np.inf, -np.inf], np.nan)


def daily_ic(
    factor: pd.DataFrame, label: pd.DataFrame, method: ICMethod = "spearman"
) -> pd.DataFrame:
    """Per-date cross-sectional correlation. Returns columns ``ic`` and ``n``.

    Dates with fewer than MIN_CROSS_SECTION valid pairs, or constant factor/label values,
    get ``ic = NaN`` (undefined), never zero.
    """
    f, y = factor.align(label, join="inner")
    valid = f.notna() & y.notna()
    f, y = f.where(valid), y.where(valid)
    if method == "spearman":
        f, y = f.rank(axis=1), y.rank(axis=1)
    elif method != "pearson":
        raise unhandled(method, ValueError(f"unknown method {method!r}"))
    n = valid.sum(axis=1)
    fc = f.sub(f.mean(axis=1), axis=0)
    yc = y.sub(y.mean(axis=1), axis=0)
    cov = (fc * yc).sum(axis=1)
    denom = np.sqrt((fc**2).sum(axis=1) * (yc**2).sum(axis=1))
    ic = cov / denom.where(denom > 1e-15)
    ic = ic.where(n >= MIN_CROSS_SECTION)
    return pd.DataFrame({"ic": ic, "n": n})


def newey_west_lags(n: int, horizon: int = 1) -> int:
    """Default HAC lag: max(h, floor(4 (n/100)^(2/9))); overlapping h-day labels need >= h-1."""
    rule = math.floor(4 * (n / 100) ** (2 / 9)) if n > 0 else 0
    return max(horizon, rule)


#: Whether the HAC mean test could be run: ``ok``, too few observations, or a long-run
#: variance of zero (the statistic is undefined).
MeanTestStatus = Literal["ok", "insufficient_data", "undefined"]


@dataclass(frozen=True)
class MeanTest:
    mean: float
    se: float
    t_stat: float
    p_two_sided: float
    p_one_sided: float  # H1: mean > 0
    n: int
    lags: int
    status: MeanTestStatus
    reason: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            k: (None if isinstance(v, float) and not math.isfinite(v) else v)
            for k, v in asdict(self).items()
        }


def newey_west_mean_test(x: pd.Series | np.ndarray, lags: int, min_n: int = 30) -> MeanTest:
    """HAC (Bartlett kernel) test of mean != 0 on a time series, ignoring NaNs."""
    arr = np.asarray(pd.Series(x).dropna(), dtype=float)
    n = len(arr)
    nan = float("nan")
    if n < min_n:
        return MeanTest(nan, nan, nan, nan, nan, n, lags, "insufficient_data", f"n={n}<{min_n}")
    mu = float(arr.mean())
    e = arr - mu
    lr_var = float(e @ e) / n
    for lag in range(1, min(lags, n - 1) + 1):
        w = 1.0 - lag / (lags + 1.0)
        lr_var += 2.0 * w * float(e[lag:] @ e[:-lag]) / n
    if lr_var <= 0:
        return MeanTest(mu, nan, nan, nan, nan, n, lags, "undefined", "zero_dispersion")
    se = math.sqrt(lr_var / n)
    t = mu / se
    nd = NormalDist()
    return MeanTest(mu, se, t, 2 * (1 - nd.cdf(abs(t))), 1 - nd.cdf(t), n, lags, "ok")


def ic_summary(ic: pd.DataFrame, horizon: int) -> dict[str, Any]:
    series = ic["ic"].dropna()
    n = len(series)
    test = newey_west_mean_test(series, newey_west_lags(n, horizon))
    std = float(series.std(ddof=1)) if n > 1 else float("nan")
    return {
        "mean_ic": float(series.mean()) if n else None,
        "std_ic": std if math.isfinite(std) else None,
        # Descriptive ratio (mean / std of daily IC); not a significance test.
        "icir": float(series.mean() / std) if n > 1 and std > 0 else None,
        "positive_share": float((series > 0).mean()) if n else None,
        "valid_dates": n,
        "total_dates": len(ic),
        "mean_cross_section": float(ic["n"][ic["ic"].notna()].mean()) if n else None,
        "hac_test": test.to_dict(),
    }


def _positive_int(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, Integral) or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def sized_dates(factor: pd.DataFrame, n_buckets: int, min_cross_section: int) -> pd.Series:
    """Dates with at least ``max(n_buckets, min_cross_section)`` scored names.

    Deciles and tails use the same dates. The bucket portfolios apply the same threshold
    (``max(buckets, strategy.min_names)``) to decision-time eligible names.
    """
    _positive_int("n_buckets", n_buckets)
    _positive_int("min_cross_section", min_cross_section)
    return factor.notna().sum(axis=1) >= max(n_buckets, min_cross_section)


def assign_buckets(
    factor: pd.DataFrame, n_buckets: int = 10, min_cross_section: int = 1
) -> pd.DataFrame:
    """Per-date symmetric percentile buckets 1..n (ties share a bucket; NaN stays NaN).

    Names in the lower half (``p <= q``) get ``ceil(p * n)`` and the others
    ``n + 1 - ceil(q * n)``, with ``q`` counted from the highest score (``BUCKET_RULE``).
    For at least three buckets, the extremes equal the ``1/n`` tails. With distinct
    scores their populations match; ties can make them unequal. For ten buckets and
    28 distinct names the counts are 2, 3, 3, 3, 3, 3, 3, 3, 3, 2. A name or tie
    group exactly at the median gets ``ceil(p * n)`` either way, so it is not mirrored.
    Only ``sized_dates`` get
    buckets.
    """
    percentiles = tail_percentiles(factor)
    buckets = bucket_numbers(percentiles["bottom"], percentiles["top"], n_buckets)
    buckets.loc[~sized_dates(factor, n_buckets, min_cross_section)] = np.nan
    return buckets


def quantile_returns(
    factor: pd.DataFrame,
    label: pd.DataFrame,
    n_buckets: int = 10,
    min_cross_section: int = 1,
    *,
    min_names: int = 1,
) -> pd.DataFrame:
    """Date x bucket table of equal-weighted mean forward returns (see ``assign_buckets``).

    A bucket's mean on a date needs at least ``min_names`` observed outcomes; otherwise
    it is NaN rather than the return of the few names that have one. ``quantile_summary``
    reports each bucket's counts, coverage and status.
    """
    _positive_int("min_names", min_names)
    f = factor
    y = label.reindex(index=f.index, columns=f.columns)
    b = assign_buckets(f, n_buckets, min_cross_section)
    stacked = pd.DataFrame({"bucket": b.stack(), "ret": y.stack()}).dropna()
    grouped = stacked.groupby([stacked.index.get_level_values(0), "bucket"])["ret"]
    table = grouped.mean().where(grouped.count() >= min_names)
    out = table.unstack("bucket").reindex(index=f.index, columns=range(1, n_buckets + 1))
    out.columns = [f"q{int(c)}" for c in out.columns]
    out.index.name = "date"
    return out


def quantile_summary(
    factor: pd.DataFrame,
    label: pd.DataFrame,
    n_buckets: int = 10,
    min_cross_section: int = 1,
    *,
    min_names: int = 5,
) -> pd.DataFrame:
    """Per-bucket counts, coverage and status, with the rule ``tail_returns`` applies.

    A bucket is ``insufficient_data`` and gets no mean return if it holds fewer than
    ``min_names`` names on any sized date, has fewer than ``min_names`` observed outcomes
    on any date with observable labels among scored names, or has no usable dates.
    """
    _positive_int("min_names", min_names)
    y = label.reindex(index=factor.index, columns=factor.columns)
    sized = sized_dates(factor, n_buckets, min_cross_section)
    buckets = assign_buckets(factor, n_buckets, min_cross_section).loc[sized]
    f, y = factor.loc[sized], y.loc[sized]
    observable = y.where(f.notna()).notna().any(axis=1)
    rows = {
        f"q{k}": {"bucket": k, **_slice_summary(buckets == k, y, observable, min_names)}
        for k in range(1, n_buckets + 1)
    }
    return pd.DataFrame.from_dict(rows, orient="index")


def _slice_summary(
    mask: pd.DataFrame, y: pd.DataFrame, observable: pd.Series, min_names: int
) -> dict[str, Any]:
    """Counts, coverage, mean forward return and status of one slice on sized dates."""
    names = mask.sum(axis=1)
    outcomes = y.where(mask)
    observed_names = outcomes.notna().sum(axis=1)
    usable = observed_names >= min_names
    daily = outcomes.mean(axis=1).where(usable)
    short = int((names < min_names).sum())
    short_labels = int((observable & ~usable).sum())
    ok = bool(usable.any()) and short == 0 and short_labels == 0
    reason = None
    if not len(names):
        reason = "no_date_with_enough_scored_names"
    elif short:
        reason = "too_few_assigned_names"
    elif short_labels:
        reason = "too_few_observed_outcomes"
    elif not usable.any():
        reason = "no_observed_outcomes"
    observed = observed_names.loc[observable]
    return {
        "mean_forward_return": float(daily.mean()) if ok else np.nan,
        "n_dates": int(daily.notna().sum()),
        "mean_names": float(names.mean()) if len(names) else np.nan,
        "min_names": int(names.min()) if len(names) else 0,
        "insufficient_dates": short,
        "mean_observed_names": float(observed.mean()) if len(observed) else np.nan,
        "min_observed_names": int(observed.min()) if len(observed) else 0,
        "insufficient_label_dates": short_labels,
        # Dates with no observable label anywhere among scored names (QUANTILE_ANALYSIS).
        "missing_label_dates": int((~observable).sum()),
        "status": "ok" if ok else "insufficient_data",
        "reason": reason,
    }


def tail_percentiles(factor: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Average-rank percentiles counted from the top and from the bottom of each date."""
    return {
        "top": factor.rank(axis=1, method="average", pct=True, ascending=False),
        "bottom": factor.rank(axis=1, method="average", pct=True),
    }


def bucket_numbers(pct: pd.DataFrame, pct_from_top: pd.DataFrame, n_buckets: int) -> pd.DataFrame:
    """``BUCKET_RULE`` from ascending and descending percentiles (evaluation keeps a copy
    with the same signature, because the components never import each other)."""
    # Compare with cutpoints directly, avoiding multiplication that rounds exact
    # boundaries upward (for example 0.28 * 25 > 7). Evaluation keeps the same rule.
    cutpoints = np.arange(1, n_buckets + 1) / n_buckets

    def from_percentiles(values: pd.DataFrame) -> pd.DataFrame:
        numbers = np.searchsorted(cutpoints, values.to_numpy(), side="left") + 1
        return pd.DataFrame(numbers, index=values.index, columns=values.columns, dtype=float).where(
            values.notna()
        )

    lower = from_percentiles(pct)
    upper = n_buckets + 1 - from_percentiles(pct_from_top)
    return lower.where(pct <= pct_from_top, upper).clip(lower=1, upper=n_buckets)


def tail_masks(factor: pd.DataFrame, fraction: float) -> dict[str, pd.DataFrame]:
    """Top and bottom ``fraction`` members on every date given (``tail_returns``' rule;
    it also drops dates outside ``sized_dates``)."""
    return {side: pct <= fraction for side, pct in tail_percentiles(factor).items()}


def tail_returns(
    factor: pd.DataFrame,
    label: pd.DataFrame,
    fractions: tuple[float, ...] = (0.01, 0.05, 0.1),
    *,
    min_names: int = 5,
    n_buckets: int = 10,
    min_cross_section: int = 1,
) -> pd.DataFrame:
    """Mean forward return of top/bottom tail slices (these overlap deciles).

    Bottom ``f`` holds average-rank percentiles ``p <= f``; top ``f`` holds ``q <= f``,
    where ``q`` is the same percentile counted from the highest score, so the two tails
    are mirror images and ties share a slice. Only ``sized_dates`` count, as with deciles.
    A slice with fewer than ``min_names`` names on any such date is ``insufficient_data``
    and gets no mean return; its name counts are still reported. Outcomes never affect
    membership. On dates with any observed label among scored names, a slice also needs
    at least ``min_names`` observed outcomes. Dates without any observable labels (such
    as the unfinished horizon at the end) are counted separately and excluded from that
    coverage check. No usable dates means ``insufficient_data``.
    """
    _positive_int("min_names", min_names)
    f = factor
    y = label.reindex(index=f.index, columns=f.columns)
    sized = sized_dates(f, n_buckets, min_cross_section)
    f = f.loc[sized]
    y = y.loc[sized]
    observable = y.where(f.notna()).notna().any(axis=1)
    percentiles = tail_percentiles(f)
    rows = {}
    for frac in fractions:
        for side, pct in percentiles.items():
            rows[f"{side}_{float(frac)}"] = {
                "side": side,
                "fraction": frac,
                **_slice_summary(pct <= frac, y, observable, min_names),
            }
    return pd.DataFrame.from_dict(rows, orient="index")


def rank_autocorrelation(factor: pd.DataFrame, lag: int = 1) -> float:
    """Mean per-date Spearman correlation of factor ranks with their ``lag``-day-old ranks."""
    ic = daily_ic(factor, factor.shift(lag), method="spearman")["ic"]
    return float(ic.mean()) if ic.notna().any() else float("nan")


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm step-down adjusted p-values (valid under arbitrary dependence)."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * p_values[i]))
        adjusted[i] = running
    return adjusted


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """BH FDR adjusted p-values (assumes independence or PRDS)."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i], reverse=True)
    adjusted = [0.0] * m
    running = 1.0
    for k, i in enumerate(order):
        rank = m - k
        running = min(running, p_values[i] * m / rank)
        adjusted[i] = running
    return adjusted
