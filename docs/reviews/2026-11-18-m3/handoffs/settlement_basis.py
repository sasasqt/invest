"""A delisting settlement enters cash, P&L and the universe benchmark as given, so it must be on
the basis of the bars. One stock trades at 80 throughout, in a bundle whose adjusted prices are 40
(one real share = two adjusted ones). It is bought with the whole capital at no cost and settled.
Written on 2027-01-02 for the ChatGPT review of #61 (INV-PR61-DOC-12)."""

import numpy as np
import pandas as pd

from invest_evaluation.config import BacktestConfig
from invest_evaluation.engine import run_backtest

AS_TRADED, ADJUSTED = 80.0, 40.0
dates = pd.bdate_range("2024-01-01", periods=40)


class Hold:
    def target_weights(self, scores: pd.Series) -> pd.Series:
        return pd.Series(1.0, index=scores.index)


bars = pd.DataFrame({"date": dates, "instrument": "A", "volume": 1e9})
for field in ("open", "high", "low", "close"):
    bars[field] = ADJUSTED
# A little noise long before the purchase: the engine needs a price volatility above zero.
early = bars.index < 20
bars.loc[early, "close"] *= 1 + 0.001 * np.sin(np.arange(20))
bars["high"], bars["low"] = bars["close"].clip(lower=ADJUSTED), bars["close"].clip(upper=ADJUSTED)
signals = pd.DataFrame({"decision_date": dates[30:31], "instrument": "A", "score": 1.0})
free = {"commission_bps": 0, "half_spread_bps": 0, "impact_coef": 0}
config = BacktestConfig.from_dict(
    {
        "strategy": {"min_names": 1},
        "execution": {"max_participation": 1.0, "min_price": 0.0},
        "costs": {**free, "borrow_bps_annual": 0, "cash_rate_annual": 0},
    }
)
for name, price in (("adjusted", ADJUSTED), ("as traded", AS_TRADED)):
    event = pd.DataFrame([{"date": dates[35], "instrument": "A", "settlement_price": price}])
    result = run_backtest(bars, signals, config, strategy=Hold(), delistings=event)
    shares = -result.trades.iloc[-1]["shares"]
    gain = result.daily["equity"].iloc[-1] - config.initial_capital
    benchmark = result.benchmark[dates[35]]
    print(
        f"settled at {price:.0f} ({name} basis): {shares:.0f} adjusted = {shares / 2:.0f} real "
        f"shares, P&L {gain:.0f} (right: 0), benchmark on the day {benchmark:+.0%}"
    )
