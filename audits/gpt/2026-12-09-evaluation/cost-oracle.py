"""Audit-only arithmetic. Synthetic returns and dollar-volume values, no product imports."""
import json
from math import isclose, sqrt
from statistics import mean, stdev


def price_cost(returns, volume, requested):
    vol = stdev(returns)
    adv = mean(volume)
    filled = min(requested, .05 * adv)
    rate = .5 * vol * sqrt(filled / adv)
    return dict(adv=adv, vol=vol, notional=filled,
                participation=filled / adv, impact=filled * rate)


normal = [-.02, .02, -.02, .02]
flat = [-.02, .02, 0, 0]
jump = [-.02, .02, 0, .08]
full = [10_000] * 4
zero = [10_000, 10_000, 0, 10_000]
configs = {
    "reference": (normal, full),
    "volume_only": (normal, zero),
    "flat_only": (flat, full),
    "flat_zero_volume": (flat, zero),
    "resumption_jump": (jump, zero),
}
out = {
    name: {str(n): price_cost(*args, n) for n in (100, 1000)}
    for name, args in configs.items()
}
assert isclose(out["flat_zero_volume"]["100"]["vol"] /
               out["reference"]["100"]["vol"], sqrt(.5))
assert isclose(out["volume_only"]["100"]["impact"] /
               out["reference"]["100"]["impact"], sqrt(4 / 3))
assert isclose(out["volume_only"]["1000"]["impact"] /
               out["reference"]["1000"]["impact"], .75)
assert isclose(out["flat_zero_volume"]["100"]["impact"] /
               out["reference"]["100"]["impact"], sqrt(2 / 3))
assert isclose(out["flat_zero_volume"]["1000"]["impact"] /
               out["reference"]["1000"]["impact"], .75 * sqrt(.5))
assert out["resumption_jump"]["100"]["impact"] > out["reference"]["100"]["impact"]
out["missing_bar"] = {
    "strict_entry_adv": None,
    "strict_entry_vol": None,
    "eligible": False,
    "held_exit": {str(n): price_cost([-.02, .02], [10000] * 3, n)
                  for n in (100, 1000)},
    "definition": "Replace the penultimate bar in flat_zero_volume with an absent row. "
                  "Its dollar volume and the adjacent two returns are absent.",
}
out["default_20_control"] = {
    "reference": price_cost([-.02, .02] * 10, [10000] * 20, 100),
    "flat_zero_volume": price_cost([-.02, .02] * 9 + [0, 0], [10000] * 18 + [0, 10000], 100),
}
print(json.dumps(out, indent=2, allow_nan=False, sort_keys=True))
