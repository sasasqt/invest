"""Open place (reviewer 2, run 2026-11-22): "engine.py:309-310 (exit fallback,
min_periods=1): a fill session whose volume is NaN rather than 0 under execution.delay >= 1".

Two questions, answered without reading the engine's internals:
1. Can a NaN volume reach the engine through a published bundle? `publish_market_bars` is
   given a bar with volume NaN (the contract declares volume non-nullable).
2. Through the Python API (`run_backtest` on a DataFrame), does an order fill on a session
   whose own volume is NaN, under delay 1 (decision two sessions earlier)? The fill
   session's volume is the only quantity that says whether anything traded there.

Expected (physical): no fill on a session whose volume is unknown or zero; a bundle with a
NaN volume is refused on publication.

usage: python -I op_nan_volume_fill_session.py <tmp dir>   (writes only under <tmp dir>)
exit 1 = a fill happened on the NaN-volume session through the Python API, 0 otherwise.
The bundle outcome is printed either way."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from invest_data.bundle import BundleError
from invest_data.schemas import publish_market_bars
from invest_data.sources import SYNTHETIC_METADATA
from invest_evaluation.config import BacktestConfig, CostModel, ExecutionConfig, StrategyConfig
from invest_evaluation.engine import run_backtest

tmp = Path(sys.argv[1])
tmp.mkdir(parents=True, exist_ok=True)
N, F = 100, 60  # X's volume is NaN on session F only
dates = pd.bdate_range("2024-01-01", periods=N)
rng = np.random.default_rng(1)
pxX = 10 * np.cumprod(1 + rng.normal(0, 0.01, N))
pxY = 20 * np.cumprod(1 + rng.normal(0, 0.01, N))
rows = []
for k, d in enumerate(dates):
    rows.append([d, "X", pxX[k], pxX[k], pxX[k], pxX[k], np.nan if k == F else 1e6])
    rows.append([d, "Y", pxY[k], pxY[k], pxY[k], pxY[k], 1e6])
bars = pd.DataFrame(rows, columns=["date", "instrument", "open", "high", "low", "close", "volume"])

# 1. the bundle route
try:
    publish_market_bars(bars, tmp / "market", dataset_id="nanvol", metadata=SYNTHETIC_METADATA)
    bundle_outcome = "PUBLISHED (a NaN volume passed the contract)"
    bundle_refused = False
except BundleError as exc:
    bundle_outcome = f"refused: {exc}"
    bundle_refused = True
print("bundle route:", bundle_outcome)


# 2. the Python API with delay 1: a decision at F-2 fills at F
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
cfg = BacktestConfig(
    strategy=StrategyConfig(long_fraction=0.5, short_fraction=0.0, gross_leverage=1.0, min_names=1, rebalance_every=1),
    execution=ExecutionConfig(max_participation=0.05, min_price=0.0, min_adv_dollar=0.0, delay=1),
    costs=CostModel(commission_bps=0, half_spread_bps=0, impact_coef=0.1, borrow_bps_annual=0, adv_window=20, vol_window=20),
    initial_capital=1e5,
)
res = run_backtest(bars, sig, cfg, EnterXAt(F - 2))
t = res.trades.copy()
vol = bars.set_index(["date", "instrument"])["volume"]
t["session_volume"] = [vol.get((d, n), np.nan) for d, n in zip(t["date"], t["instrument"])]
on_f = t[(t["date"] == dates[F]) & (t["instrument"] == "X")]
print("X trade rows on the NaN-volume session:")
print(on_f[["date", "instrument", "status", "reason", "decision_date", "shares", "notional", "participation", "session_volume"]].to_string(index=False) if len(on_f) else "  none")
filled = on_f[on_f["status"] == "filled"]
if len(filled):
    print(f"FAIL: {len(filled)} fill(s) on a session whose volume is NaN (Python API, delay 1); "
          f"bundle route {'refused' if bundle_refused else 'NOT refused'}")
    sys.exit(1)
print("PASS: no fill on the NaN-volume session")
sys.exit(0)
