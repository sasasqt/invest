"""Standalone synthetic arithmetic check. Imports no Invest code or dependencies."""

import hashlib
import json
import math
from fractions import Fraction
from statistics import NormalDist


def reference(target):
    n = 64
    amplitude = Fraction(1, 128)
    offset = target * amplitude / n
    returns = [offset + (amplitude if j % 2 == 0 else -amplitude) for j in range(n)]
    lag_count = math.floor(4 * (n / 100) ** (2 / 9))
    assert lag_count == 3

    # Each lag has n - k products, all sharing sign (-1)**k. With three
    # Bartlett lags the resulting coefficients add to 1/64 of amplitude².
    long_run_variance = amplitude**2 * (1 + Fraction(-3 * 63 + 2 * 62 - 61, 2 * n))
    assert long_run_variance == amplitude**2 / n
    se = math.sqrt(long_run_variance / n)
    t = float(offset / se)
    assert t == target

    # Two independent expressions for the same two-sided Gaussian probability.
    stable = math.erfc(abs(t) / math.sqrt(2))
    cdf_complement = 2 * (1 - NormalDist().cdf(abs(t)))
    if abs(t) >= 7:
        z = abs(t)
        density = math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        # Mills' bounds on each normal tail also rule out a true zero here.
        assert 2 * density * z / (1 + z * z) < stable < 2 * density / z
    encoded = json.dumps(returns, default=str, separators=(",", ":")).encode()
    return {
        "target_t": target,
        "n": n,
        "lags": lag_count,
        "periodic_amplitude": str(amplitude),
        "mean": str(offset),
        "lr_variance": str(long_run_variance),
        "standard_error": se,
        "synthetic_fraction_vector_sha256": hashlib.sha256(encoded).hexdigest(),
        "cdf_complement_arithmetic": cdf_complement,
        "reference_normal_survival": stable,
        "reference_json_round_trip": json.loads(json.dumps({"p": stable}))["p"],
        "reference_below_point05": stable < 0.05,
        "cdf_complement_below_point05": cdf_complement < 0.05,
    }


def main():
    cases = {target: reference(target) for target in (0, 1, 2, 7, 8, 9, -9, 10)}
    assert cases[9]["reference_normal_survival"] == cases[-9]["reference_normal_survival"] > 0
    assert cases[9]["cdf_complement_arithmetic"] == cases[-9]["cdf_complement_arithmetic"] == 0
    assert cases[8]["reference_normal_survival"] > cases[9]["reference_normal_survival"]
    assert cases[9]["reference_normal_survival"] > cases[10]["reference_normal_survival"] > 0
    for target in (0, 1, 2):
        case = cases[target]
        assert math.isclose(case["reference_normal_survival"], case["cdf_complement_arithmetic"], rel_tol=1e-14)
    assert all(case["reference_below_point05"] == case["cdf_complement_below_point05"] for case in cases.values())
    print(json.dumps({"scope": "synthetic arithmetic only; no product execution", "cases": list(cases.values())}, indent=2))


if __name__ == "__main__":
    main()
