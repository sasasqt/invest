# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Deterministic cleaning of raw daily bars, with an explicit rejected-row report.

Cleaning never fills, interpolates or forward-fills prices: those are modelling choices
that belong to consumers. Each rejected row carries the first rule it violated. An invalid
value in an optional column is nulled and counted instead, so the bar itself is kept.
Conversion to total-return adjusted prices, when asked for, runs on the bars that pass, so
the rejected-row report shows the prices as given.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from invest_data.schemas import AS_TRADED_CLOSE, non_real, real_dtype

REQUIRED = ["date", "instrument", "open", "high", "low", "close", "volume"]
OPTIONAL = [AS_TRADED_CLOSE.name]  # positive prices, kept when the source has them
MIXED_TIME_ZONES = "dates mix time zones; give plain YYYY-MM-DD dates"
# Values that mean "unknown" in an optional column, compared case-insensitively
# (pandas' default CSV null markers).
NULL_TOKENS = frozenset(
    {"", "#n/a", "#n/a n/a", "#na", "-1.#ind", "-1.#qnan", "-nan", "1.#ind", "1.#qnan", "<na>",
     "n/a", "na", "nan", "none", "null"}
)  # fmt: skip


@dataclass(frozen=True)
class CleaningReport:
    input_rows: int
    output_rows: int
    rejected: pd.DataFrame  # original columns + "reason"
    # Optional columns present: output rows whose value was invalid and set to null.
    nulled: dict[str, int] = field(default_factory=dict)

    def summary(self) -> dict[str, object]:
        counts = self.rejected["reason"].value_counts().sort_index()
        out: dict[str, object] = {
            "input_rows": self.input_rows,
            "output_rows": self.output_rows,
            "rejected_rows": len(self.rejected),
            "rejected_by_reason": {str(k): int(v) for k, v in counts.items()},
        }
        if self.nulled:
            out["nulled_invalid_values"] = dict(self.nulled)
        return out


def total_return_adjust(raw: pd.DataFrame, adjusted_close: str = "adjclose") -> pd.DataFrame:
    """Scale OHLC by ``adjusted / close``; scale volume inversely to keep dollar volume.

    ``raw`` holds numbers. The result has the market-bars columns, total-return adjusted.
    Rows lacking a positive close or adjusted close get NaN prices; cleaning rejects those.
    """
    close = raw["close"].where(raw["close"] > 0)
    factor = raw[adjusted_close].where(raw[adjusted_close] > 0) / close
    out = raw[["date", "instrument"]].copy()
    for name in ("open", "high", "low", "close"):
        out[name] = raw[name] * factor
    out["volume"] = raw["volume"] / factor
    return out


def iso_dates(values: pd.Series) -> pd.Series:
    """Parse ISO 8601 dates, NaT where unreadable; refuse text that mixes time zones.

    pandas 3 raises on mixed offsets even when coercing. The result's dtype is checked as
    well, because pandas 2 (below this package's ``pandas>=3`` floor) returns an object
    column of datetimes instead.
    """
    try:
        dates = pd.to_datetime(values, format="ISO8601", errors="coerce")
    except ValueError as exc:
        raise ValueError(f"{MIXED_TIME_ZONES} ({exc})") from exc
    if not pd.api.types.is_datetime64_any_dtype(dates):
        raise ValueError(MIXED_TIME_ZONES)
    return dates


def clean_bars(
    raw: pd.DataFrame, *, adjusted_close: str | None = None, as_traded: bool = False
) -> tuple[pd.DataFrame, CleaningReport]:
    """Return (clean bars sorted by date/instrument, report). Input is not modified.

    ``adjusted_close`` names a column holding the total-return adjusted close of raw or
    split-adjusted bars: the bars are judged as given, rows whose adjusted close is not
    positive (or whose converted values would not be finite and positive) are rejected as
    ``invalid_adjusted_close``, and the rest are converted with :func:`total_return_adjust`.
    ``as_traded`` says the given closes are as traded (raw prices); they are then kept as
    ``close_as_traded``. Dates that share one time zone become the local calendar dates they
    name (``2024-01-05T23:00:00-05:00`` is 5 January), because a date column holds no zone.
    """
    raw = raw.reset_index(drop=True)  # rows are matched by position, whatever the labels
    missing_cols = [c for c in REQUIRED if c not in raw.columns]
    if missing_cols:
        raise ValueError(f"raw bars missing columns {missing_cols}")
    columns = REQUIRED + [c for c in OPTIONAL if c in raw.columns]
    if adjusted_close is not None:
        if adjusted_close in [*REQUIRED, *OPTIONAL, "reason"]:
            raise ValueError(f"the adjusted close cannot be the column {adjusted_close!r}")
        if adjusted_close not in raw.columns:
            raise ValueError(f"raw bars have no adjusted close column {adjusted_close!r}")
        columns = [*columns, adjusted_close]
    if as_traded:
        if adjusted_close is None:
            raise ValueError("as_traded needs adjusted_close: raw prices must be converted")
        if AS_TRADED_CLOSE.name in raw.columns:
            raise ValueError(
                f"raw bars already have a {AS_TRADED_CLOSE.name} column; with raw prices it "
                "is taken from close"
            )
    df = raw[columns].copy()
    if isinstance(df["date"].dtype, pd.ArrowDtype):
        import pyarrow as pa  # loaded already: the column is pyarrow-backed

        encoded = df["date"].dtype.pyarrow_dtype
        if pa.types.is_dictionary(encoded):  # pandas reads zoned values as UTC: decode first
            df["date"] = df["date"].astype(pd.ArrowDtype(encoded.value_type))
    if not pd.api.types.is_datetime64_any_dtype(df["date"]):
        df["date"] = iso_dates(df["date"])
    dtype = df["date"].dtype  # pyarrow-backed timestamps keep their zone on pyarrow_dtype
    if getattr(getattr(dtype, "pyarrow_dtype", dtype), "tz", None) is not None:
        df["date"] = df["date"].dt.tz_localize(None)  # one zone: keep the local dates
    df["date"] = df["date"].dt.normalize()
    df["instrument"] = df["instrument"].astype("string").str.strip()
    for col in columns[2:]:
        if real_dtype(df[col].dtype):
            values = df[col].to_numpy(dtype="float64", na_value=np.nan)
            df[col] = pd.Series(values, index=df.index)
            continue
        # Booleans and complex numbers would parse as numbers; they are not quantities.
        values = df[col].astype(object).mask(non_real(df[col]))
        df[col] = pd.to_numeric(values, errors="coerce").astype("float64")

    reason = pd.Series(pd.NA, index=df.index, dtype="object")

    def flag(mask: pd.Series, why: str) -> None:
        reason.loc[mask & reason.isna()] = why

    invalid = {}
    for col in [c for c in OPTIONAL if c in df]:
        # A null marker means unknown. Any other value that is not a positive number is
        # invalid; it is nulled and counted, because the optional column must not cost the
        # session its bar.
        suspect = ~(np.isfinite(df[col]) & (df[col] > 0))
        text = raw.loc[suspect, col]
        given = text.notna() & ~text.astype(str).str.strip().str.lower().isin(NULL_TOKENS)
        invalid[col] = given.reindex(df.index, fill_value=False)
        df.loc[invalid[col], col] = np.nan

    num = df[REQUIRED[2:]].to_numpy(dtype="float64")
    flag(df["date"].isna(), "invalid_date")
    flag(df["instrument"].isna() | (df["instrument"] == ""), "missing_instrument")
    flag(pd.Series(~np.isfinite(num).all(axis=1), index=df.index), "missing_or_nonfinite_value")
    flag((df[["open", "high", "low", "close"]] <= 0).any(axis=1), "non_positive_price")
    flag(df["volume"] < 0, "negative_volume")
    flag(df["high"] < df[["open", "close"]].max(axis=1), "high_below_open_close")
    flag(df["low"] > df[["open", "close"]].min(axis=1), "low_above_open_close")
    order = df.assign(_row=np.arange(len(df))).sort_values(["date", "instrument", "_row"])
    dup = order.duplicated(["date", "instrument"], keep=False)
    flag(dup.reindex(df.index).fillna(False).astype(bool), "duplicate_key")
    converted = None if adjusted_close is None else total_return_adjust(df, adjusted_close)
    if converted is not None:
        values = converted[REQUIRED[2:]].to_numpy(dtype="float64")
        # NaN unless the adjusted close is positive; underflow or overflow are refused too.
        fine = np.isfinite(values).all(axis=1) & (values[:, :4] > 0).all(axis=1)
        flag(pd.Series(~fine, index=df.index), "invalid_adjusted_close")

    bad = reason.notna()
    rejected = raw.loc[bad].copy()
    rejected["reason"] = reason[bad]
    if converted is not None:
        optional = df[[c for c in OPTIONAL if c in df]]
        kept = df["close"].rename(AS_TRADED_CLOSE.name) if as_traded else optional
        df = pd.concat([converted, kept], axis=1)
    clean = df.loc[~bad].sort_values(["date", "instrument"]).reset_index(drop=True)
    clean["instrument"] = clean["instrument"].astype(object)
    nulled = {col: int((mask & ~bad).sum()) for col, mask in invalid.items()}
    report = CleaningReport(len(raw), len(clean), rejected.reset_index(drop=True), nulled)
    return clean, report
