"""Reviewer 2 variant of op_zero_volume_impact_after_resume.py: same two-name market, same strategy
and config, but the halted market's post-stretch price path CONTINUES from the pinned level (no jump at
resumption): price[k] = pxX[k] * pxX[H0-1] / pxX[H1-1] for k >= H1, so the first post-resumption return is
the control's ordinary daily return. This isolates the hypothesised volatility collapse on flat prices
from the jump return the original design injects into the volatility window.
L = impact / (impact_coef * notional**1.5) read back from the first X fill; ratio = L_halted / L_control.
usage: python -I c1_variant_no_jump.py   (no arguments; writes nothing); exit 1 if any ratio < 0.9."""
import sys
import numpy as np
import pandas as pd
from invest_evaluation.config import BacktestConfig, CostModel, ExecutionConfig, StrategyConfig
from invest_evaluation.engine import run_backtest

N, H0, H1 = 130, 40, 70
dates = pd.bdate_range("2024-01-01", periods=N)
rng = np.random.default_rng(1)
pxX = 10 * np.cumprod(1 + rng.normal(0, 0.01, N))
pxY = 20 * np.cumprod(1 + rng.normal(0, 0.01, N))

def market(halted: bool) -> pd.DataFrame:
    rows = []
    scale = pxX[H0 - 1] / pxX[H1 - 1]
    for k, d in enumerate(dates):
        in_stretch = halted and H0 <= k < H1
        if in_stretch:
            px = pxX[H0 - 1]
        elif halted and k >= H1:
            px = pxX[k] * scale
        else:
            px = pxX[k]
        rows.append([d, "X", px, px, px, px, 0.0 if in_stretch else 1e6])
        rows.append([d, "Y", pxY[k], pxY[k], pxY[k], pxY[k], 1e6])
    return pd.DataFrame(rows, columns=["date", "instrument", "open", "high", "low", "close", "volume"])

class EnterXAt:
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

def first_x_fill(bars, switch, adv_window, vol_window, delay):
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

def coefficient(row):
    return float(row["impact"]) / (IMPACT_COEF * abs(float(row["notional"])) ** 1.5)

bad = 0
print(f"{'adv_w':>5} {'vol_w':>5} {'delay':>5} {'m':>3} {'fill date':>10} {'L_control':>12} {'L_halted':>12} {'ratio':>7}  verdict")
for adv_window, vol_window in ((20, 20), (5, 20), (20, 5), (1, 20), (1, 5)):
    for delay in (0, 1):
        for m in (0, 2, 5, 10):
            switch = H1 + m
            c = first_x_fill(market(False), switch, adv_window, vol_window, delay)
            h = first_x_fill(market(True), switch, adv_window, vol_window, delay)
            if c is None or h is None:
                print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} no fill (control {c is not None}, halted {h is not None})"); continue
            if c["date"] != h["date"]:
                print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} fill dates differ"); continue
            lc, lh = coefficient(c), coefficient(h)
            ratio = lh / lc
            verdict = "understated" if ratio < 0.9 else ("overstated" if ratio > 1.1 else "within 10 %")
            bad += ratio < 0.9
            print(f"{adv_window:>5} {vol_window:>5} {delay:>5} {m:>3} {str(c['date'].date()):>10} {lc:12.4e} {lh:12.4e} {ratio:7.3f}  {verdict}")
print(("UNDERSTATED" if bad else "NOT understated") + f": {bad} case(s) with ratio < 0.9 when the resumption carries no jump")
sys.exit(1 if bad else 0)
