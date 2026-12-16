"""One standalone capped-reversal check with a crossing-zero control."""
from fractions import Fraction


def capped_move(value, target, maximum):
    return value + max(-maximum, min(maximum, target - value))


equity = 1000
weight = Fraction(-1, 2)
leverage = 1
retained = capped_move(500, weight * equity, 300)
assert retained == 200 and retained * weight < 0
scale = equity - retained / leverage
opposite_leg = Fraction(1, 2) * scale
assert scale == 800 and opposite_leg == 400
assert capped_move(500, weight * scale, 300) == retained
print(f"Reversal stays long: locked long {retained}, E'={scale:g}, other long {opposite_leg:g}")

reversed_value = capped_move(retained, weight * equity, 300)
assert reversed_value == -100 and reversed_value * weight > 0
assert abs(reversed_value) < abs(weight * equity)
print(f"Reversal crosses to short: excess zero, E'={equity}, other long {equity // 2}")
