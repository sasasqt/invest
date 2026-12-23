"""Standalone synthetic accounting reference. No invest imports or data."""
from fractions import Fraction as F
import json
from math import sqrt
from statistics import mean, stdev

SESSIONS = 252
EVENT = 126
A_ORDINARY = F(3, 1000)
B = [F(1 + i % 2, 1000) for i in range(SESSIONS)]
# Hold only B, with zero fees and cash return. A was one of two benchmark
# members at its last close, and has no ordinary return on or after EVENT.
# Quotes are defined as returns to isolate the comparator from portfolio, not
# submitted as instrument bars or a production reproduction.
AS_OF_MARK = F(50)


def comparison(election, returns=B):
    valid = [(r, b) for r, b in zip(returns, election, strict=True) if b is not None]
    n = len(valid)
    active = [r - b for r, b in valid]
    te = stdev([float(a) for a in active]) if n > 1 else 0
    ir = float(mean(active)) / te * sqrt(SESSIONS) if n >= 20 and te > 1e-15 else None
    status = "undefined" if ir is None else "pass" if ir > 0 else "fail"
    return dict(aligned=n, active_total_exact=str(sum(active)), info_ratio=ir, gate=status)


no_event = [(A_ORDINARY + b) / 2 if i < EVENT else b for i, b in enumerate(B)]


def with_settlement(proceeds):
    result = no_event.copy()
    result[EVENT] = (B[EVENT] + F(proceeds) / AS_OF_MARK - 1) / 2
    return result


assert no_event[EVENT] == F(1, 1000)
assert with_settlement(10)[EVENT] == F(-799, 2000)
assert with_settlement(80)[EVENT] == F(601, 2000)
replays = {
    "no_event": comparison(no_event),
    "matched_basis_10": comparison(with_settlement(10)),
    "incompatible_raw_80": comparison(with_settlement(80)),
    "matched_basis_zero": comparison(with_settlement(0)),
    "external_same_price_returns": comparison(B),
    "nineteen_aligned": comparison(no_event[:19] + [None]*(SESSIONS-19)),
    "twenty_aligned": comparison(no_event[:20] + [None]*(SESSIONS-20)),
}
expected_gates = ["fail", "pass", "fail", "pass", "undefined", "undefined", "fail"]
assert [cell["gate"] for cell in replays.values()] == expected_gates
assert {cell["aligned"] for cell in list(replays.values())[:5]} == {252}
# Separate one-position cash accounting control. No holding in this instrument
# is the key reason the preceding strategy's returns are identical.
capital = F(1000)
shares = F(10)
cash = capital - shares * AS_OF_MARK
ledger = {}
for settlement in (10, 80, 0):
    after = cash + shares * settlement
    pnl = shares * (F(settlement) - AS_OF_MARK)
    assert after == capital + pnl
    ledger[str(settlement)] = {"closing_cash": int(after), "realized_pnl": int(pnl), "shares": 0}
assert [x["realized_pnl"] for x in ledger.values()] == [-400, 300, -500]
print(json.dumps({
    "scope": "Synthetic arithmetic and one optional universe benchmark gate, no full portfolio verdict or invest execution",
    "sessions": SESSIONS, "event_index": EVENT, "pre_event_mark": str(AS_OF_MARK),
    "strategy": "B only at supplied daily returns; A is a benchmark-only member for the gate card",
    "strategy_returns_fixed": list(map(str, B)),
    "gate_checks": replays, "separate_held_long_controls": ledger,
}, indent=2))
