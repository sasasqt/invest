"""Standalone synthetic arithmetic. Imports no invest package or market data."""
from itertools import permutations
import json
import math
from statistics import NormalDist


def spearman_permutation(ranks):
    n = len(ranks)
    return 1 - 6 * sum((i - j) ** 2 for i, j in enumerate(ranks)) / (n * (n * n - 1))


def hac_statistic(samples, lag_count):
    """Bartlett quadratic form for an equally spaced dense series."""
    n = len(samples)
    mean = math.fsum(samples) / n
    residuals = [x - mean for x in samples]
    variance_of_mean = math.fsum(
        left * right * (1 - abs(i - j) / (lag_count + 1))
        for i, left in enumerate(residuals)
        for j, right in enumerate(residuals)
        if abs(i - j) <= lag_count
    ) / (n * n)
    return mean / math.sqrt(variance_of_mean)


def tail_pair(t):
    return {
        "t": t,
        "subtract_cdf": 1.0 - NormalDist().cdf(t),
        "normal_survival": 0.5 * math.erfc(t / math.sqrt(2.0)),
    }


def case(left, right):
    recipes = [
        next(ranks for ranks in permutations(range(5))
             if abs(spearman_permutation(ranks) - expected) < 1e-14)
        for expected in [left, right]
    ]
    samples = [spearman_permutation(ranks) for ranks in recipes] * 30
    return {"ranks": recipes, "dates": len(samples), "lags": 3,
            **tail_pair(hac_statistic(samples, 3))}


def main():
    extreme = case(-0.6, 0.8)
    moderate = case(-0.9, 1.0)
    assert extreme["subtract_cdf"] == 0 < extreme["normal_survival"]
    assert abs(moderate["subtract_cdf"] - moderate["normal_survival"]) < 1e-15
    lower = tail_pair(9.0)
    upper = tail_pair(10.0)
    assert lower["subtract_cdf"] == upper["subtract_cdf"] == 0.0
    assert lower["normal_survival"] > upper["normal_survival"] > 0
    # Alternative centering arithmetic, not an assertion about NumPy's reducer.
    constant = [0.9] * 60
    shifted = math.nextafter(constant[0], 0.0)
    assert constant[0] == constant[-1] and shifted != constant[0]
    print(json.dumps({"extreme": extreme, "moderate": moderate, "t9": lower, "t10": upper,
                      "constant_nonzero": {"ic": constant[0], "n": len(constant),
                                           "one_ulp_center_offset": constant[0] - shifted},
                      "holm_control": {"raw": [0.03, None], "family_size": 2,
                                       "expected_adjusted": [0.06, 1.0],
                                       "expected_status": ["rejected", "inconclusive"]}},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
