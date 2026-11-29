"""Open place (state.json, narrowed 2026-11-22 from reviewer 2's 2026-11-15 place):
"engine.py with execution.delay >= 1: impact understated after volume resumes, because
volatility collapses on the flat prices of a zero-volume stretch".

Independent route: README.md:164 documents the impact cost as
    impact = notional * impact_coef * daily_vol * sqrt(notional / ADV$),
so from a filled trade row the engine's liquidity coefficient
    L = impact / (impact_coef * notional**1.5) = daily_vol / sqrt(ADV$)
can be read back without touching the engine's internals. The same entry of X is made
in two markets that differ only in X's history before the entry: in one X traded
normally; in the other X had a stretch of sessions with volume 0 and a flat price (bars
present) that ended `m` sessions before the decision. The ratio L_halted / L_control
says how the stretch changes the impact charged per unit of notional at the same fill
size: below 1 = impact understated after the stretch, above 1 = overstated.

Expected (physical): a name that did not trade for 30 sessions has an unknown volatility
and an unknown liquidity, not a lower one; the impact charged right after resumption
should not be lower than for the same name with a normal history.

usage: python -I op_zero_volume_impact_after_resume.py   (no arguments; writes nothing)
exit 1 = for some tested window pair the impact per unit notional after the stretch is
more than 10 % below the control (understated); exit 0 otherwise."""

import sys

import numpy as np
import pandas as pd
from invest_evaluation.config import BacktestConfig, CostModel, ExecutionConfig, StrategyConfig
from invest_evaluation.engine import run_backtest

N, H0, H1 = 130, 40, 70  # X has volume 0 and a flat price on sessions [H0, H1)
dates = pd.bdate_range("2024-01-01", periods=N)
rng = np.random.default_rng(1)
pxX = 10 * np.cumprod(1 + rng.normal(0, 0.01, N))
pxY = 20 * np.cumprod(1 + rng.normal(0, 0.01, N))


def market(halted: bool) -> pd.DataFrame:
    rows = []
    for k, d in enumerate(dates):
        in_stretch = halted and H0 <= k < H1
        px = pxX[H0 - 1] if in_stretch else pxX[k]
        rows.append([d, "X", px, px, px, px, 0.0 if in_stretch else 1e6])
        rows.append([d, "Y", pxY[k], pxY[k], pxY[k], pxY[k], 1e6])
    return pd.DataFrame(rows, columns=["date", "instrument", "open", "high", "low", "close", "volume"])


class EnterXAt:
    """Long Y, then long X from the decision made at session `switch` on."""

    def __init__(self, switch: int) -> None:
        self.switch, self.i = switch, 0

    def target_weights(self, scores: pd.Series) -> pd.Series:
        w = pd.Series(0.0, index=scores.dropna().index)
        want = "X" if self.i >= self.switch else "Y"
        self.i += 1
        if want not in w.index:
            want = "Y"
        if want in w.index:
            w[want] = 1.0
        return w


sig = pd.DataFrame([[d, n, 1.0] for d in dates for n in ("X", "Y")], columns=["decision_date", "instrument", "score"])
IMPACT_COEF = 0.1


def first_x_fill(bars: pd.DataFrame, switch: int, adv_window: int, vol_window: int, delay: int) -> pd.Series | None:
    cfg = BacktestConfig(
        strategy=StrategyConfig(long_fraction=0.5, short_fraction=0.0, gross_leverage=1.0, min_names=1, rebalance_every=1),
        execution=ExecutionConfig(max_participation=1.0, min_price=0.0, min_adv_dollar=0.0, delay=delay),
        costs=CostModel(commission_bps=0, half_spread_bps=0, impact_coef=IMPACT_COEF, borrow_bps_annual=0,
                        adv_window=adv_window, vol_window=vol_window),
        initial_capital=1e5,
    )
    res = run_backtest(bars, sig, cfg, EnterXAt(switch))
    t = res.trades
    x = t[(t["instrument"] == "X") & (t["status"] == "filled") & (t["shares"] > 0)]
    return None if x.empty else x.iloc[0]


def coefficient(row: pd.Series) -> float:
    return float(row["impact"]) / (IMPACT_COEF * abs(float(row["notional"])) ** 1.5)


bad = 0
print("m = sessions between the stretch's end and the decision; L = daily_vol / sqrt(ADV$) read back from the fill's impact")
print(f"{'adv_w':>5} {'vol_w':>5} {'delay':>5} {'m':>3} {'fill date':>10} {'L_control':>12} {'L_halted':>12} {'ratio':>7}  verdict")
for adv_window, vol_window in ((20, 20), (5, 20), (20, 5), (1, 20)):
    for delay in (0, 1):
        for m in (0, 2, 5, 10):
            switch = H1 + m
            c = first_x_fill(market(False), switch, adv_window, vol_window, delay)
            h = first_x_fill(market(True), switch, adv_window, vol_window, delay)
            if c is None or h is None:
                print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} {'-':>10} no fill (control {c is not None}, halted {h is not None})")
                continue
            if c["date"] != h["date"]:
                print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} fill dates differ: {c['date'].date()} vs {h['date'].date()}")
                continue
            lc, lh = coefficient(c), coefficient(h)
            ratio = lh / lc if lc else float("nan")
            verdict = "understated" if ratio < 0.9 else ("overstated" if ratio > 1.1 else "within 10 %")
            bad += ratio < 0.9
            print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} {str(c['date'].date()):>10} {lc:12.4e} {lh:12.4e} {ratio:7.3f}  {verdict}"
                  + (f" (halted fill {h['notional']:.0f} of control {c['notional']:.0f} notional)" if abs(h['notional'] - c['notional']) > 1 else ""))
print(("FAIL" if bad else "PASS") + ": impact per unit notional understated (ratio < 0.9) after a zero-volume stretch in", bad, "case(s); every ratio above 1 means the engine charges more impact after the stretch than the control")
sys.exit(1 if bad else 0)
