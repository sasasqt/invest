# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Daily event-driven backtest engine with explicit timing and cost accounting.

Event order within each session ``t``:

1. **Open.** Positions are marked from the previous mark to the open. If equity is then
   not positive, the run stops before any order is sized on it. Otherwise orders whose
   fill date is ``t`` are sized on that equity and execute at the open price. When a sale
   cannot complete (rejected, or cut by the participation cap), every target is sized on
   that equity minus ``X / gross_leverage`` (never below zero), where ``X`` is the value
   the name keeps beyond its target on that reduced equity, so gross exposure at the open
   stays within ``gross_leverage`` unless that value alone exceeds it (REVIEW-27).
   Transaction costs are paid in cash, and the run stops if they leave equity not positive.
2. **Close.** Positions are marked to the close. Explicit delisting settlements known at
   this close convert holdings to cash at the supplied settlement price. Missing bars
   alone never imply a delisting; holdings retain their last known mark. Borrow fees on
   shorts and interest on cash accrue. If equity is then not positive, the run stops.
3. **Decision.** A decision is due every ``rebalance_every`` sessions. On a due session
   with scores, the scores dated ``t`` (available after the close of ``t``) are turned
   into target weights, which fill at the open of ``t + 1 + delay``. A due session
   without any score makes no decision and keeps the holdings; the decision is made on
   the next session with a score, and the schedule counts from there.

So a decision can never use a price it trades at, and no signal is acted on before the
session after its decision date. Per-instrument P&L attribution (including costs) is kept
so equity, trade P&L and costs reconcile exactly; :class:`AccountingError` is raised if
they don't.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from numbers import Real
from typing import Any, Literal, NoReturn

import numpy as np
import numpy.typing as npt
import pandas as pd

from invest_data.bundle import BundleError
from invest_data.pit import membership_panel
from invest_data.schemas import AS_TRADED_CLOSE, real_numbers
from invest_evaluation.config import BacktestConfig
from invest_evaluation.strategies import QuantileStrategy, Strategy

COST_KINDS = ("commission", "spread", "impact")
DECISION_COLS = ["decision_date", "instrument", "score", "weight"]


class AccountingError(RuntimeError):
    """Equity does not reconcile with attributed P&L and costs."""


class InputError(ValueError):
    """Market data or signals are inconsistent with the backtest contract."""


@dataclass
class BacktestResult:
    daily: pd.DataFrame  # one row per session
    trades: pd.DataFrame  # one row per fill (or rejected order)
    episodes: pd.DataFrame  # closed and open position episodes
    benchmark: pd.Series  # equal-weight universe daily return (gross, no costs, delistings settled)
    config: BacktestConfig
    warnings: list[str]
    # With ``record_decisions``: one row per eligible instrument per decision:
    # decision_date, instrument, score, weight (the target, 0 if not held). Records
    # decision-time eligibility and holdings; empty otherwise.
    decisions: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=DECISION_COLS))

    @property
    def returns(self) -> pd.Series:
        eq = self.daily["equity"]
        prev = eq.shift(1)
        prev.iloc[0] = self.config.initial_capital
        return (eq / prev - 1.0).rename("return")

    @property
    def gross_returns(self) -> pd.Series:
        eq = self.daily["equity_before_costs"]
        prev = eq.shift(1)
        prev.iloc[0] = self.config.initial_capital
        return (eq / prev - 1.0).rename("gross_return")


def check_price_rules(bars: pd.DataFrame, config: BacktestConfig) -> pd.Series | None:
    """``min_price`` compares the close as traded on the decision date.

    An adjusted close is rescaled by every later split and dividend, so comparing it with
    a price level would let later corporate actions decide earlier eligibility. A name
    whose as-traded close is unknown (null) on a decision date is not eligible then;
    :func:`run_backtest` also refuses a window with no known as-traded close. Returns the
    as-traded closes with unknown or invalid values as NaN, or None without a price floor.
    """
    if config.execution.min_price <= 0:
        return None
    if AS_TRADED_CLOSE.name not in bars:
        _no_traded_close(config, "these bars lack it")
    return _traded_closes(bars)


def _traded_closes(bars: pd.DataFrame) -> pd.Series:
    """The as-traded closes; only finite positive values count as known (others are NaN)."""
    try:
        values = real_numbers(bars[AS_TRADED_CLOSE.name], AS_TRADED_CLOSE.name)
    except BundleError as exc:
        raise InputError(str(exc)) from exc
    known = np.isfinite(values) & (values > 0)
    return pd.Series(np.where(known, values, np.nan), index=bars.index)


def _no_traded_close(config: BacktestConfig, why: str) -> NoReturn:
    raise InputError(
        f"execution.min_price {config.execution.min_price} needs the as-traded close "
        f"({AS_TRADED_CLOSE.name}), but {why}; adjusted closes depend on later splits and "
        "dividends. Publish bars with it, or set execution.min_price to 0"
    )


def _wide(bars: pd.DataFrame, field: str) -> pd.DataFrame:
    return bars.pivot(index="date", columns="instrument", values=field).sort_index()


def _delisting_events(
    events: pd.DataFrame | None, calendar: pd.Index, instruments: pd.Index
) -> dict[int, list[tuple[int, float]]]:
    """Validate cash settlements available at each event date's close."""
    if events is None or events.empty:
        return {}
    required = {"date", "instrument", "settlement_price"}
    if set(events.columns) != required or events.columns.has_duplicates:
        raise InputError("delistings require date, instrument, settlement_price columns")
    names = events["instrument"].astype(object)  # categorical inputs need a plain boolean mask
    if not names.map(lambda v: isinstance(v, str) and bool(v.strip())).all():
        raise InputError("delisting instrument must be a nonempty string")
    if events["instrument"].duplicated().any():
        raise InputError("only one delisting settlement per instrument is supported")
    out: dict[int, list[tuple[int, float]]] = {}
    for row in events.itertuples(index=False):
        try:
            date = pd.Timestamp(row.date)
        except (TypeError, ValueError) as exc:
            raise InputError("invalid delisting date") from exc
        if date not in calendar or row.instrument not in instruments:
            raise InputError("delisting date/instrument is not in the market calendar/universe")
        price = row.settlement_price
        if (
            isinstance(price, bool)
            or not isinstance(price, Real)
            or not math.isfinite(price)
            or price < 0
        ):
            raise InputError("delisting settlement_price must be finite and nonnegative")
        out.setdefault(int(calendar.get_loc(date)), []).append(
            (int(instruments.get_loc(row.instrument)), float(price))
        )
    return out


def _settled_benchmark_returns(
    rets: pd.DataFrame,
    held_from: npt.NDArray[np.bool_],
    member: npt.NDArray[np.bool_],
    close: pd.DataFrame,
    events: dict[int, list[tuple[int, float]]],
) -> tuple[pd.DataFrame, npt.NDArray[np.bool_]]:
    """Apply delisting settlements to the universe benchmark (BH-2026-10-21-2).

    A settled member returns its settlement price over its last close before the event's
    session, minus 1: the move the holdings book from their last known mark (a close on the
    event session itself is passed through on the way). The return can span sessions
    without a bar, which the benchmark otherwise never counts. On the event session the
    member counts when it was a member at that last close, since the benchmark could not
    have sold it at a price in between; it has no return after the event. Without an
    earlier close its return stays missing. Returns new arrays; the inputs can be
    read-only."""
    r = rets.to_numpy(dtype=float, copy=True)
    held = held_from.copy()
    px = close.to_numpy(dtype=float)
    for i, entries in events.items():
        for j, price in entries:
            r[i + 1 :, j] = np.nan
            earlier = np.flatnonzero(np.isfinite(px[:i, j]))
            if not len(earlier):
                r[i, j] = np.nan
                continue
            k = int(earlier[-1])
            r[i, j] = price / px[k, j] - 1
            held[i, j] = member[k, j]
    return pd.DataFrame(r, index=rets.index, columns=rets.columns), held


def _validated_weights(weights: pd.Series, eligible: pd.Index, gross_limit: float) -> pd.Series:
    if not isinstance(weights, pd.Series) or not weights.index.is_unique:
        raise InputError("strategy targets must be a Series with unique instrument identifiers")
    if not weights.index.isin(eligible).all():
        raise InputError("strategy targets include unknown or ineligible instruments")
    if (
        not pd.api.types.is_numeric_dtype(weights.dtype)
        or pd.api.types.is_bool_dtype(weights.dtype)
        or pd.api.types.is_complex_dtype(weights.dtype)
    ):
        raise InputError("strategy target weights must be finite numbers")
    values = weights.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise InputError("strategy target weights must be finite numbers")
    if np.abs(values).sum() > gross_limit + 1e-12:
        raise InputError("strategy targets exceed configured gross_leverage")
    return pd.Series(values, index=weights.index.copy())


OrderPlan = Literal["fill", "skip", "no_bar_on_fill_date", "no_liquidity_estimate"]
"""What `_plan_order` decides for one order: fill it, skip it as too small, or reject it
for the named reason (the reason is written to the trade log as it is)."""


def _plan_order(
    target: float,
    held: float,
    price: float,
    sizing: float,
    equity: float,
    adv: float,
    vol: float,
    max_participation: float,
) -> tuple[OrderPlan, float, bool]:
    """One order at the open, its target weight sized on ``sizing``: ``("fill", shares,
    clipped)``; ``("skip", 0.0, False)`` for a trade below 1e-9 of ``equity``; or a
    rejection reason with no shares. ``price`` is the fill date's open (NaN without a bar);
    ``adv`` and ``vol`` are the decision date's exit estimates."""
    if np.isnan(price):
        return ("no_bar_on_fill_date", 0.0, False)
    want = target * sizing / price
    delta = want - held
    if abs(delta) * price < 1e-9 * equity:
        return ("skip", 0.0, False)
    if not (np.isfinite(adv) and adv > 0 and np.isfinite(vol)):
        return ("no_liquidity_estimate", 0.0, False)
    cap = max_participation * adv / price
    clipped = bool(abs(delta) > cap)
    if clipped:
        delta = np.sign(delta) * cap
    return ("fill", float(delta), clipped)


def run_backtest(
    bars: pd.DataFrame,
    signals: pd.DataFrame,
    config: BacktestConfig | None = None,
    strategy: Strategy | None = None,
    universe: pd.DataFrame | None = None,
    delistings: pd.DataFrame | None = None,
    *,
    record_decisions: bool = False,
) -> BacktestResult:
    """Simulate ``signals`` on ``bars``. A decision is due every ``rebalance_every``
    sessions, counted from the first session with a score and then from the last decision
    made; a due session without any score makes no decision, so the holdings are kept, and
    the decision is made on the next session with a score. ``universe`` (a membership
    table) limits new positions to instruments that are members on the decision date;
    holdings that leave the universe are sold at the next decision. Optional
    ``delistings`` contains ``date, instrument, settlement_price`` cash events known at
    the event date's close.
    Missing bars retain the last mark; they never imply a liquidation.
    ``record_decisions`` fills ``BacktestResult.decisions`` (one row per eligible name
    per decision); it is off by default because only bucket reports need it."""
    cfg = config or BacktestConfig()
    known_traded = check_price_rules(bars, cfg)
    strat = strategy or QuantileStrategy(cfg.strategy)
    ex, cm = cfg.execution, cfg.costs
    warnings: list[str] = []

    open_w, close_w, vol_w = (_wide(bars, f) for f in ("open", "close", "volume"))
    calendar = close_w.index
    instruments = close_w.columns
    settlement_events = _delisting_events(delistings, calendar, instruments)
    if signals.duplicated(["decision_date", "instrument"]).any():
        raise InputError("duplicate (decision_date, instrument) signals")
    unknown_dates = set(signals["decision_date"]) - set(calendar)
    if unknown_dates:
        raise InputError(f"{len(unknown_dates)} signal dates are not market sessions")
    unknown_ids = set(signals["instrument"]) - set(instruments)
    if unknown_ids:
        raise InputError(f"signals for unknown instruments: {sorted(unknown_ids)[:5]}")
    scores = signals.pivot(index="decision_date", columns="instrument", values="score").reindex(
        index=calendar, columns=instruments
    )

    # Trailing liquidity/volatility estimates, known at each session's close. They are
    # undefined until a name has `adv_window` bars and `vol_window` daily returns, and after
    # a missing bar until both windows are complete again (`adv_window` sessions for the
    # ADV, `vol_window` + 1 for the volatility, since the gap removes two returns).
    dollar_vol = close_w * vol_w
    daily_returns = close_w / close_w.shift(1) - 1
    adv = dollar_vol.rolling(cm.adv_window, min_periods=cm.adv_window).mean()
    daily_vol = daily_returns.rolling(cm.vol_window, min_periods=cm.vol_window).std()

    # Evaluation window: from `start` (default: the first session with any signal, so
    # periods before the strategy could act don't dilute its statistics) until `end`.
    mask = np.ones(len(calendar), dtype=bool)
    if cfg.start:
        mask &= calendar >= pd.Timestamp(cfg.start)
    else:
        has_signal = scores.notna().any(axis=1).to_numpy()
        if not has_signal.any():
            raise InputError("no signals fall on market sessions")
        mask[: int(np.argmax(has_signal))] = False
    if cfg.end:
        mask &= calendar <= pd.Timestamp(cfg.end)
    sessions = np.flatnonzero(mask)
    if len(sessions) < 2:
        raise InputError("evaluation window has fewer than two sessions")
    # A configured window can hold no score at all (a `start` after the last signal): the
    # run would be flat and cost-free, so it is refused like the default window above
    # (BH-2026-10-15-4).
    if not np.isfinite(scores.to_numpy(dtype=float)[sessions]).any():
        raise InputError(
            f"no signal falls in the evaluation window "
            f"({calendar[sessions[0]].date()} to {calendar[sessions[-1]].date()})"
        )

    px_open, px_close = open_w.to_numpy(), close_w.to_numpy()
    # Price-level eligibility (zero min_price passes every name with a close).
    traded_close = None
    if known_traded is not None:
        as_traded = bars[["date", "instrument"]].assign(traded=known_traded)
        traded_close = (
            _wide(as_traded, "traded").reindex(index=calendar, columns=instruments).to_numpy()
        )
        if not np.isfinite(traded_close[sessions]).any():
            _no_traded_close(cfg, "no session in the evaluation window has a positive finite one")
    ADV, VOL, S = adv.to_numpy(), daily_vol.to_numpy(), scores.to_numpy()
    # Eligibility needs both complete windows, so every order but the exit of a name whose
    # windows a missing bar interrupted uses them. That exit uses the bars and daily returns
    # its windows still hold (at least one bar and two returns); without them it could not
    # be sold for `adv_window` sessions while the other targets were sized on equity that
    # still held it, and an older estimate would misstate the liquidity after a halt. A
    # window left without a bar or with fewer than two returns falls back on the complete
    # estimate from just before it. For the ADV, which caps the sale, that is at most one
    # session old, the most a single missing bar needs (with `adv_window` 1); for the
    # volatility, which only prices its impact, up to `vol_window` + 1 sessions, so a single
    # missing bar never blocks the sale, two close together block it only with a
    # `vol_window` up to 3, and three only up to 5 (REVIEW-27). After a halt of any length
    # the volatility can therefore come from before it for up to `vol_window` + 1 sessions,
    # and with `adv_window` 1 and a `delay` a sale decided on a halt's first session can
    # fill after the halt at the volume of the session before it.
    exit_adv = adv.fillna(dollar_vol.rolling(cm.adv_window, min_periods=1).mean())
    exit_adv = exit_adv.fillna(adv.ffill(limit=1))
    exit_vol = daily_vol.fillna(daily_returns.rolling(cm.vol_window, min_periods=2).std())
    exit_vol = exit_vol.fillna(daily_vol.ffill(limit=cm.vol_window + 1))
    ADV_EXIT, VOL_EXIT = exit_adv.to_numpy(), exit_vol.to_numpy()
    member = (
        membership_panel(universe, pd.DatetimeIndex(calendar), instruments).to_numpy()
        if universe is not None
        else np.ones((len(calendar), len(instruments)), dtype=bool)
    )
    n = len(instruments)
    unknown_traded_close = 0  # otherwise eligible names a price floor excluded for lack of a price
    missing_mark_warned = np.zeros(n, dtype=bool)
    retired = np.zeros(n, dtype=bool)
    for event_i, entries in settlement_events.items():
        if event_i < sessions[0]:
            for j, _ in entries:
                retired[j] = True

    shares = np.zeros(n)
    mark = np.full(n, np.nan)
    pnl = np.zeros(n)  # cumulative attributed P&L incl. costs, per instrument
    cash = cfg.initial_capital
    cum_costs = {k: 0.0 for k in (*COST_KINDS, "borrow")}
    cum_financing = 0.0
    pending: dict[int, tuple[int, pd.Series]] = {}
    ep_start = np.full(n, -1)
    ep_side = np.zeros(n)
    ep_pnl0 = np.zeros(n)
    episodes: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    decisions: list[pd.DataFrame] = []
    next_decision: int | None = None  # session from which the next decision is due
    waiting = False  # a due decision is waiting for a session with a score
    n_waited = n_decided = n_zero_target = 0
    n_net_sized = 0  # order sessions sized on equity net of unsold value (REVIEW-27)
    first_waited: pd.Timestamp | None = None
    borrow_daily = cm.borrow_bps_annual / 1e4 / cfg.annualization
    cash_daily = cm.cash_rate_annual / cfg.annualization

    def close_episode(j: int, i: int, exit_pnl: float, reason: str) -> None:
        episodes.append(
            {
                "instrument": instruments[j],
                "side": "long" if ep_side[j] > 0 else "short",
                "entry_date": calendar[ep_start[j]],
                "exit_date": calendar[i],
                "holding_sessions": i - ep_start[j],
                "pnl": exit_pnl - ep_pnl0[j],
                "status": "closed",
                "exit_reason": reason,
            }
        )
        ep_start[j], ep_side[j] = -1, 0.0

    def open_episode(j: int, i: int, side: float, pnl_at_start: float) -> None:
        ep_start[j], ep_side[j], ep_pnl0[j] = i, side, pnl_at_start

    def session_row(
        date: pd.Timestamp,
        mv: np.ndarray,
        traded: float,
        day_costs: dict[str, float],
        financing: float,
        n_rejected: int,
        n_clipped: int,
    ) -> dict[str, Any]:
        return {
            "date": date,
            "equity": cash + float(mv.sum()),
            "cash": cash,
            "long_value": float(mv[mv > 0].sum()),
            "short_value": float(-mv[mv < 0].sum()),
            "n_long": int((shares > 0).sum()),
            "n_short": int((shares < 0).sum()),
            "traded_notional": traded,
            **{f"{k}_cost": v for k, v in day_costs.items()},
            "financing": financing,
            "n_rejected": n_rejected,
            "n_clipped": n_clipped,
            "cum_costs": sum(cum_costs.values()),
        }

    for i in sessions.tolist():
        date = calendar[i]
        day_costs = {k: 0.0 for k in (*COST_KINDS, "borrow")}
        traded = 0.0
        n_rejected = n_clipped = 0

        # 1. Open: mark to open, then execute orders scheduled for this session.
        has_open = ~np.isnan(px_open[i])
        held_open = has_open & (shares != 0)
        pnl[held_open] += shares[held_open] * (px_open[i][held_open] - mark[held_open])
        mark[has_open] = px_open[i][has_open]
        # Equity at the open, on the open marks (the last known mark for a name without a
        # bar). A non-positive one is insolvency, as at the close, and the run stops before
        # any order is sized on it: every target times a negative equity has the wrong side
        # (BH-2026-11-02-2). The session's row is valued at the open; it never reaches the
        # close, so it has no trades, costs, borrow or cash interest.
        mv_open = shares * np.where(np.isnan(mark), 0.0, mark)
        equity_open = cash + float(mv_open.sum())
        if equity_open <= 0:
            warnings.append(f"insolvent at the open on {date.date()}: equity {equity_open:.2f}")
            rows.append(session_row(date, mv_open, 0.0, day_costs, 0.0, 0, 0))
            break
        if i in pending:
            dec_i, weights = pending.pop(i)
            target = np.zeros(n)
            if len(weights):
                idx = instruments.get_indexer(weights.index)
                target[idx] = weights.to_numpy()
            orders = np.flatnonzero((target != 0) | (shares != 0)).tolist()

            # REVIEW-27 (decided 2026-10-26): a sale that cannot complete this session
            # (rejected, or cut by the participation cap) leaves its name holding more than
            # its target. Sizing the other targets on the whole open equity would then push
            # gross exposure above `gross_leverage` and cash below zero, so every target is
            # sized on equity net of the value that cannot be sold: E' = E - X / L, where X
            # sums, over the names short of their sale, what each holds after its fill
            # beyond its own target on E' (the whole holding when the target is zero or on
            # the other side), and L is `gross_leverage`. With the default L of 1 this is
            # the decision's E - X; for another L, X / L is the equity X takes up at that
            # leverage (E - X breaks the limit for L below 1, and for L above 1 has no
            # solution once the stuck names' targets reach a weight of 1). Solved for E':
            # (E - P / L) / (1 - W / L), with P what those names hold and W the weights of
            # their targets on their own side (W < L unless every target is stuck). A
            # smaller E' only makes their sales bigger (still rejected or capped) and can add
            # names, so the set only grows. Every other name ends at or below its target on
            # E', so gross at the open's marks is at most P + E' * (L - W) = L * E, unless P
            # alone exceeds L * E: then E' is clamped to 0 and gross is P. Nothing short of
            # its sale: E' is E exactly.
            divisor = cfg.strategy.gross_leverage
            sizing = equity_open
            tol = 1e-9 * equity_open
            short_of_sale: set[int] = set()
            while True:
                planned = {
                    j: _plan_order(
                        target[j],
                        shares[j],
                        px_open[i][j],
                        sizing,
                        equity_open,
                        ADV_EXIT[dec_i][j],
                        VOL_EXIT[dec_i][j],
                        ex.max_participation,
                    )
                    for j in orders
                    if not retired[j]
                }
                # Value each name holds after its planned fill, at the open marks (the last
                # known mark without a bar); a rejection or a skip leaves the holding.
                kept_after = {
                    j: abs((shares[j] + delta) * mark[j]) if shares[j] + delta else 0.0
                    for j, (_, delta, _) in planned.items()
                }
                # The part of each target that its holding still serves: none when the
                # target is zero or the holding is left on the other side.
                own_side = {
                    j: abs(target[j]) if (shares[j] + delta) * target[j] > 0 else 0.0
                    for j, (_, delta, _) in planned.items()
                }
                # Only a rejected or capped order can leave its name beyond its target: a
                # full fill reaches it and a skip is within 1e-9 of the equity. Testing the
                # value alone lets the rounding of `held + delta` (about 1e-16 of the
                # holding) pass the tolerance when a holding is millions of times equity.
                found = {
                    j
                    for j, v in kept_after.items()
                    if (planned[j][0] not in ("fill", "skip") or planned[j][2])
                    and v > own_side[j] * sizing + tol
                }
                if found <= short_of_sale:
                    break
                short_of_sale |= found
                kept = float(sum(kept_after[j] for j in short_of_sale))
                weight = float(sum(own_side[j] for j in short_of_sale))
                if divisor - weight <= 1e-12 * divisor:
                    sizing = 0.0
                else:
                    sizing = (equity_open - kept / divisor) / (1 - weight / divisor)
                    sizing = min(max(sizing, 0.0), equity_open)
            if short_of_sale:
                n_net_sized += 1

            for j in orders:
                if retired[j]:
                    trades.append(
                        {
                            "date": date,
                            "instrument": instruments[j],
                            "status": "rejected",
                            "reason": "delisted",
                            "decision_date": calendar[dec_i],
                        }
                    )
                    n_rejected += 1
                    continue
                kind, delta, clipped = planned[j]
                if kind == "skip":
                    continue
                if kind != "fill":
                    trades.append(
                        {
                            "date": date,
                            "instrument": instruments[j],
                            "status": "rejected",
                            "reason": kind,
                            "decision_date": calendar[dec_i],
                        }
                    )
                    n_rejected += 1
                    continue
                if clipped:
                    n_clipped += 1
                adv_j, vol_j = ADV_EXIT[dec_i][j], VOL_EXIT[dec_i][j]
                notional = abs(delta) * px_open[i][j]
                c = {
                    "commission": notional * cm.commission_bps / 1e4,
                    "spread": notional * cm.half_spread_bps / 1e4,
                    "impact": notional * cm.impact_coef * vol_j * np.sqrt(notional / adv_j),
                }
                cost = sum(c.values())
                old, new = shares[j], shares[j] + delta
                # Allocate the trade's cost between closing and opening legs by quantity.
                closing_qty = abs(old) if (old != 0 and np.sign(new) != np.sign(old)) else 0.0
                close_share = closing_qty / abs(delta) if closing_qty else 0.0
                pnl[j] -= cost * close_share
                if closing_qty:
                    close_episode(j, i, pnl[j], "rebalance")
                pnl[j] -= cost * (1 - close_share)
                if new != 0 and np.sign(new) != np.sign(old):
                    open_episode(j, i, np.sign(new), pnl[j] + cost * (1 - close_share))
                cash -= delta * px_open[i][j] + cost
                shares[j] = new
                traded += notional
                for k in COST_KINDS:
                    day_costs[k] += c[k]
                trades.append(
                    {
                        "date": date,
                        "instrument": instruments[j],
                        "status": "filled",
                        "reason": "participation_cap" if clipped else None,
                        "decision_date": calendar[dec_i],
                        "shares": delta,
                        "price": px_open[i][j],
                        "notional": delta * px_open[i][j],
                        **c,
                        "participation": notional / adv_j,
                    }
                )

        if traded:
            # Fills trade at the open marks, so they move equity only by their costs, which
            # can still take a small positive equity below zero; a recovery by the close
            # would hide it.
            mv_filled = shares * np.where(np.isnan(mark), 0.0, mark)
            equity_filled = cash + float(mv_filled.sum())
            if equity_filled <= 0:
                for k, v in day_costs.items():
                    cum_costs[k] += v
                warnings.append(
                    f"insolvent after the open's fills on {date.date()}: equity {equity_filled:.2f}"
                )
                rows.append(
                    session_row(date, mv_filled, traded, day_costs, 0.0, n_rejected, n_clipped)
                )
                break

        # 2. Close: mark, delistings, borrow and cash interest.
        has_close = ~np.isnan(px_close[i])
        stale = ~has_close & (shares != 0) & ~missing_mark_warned
        for j in np.flatnonzero(stale).tolist():
            warnings.append(
                f"{instruments[j]} has no close on {date.date()}; retaining last known mark "
                "until a new price or explicit settlement is available"
            )
        missing_mark_warned[stale] = True
        held_close = has_close & (shares != 0)
        pnl[held_close] += shares[held_close] * (px_close[i][held_close] - mark[held_close])
        mark[has_close] = px_close[i][has_close]
        for j, settlement_price in settlement_events.get(i, []):
            retired[j] = True
            if shares[j] == 0:
                continue
            pnl[j] += shares[j] * (settlement_price - mark[j])
            mark[j] = settlement_price
            cash += shares[j] * settlement_price
            trades.append(
                {
                    "date": date,
                    "instrument": instruments[j],
                    "status": "filled",
                    "reason": "delisted_liquidation",
                    "decision_date": None,
                    "shares": -shares[j],
                    "price": settlement_price,
                    "notional": -shares[j] * settlement_price,
                    "commission": 0.0,
                    "spread": 0.0,
                    "impact": 0.0,
                    "participation": None,
                }
            )
            shares[j] = 0.0
            close_episode(j, i, pnl[j], "delisted")
            warnings.append(f"{instruments[j]} settled on {date.date()} at {settlement_price}")
        short = shares < 0
        borrow = float(-np.sum(shares[short] * mark[short])) * borrow_daily
        if borrow:
            pnl[short] -= -shares[short] * mark[short] * borrow_daily
            day_costs["borrow"] = borrow
        financing = cash * cash_daily
        cash += financing - borrow
        cum_financing += financing
        for k, v in day_costs.items():
            cum_costs[k] += v

        mv = shares * np.where(np.isnan(mark), 0.0, mark)
        equity = cash + float(mv.sum())
        if equity <= 0:
            warnings.append(f"insolvent on {date.date()}: equity {equity:.2f}")
        rows.append(session_row(date, mv, traded, day_costs, financing, n_rejected, n_clipped))
        if equity <= 0:
            break

        # 3. Decision after the close. A decision is due `rebalance_every` sessions after
        # the last one (the first on the first session with a score). A due session without
        # any score decides nothing, so no order is scheduled and the holdings are kept; the
        # decision waits for the next session with a score, and the schedule counts from
        # there (BH-2026-10-09-2: sparse signals used to sell every holding there). With a
        # score on every session the decisions fall on the same sessions as a fixed schedule.
        # A decision whose fill would fall after the window is neither made nor waited for.
        has_score = bool(np.isfinite(S[i]).any())
        if next_decision is None and has_score:
            next_decision = i
        fill_i = i + 1 + ex.delay
        if next_decision is not None and i >= next_decision and fill_i <= sessions[-1]:
            if not has_score:
                if not waiting:
                    waiting = True
                    n_waited += 1
                    if first_waited is None:
                        first_waited = date
            else:
                waiting = False
                next_decision = i + cfg.strategy.rebalance_every
                tradable = (
                    np.isfinite(S[i])
                    & member[i]
                    & ~retired
                    & has_close
                    & np.isfinite(ADV[i])
                    & (np.nan_to_num(ADV[i]) > ex.min_adv_dollar)
                    & np.isfinite(VOL[i])  # a fill's impact cost needs it too
                )
                eligible = tradable
                if traded_close is not None:
                    unknown_traded_close += int((tradable & np.isnan(traded_close[i])).sum())
                    eligible = tradable & (traded_close[i] >= ex.min_price)
                sc = pd.Series(S[i][eligible], index=instruments[eligible], name="score")
                targets = _validated_weights(
                    strat.target_weights(sc), sc.index, cfg.strategy.gross_leverage
                )
                pending[fill_i] = (i, targets)
                n_decided += 1
                if not (targets.to_numpy() != 0).any():
                    n_zero_target += 1
                if record_decisions:
                    decisions.append(
                        pd.DataFrame(
                            {
                                "decision_date": date,
                                "instrument": sc.index,
                                "score": sc.to_numpy(),
                                "weight": targets.reindex(sc.index, fill_value=0.0).to_numpy(),
                            },
                            columns=DECISION_COLS,
                        )
                    )

    if n_waited and first_waited is not None:
        warnings.append(
            f"{n_waited} scheduled decisions fell on sessions without any score; the holdings "
            "were kept and each decision was made on the next session with a score, if any "
            f"(first on {first_waited.date()})"
        )
    if n_zero_target:
        # Decisions that target zero exposure (too few eligible names, or an empty leg) order
        # the sale of every holding; a sale can still be rejected or partial at the fill
        # (REVIEW-27). Count them so a run's report shows how often (REVIEW-20).
        warnings.append(
            f"{n_zero_target} of {n_decided} decisions targeted zero exposure: no eligible name "
            "had a score, or the strategy selected no name (fewer eligible names than it needs, "
            "an empty leg, or a leg below its minimum number of names)"
        )
    if not n_decided:
        # Every score in the window falls on its last `delay` + 1 sessions, where no order
        # can fill inside it: the run is flat and cost-free (a sibling of BH-2026-10-15-4).
        # A warning, not a refusal: stress scenarios that add a delay rerun a valid window.
        last = "its last session" if not ex.delay else f"one of its last {ex.delay + 1} sessions"
        warnings.append(
            "no decision was made: every session with a score in the evaluation window is "
            f"{last}, so no order could fill inside the window and the run held nothing"
        )
    if n_net_sized:
        warnings.append(
            f"{n_net_sized} order sessions had a sale that could not complete (rejected, or "
            "cut by the participation cap), so every target was sized on equity minus "
            "X / gross_leverage, X being the value that sale kept beyond its target (REVIEW-27)"
        )
    if unknown_traded_close:
        warnings.append(
            f"{unknown_traded_close} otherwise eligible name-decisions had no positive finite "
            f"{AS_TRADED_CLOSE.name} and failed execution.min_price"
        )

    # Open episodes at the end are reported with unrealised P&L.
    end_i = sessions[0] + len(rows) - 1
    for j in np.flatnonzero(shares != 0).tolist():
        episodes.append(
            {
                "instrument": instruments[j],
                "side": "long" if shares[j] > 0 else "short",
                "entry_date": calendar[ep_start[j]],
                "exit_date": None,
                "holding_sessions": end_i - ep_start[j],
                "pnl": pnl[j] - ep_pnl0[j],
                "status": "open",
                "exit_reason": None,
            }
        )

    daily = pd.DataFrame(rows).set_index("date")
    # Gross of costs: each session's net return plus that session's trading and borrow
    # costs over the previous close's equity, compounded. Adding cumulative costs back to
    # equity instead would divide every later session's gross return by a pile of past
    # costs that earns nothing, understating gross returns and the cost drag.
    prev_equity = daily["equity"].shift(1).fillna(cfg.initial_capital)
    day_costs_paid = daily[[f"{k}_cost" for k in (*COST_KINDS, "borrow")]].sum(axis=1)
    gross_return = (daily["equity"] + day_costs_paid) / prev_equity - 1.0
    daily["equity_before_costs"] = cfg.initial_capital * (1.0 + gross_return).cumprod()
    daily["gross_exposure"] = (daily["long_value"] + daily["short_value"]) / daily["equity"]
    daily["net_exposure"] = (daily["long_value"] - daily["short_value"]) / daily["equity"]
    daily["turnover"] = daily["traded_notional"] / daily["equity"].shift(1).fillna(
        cfg.initial_capital
    )

    total = cfg.initial_capital + float(pnl.sum()) + cum_financing
    if not np.isclose(total, daily["equity"].iloc[-1], rtol=1e-9, atol=1e-6):
        raise AccountingError(
            f"equity {daily['equity'].iloc[-1]:.6f} != capital + attributed P&L {total:.6f}"
        )

    rets = close_w / close_w.shift(1) - 1
    held_from = np.vstack([member[:1], member[:-1]])  # members at the previous close
    if settlement_events:  # the benchmark settles members as the holdings are settled
        rets, held_from = _settled_benchmark_returns(
            rets, held_from, member, close_w, settlement_events
        )
    # NaN on a session with no member return; benchmark metrics drop it rather than count 0%.
    bench = rets.where(held_from).mean(axis=1).reindex(daily.index).rename("benchmark")
    trade_cols = [
        "date",
        "instrument",
        "status",
        "reason",
        "decision_date",
        "shares",
        "price",
        "notional",
        *COST_KINDS,
        "participation",
    ]
    return BacktestResult(
        daily=daily,
        trades=pd.DataFrame(trades, columns=trade_cols),
        episodes=pd.DataFrame(
            episodes,
            columns=[
                "instrument",
                "side",
                "entry_date",
                "exit_date",
                "holding_sessions",
                "pnl",
                "status",
                "exit_reason",
            ],
        ),
        benchmark=bench,
        config=cfg,
        warnings=warnings,
        decisions=(
            pd.concat(decisions, ignore_index=True)
            if decisions
            else pd.DataFrame(columns=DECISION_COLS)
        ),
    )
