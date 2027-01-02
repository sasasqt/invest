"""Numerical probe of the mining scale check: for formulas check_scale_free accepts (hand list
plus 400 search draws), rescale one instrument's history before date T as a later corporate
action would (prices x c, volume / c, close_as_traded unchanged) and compare the scores before T
of every instrument, the rescaled one and its peers apart.
A formula that passes the check but changes = a gap, unless it is the rounding residue of
`ts_std` and `ts_corr` that REVIEW-47 and REVIEW-48 record. Changed on 2027-01-01: it prints
every formula that changes, not the first ten. Changed on 2027-01-02 (INV-PR61-DOC-14): it
compared the rescaled instrument's scores only, and did not say where that one has none."""

import sys

import numpy as np
import pandas as pd

from invest_data.schemas import read_market_bars
from invest_mining.expressions import (
    Panel,
    ScaleError,
    build_panel,
    check_scale_free,
    evaluate,
    parse,
    random_expression,
    restrict,
)

SYMBOL = "SYN003"
FACTOR = 0.37


def panels(bars: pd.DataFrame, before: pd.Timestamp) -> tuple[Panel, Panel]:
    """The panel as it is, and with SYMBOL's bars before that date rescaled."""
    alt = bars.copy()
    m = (alt["instrument"] == SYMBOL) & (alt["date"] < before)
    for f in ("open", "high", "low", "close"):
        alt.loc[m, f] *= FACTOR
    alt.loc[m, "volume"] /= FACTOR
    return build_panel(bars), build_panel(alt)


def compare(text: str, pair: tuple[Panel, Panel], before: pd.Timestamp) -> pd.DataFrame:
    """Per instrument: scores before that date, how many changed, and the largest change."""
    last = before - pd.Timedelta(days=1)
    a, b = (restrict(evaluate(text, p), p).loc[:last] for p in pair)
    changed = ~np.isclose(a, b, rtol=1e-9, atol=1e-12, equal_nan=True)
    return pd.DataFrame(
        {
            "scores": (a.notna() | b.notna()).sum(),
            "changed": changed.sum(axis=0),
            "largest": (a - b).abs().max(),
        }
    )


HAND = [
    "close / delay(close, 5) - 1",
    "(high - low) / close",
    "close / ts_max(close, 60)",
    "delta(log(close), 5)",
    "ts_rank(close, 20)",
    "ts_corr(close, volume, 20)",
    "sign(delta(close, 5))",
    "volume / ts_mean(volume, 20)",
    "log(dollar_volume)",
    "cs_rank(close_as_traded)",
    "open * close_as_traded / close",
    "volume * close / close_as_traded",
    "cs_zscore(ts_std(returns, 20))",
    "ts_min(low, 10) / ts_max(high, 10)",
    "log(high) - log(low)",
    "ts_sum(log(close), 5) - 5 * log(close)",
    "abs(delta(close, 3)) / close",
    "cs_rank(ts_mean(intraday_return, 5) * dollar_volume)",
    "ts_std(log(volume), 10)",
    "delta(log(volume), 5) + delta(log(close), 5)",
    "ts_mean(close, 5) / ts_mean(open, 5)",
]


def main() -> None:
    _, bars = read_market_bars(sys.argv[1])
    bars = bars[bars["date"] < "2021-06-01"]
    before = sorted(bars["date"].unique())[200]
    pair = panels(bars, before)
    rng = np.random.default_rng(11)
    texts = HAND + [str(random_expression(rng)) for _ in range(400)]
    found, refused = {}, []
    for i, text in enumerate(texts):
        try:
            check_scale_free(parse(text))
        except ScaleError:
            refused.append(text)
            continue
        found[i] = compare(text, pair, before)
    own = {i: t.loc[SYMBOL] for i, t in found.items()}
    peers = {i: t.drop(index=SYMBOL) for i, t in found.items()}
    gaps = [i for i in found if own[i]["changed"]]
    empty = [i for i in found if not own[i]["scores"]]
    print(f"accepted formulas probed: {len(found)}; refused by the check: {len(refused)}")
    print("hand-list refusals:", [h for h in HAND if h in refused])
    print(f"accepted, but {SYMBOL}'s scores change: {len(gaps)} (formula, scores, largest change)")
    for i in gaps:
        print(f"  {texts[i]}: {int(own[i]['changed'])}, {own[i]['largest']:.2g}")
    print(f"accepted, and {SYMBOL} has no score before the date, so none to compare: {len(empty)}")
    moved = [i for i in found if peers[i]["changed"].any()]
    alone = len(set(moved) - set(gaps))
    print(f"accepted, and a peer's scores change: {len(moved)}; {SYMBOL}'s do not: {alone}")
    for i in moved:
        print(f"  {texts[i]}: {int(peers[i]['changed'].sum())}, {peers[i]['largest'].max():.2g}")
    none = [i for i in found if not found[i]["scores"].any()]
    print(f"accepted, and no instrument has a score before the date: {len(none)}")
    print(f"distinct formulas among those accepted: {len({texts[i] for i in found})}")


if __name__ == "__main__":
    main()
