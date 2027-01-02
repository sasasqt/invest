"""Compares what `causality_variant_probe.py` does not: the decisions made up to and including
the cut, and the liquidity estimates their orders used. Same market, signals and price shock.

Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-02); not part of the
2026-11-18 run. On `eb64ad8` both tests pass. Mutant M3 (scores one session ahead) fails the
decision test, and mutant M2 (liquidity one session ahead) fails only the liquidity test.
"""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from invest_data.sources import SyntheticConfig, synthetic_market
from invest_evaluation.config import BacktestConfig, StrategyConfig
from invest_evaluation.engine import BacktestResult, run_backtest

KEY = ["decision_date", "instrument"]


@pytest.fixture(scope="module")
def market() -> pd.DataFrame:
    return synthetic_market(SyntheticConfig(n_instruments=30, n_days=260, seed=5))


@pytest.fixture(scope="module")
def signals(market: pd.DataFrame) -> pd.DataFrame:
    close = market.pivot(index="date", columns="instrument", values="close")
    long = (-(close / close.shift(5) - 1)).stack().rename("score").reset_index()
    long.columns = pd.Index([*KEY, "score"])
    return long.dropna().reset_index(drop=True)


def shocked(market: pd.DataFrame, cut: pd.Timestamp) -> pd.DataFrame:
    out = market.copy()
    later = out["date"] > cut
    prices = ["open", "high", "low", "close"]
    out.loc[later, prices] *= np.exp(np.random.default_rng(0).normal(0, 0.2, (later.sum(), 1)))
    return out


def decisions(result: BacktestResult, cut: pd.Timestamp) -> pd.DataFrame:
    """Every decision row up to and including the cut, by key: eligibility, score and weight."""
    d = result.decisions
    kept = d[d["decision_date"] <= cut].set_index(KEY).sort_index()
    assert kept.index.is_unique and kept.index.get_level_values(0).max() == cut
    return kept[["score", "weight"]]


def order_adv(result: BacktestResult, cut: pd.Timestamp) -> pd.Series:
    """The average dollar volume behind each fill decided up to and including the cut."""
    t = result.trades
    kept = t[(t["status"] == "filled") & (t["decision_date"] <= cut)].set_index(KEY).sort_index()
    assert kept.index.is_unique and kept.index.get_level_values(0).max() == cut
    return (kept["notional"].abs() / kept["participation"]).rename("adv")


@pytest.mark.parametrize("every", [5, 1])
def test_decisions_up_to_the_cut_ignore_the_future(
    market: pd.DataFrame, signals: pd.DataFrame, every: int
) -> None:
    cfg = replace(BacktestConfig(), strategy=replace(StrategyConfig(), rebalance_every=every))
    cut = pd.Timestamp(sorted(market["date"].unique())[150])
    flipped = signals.copy()
    flipped.loc[flipped["decision_date"] > cut, "score"] *= -1
    base = run_backtest(market, signals, cfg, record_decisions=True)
    alt = run_backtest(shocked(market, cut), flipped, cfg, record_decisions=True)
    pd.testing.assert_frame_equal(decisions(base, cut), decisions(alt, cut), check_exact=True)


@pytest.mark.parametrize("every", [5, 1])
def test_order_liquidity_up_to_the_cut_ignores_the_future(
    market: pd.DataFrame, signals: pd.DataFrame, every: int
) -> None:
    cfg = replace(BacktestConfig(), strategy=replace(StrategyConfig(), rebalance_every=every))
    cut = pd.Timestamp(sorted(market["date"].unique())[150])
    base = order_adv(run_backtest(market, signals, cfg), cut)
    alt = order_adv(run_backtest(shocked(market, cut), signals, cfg), cut)
    common = base.index.intersection(alt.index)
    assert cut in common.get_level_values(0)
    pd.testing.assert_series_equal(base.loc[common], alt.loc[common], rtol=1e-9)
