"""Standalone economic identities on invented units; no repository imports or code execution."""
from fractions import Fraction


def executable_value(held, target, capacity):
    change = target - held
    return held + max(-capacity, min(capacity, change))


def portfolio(scale, held, weights, capacities):
    return tuple(executable_value(h, w * scale, c)
                 for h, w, c in zip(held, weights, capacities, strict=True))


def budget(scale, held, weights, capacities, leverage):
    values = portfolio(scale, held, weights, capacities)
    # Reserve room for every target, even when a buy is capped or rejected.
    excess = sum(max(abs(value) - abs(weight * scale), 0)
                 if value * weight > 0 else abs(value)
                 for value, weight in zip(values, weights, strict=True))
    return leverage * scale + excess


def verify_case(title, equity, leverage, held, weights, capacities, scale, expected, old):
    limit = leverage * equity
    assert scale == 0 or budget(scale, held, weights, capacities, leverage) <= limit
    if 0 < scale < equity:
        assert budget(scale + Fraction(1, 1000), held, weights, capacities, leverage) > limit
    assert portfolio(scale, held, weights, capacities) == expected
    assert sum(map(abs, expected)) == max(limit, budget(0, held, weights, capacities, leverage))
    assert sum(map(abs, portfolio(equity, held, weights, capacities))) == old
    pre_cash = equity - sum(held)
    after_cash = pre_cash - sum(new - previous for previous, new in zip(held, expected, strict=True))
    assert after_cash + sum(expected) == equity
    print(f"{title}: E'={scale}, holdings={expected}, cash={after_cash}, gross={sum(map(abs, expected))} vs {old} at E")
    return after_cash


equity = 1000
weights = (0, Fraction(1, 4), Fraction(1, 4))
old_values = (185, 285, 30)
new_values = (185, 235, 80)
cash = verify_case("0.5x, halted exit + secondary capped trim", equity, Fraction(1, 2),
                   old_values, weights, (0, 50, 1000), 320, new_values, 685)
cost = sum(abs(new - previous) for previous, new in zip(old_values, new_values, strict=True)) / 100
assert cost == 1
assert (cash - cost, equity - cost) == (499, 999)
assert sum(new_values) / (equity - cost) > 0.5
print(f"positive-fee flat close: cash={cash - cost:g}, NAV={equity - cost:g}, exposure={sum(new_values)/(equity-cost):.9f}")

verify_case("2x, halted long trim + capped short cover", equity, 2,
            (600, -800, 100), (Fraction(2, 5), Fraction(-3, 5), 1),
            (0, 100, 1000), 700, (600, -700, 700), 2300)
verify_case("2x fully liquid negative control", equity, 2,
            (600, -800, 100), (Fraction(2, 5), Fraction(-3, 5), 1),
            (1000, 1000, 1000), 1000, (400, -600, 1000), 2000)
verify_case("0.5x retained book alone exceeds allowance", equity, Fraction(1, 2),
            (550, 100), (0, Fraction(1, 2)), (0, 1000), 0, (550, 0), 1050)

open_price = 10
decision_avg = Fraction(2000 + 0, 2)
assert decision_avg == 1000
assert executable_value(0, 300, decision_avg / 10) == 100
assert executable_value(500, 0, decision_avg / 10) == 400
assert executable_value(0, 300, 0) == 0
assert executable_value(500, 0, 0) == 500
print(f"fill-session volume zero with previous ADV={decision_avg}: entry +10 shares, exit -10 shares; exhausted-window control 0")

shares, adjusted_last, raw_last, raw_settlement = 10, 10, 20, 16
adjusted_settlement = Fraction(adjusted_last, raw_last) * raw_settlement
assert adjusted_settlement == 8
for price in (adjusted_settlement, raw_settlement):
    proceeds = shares * price
    pnl = shares * (price - adjusted_last)
    benchmark_return = Fraction(price, adjusted_last) - 1
    assert proceeds == shares * adjusted_last + pnl
    print(f"supplied settlement={price}: cash={proceeds}, P&L={pnl}, benchmark return={benchmark_return}")
assert Fraction(raw_settlement, raw_last) - 1 == Fraction(adjusted_settlement, adjusted_last) - 1
