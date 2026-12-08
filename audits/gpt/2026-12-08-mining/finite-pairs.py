"""Data-only model of one overflowing derived score and its rank consequence."""
import json
import math
from fractions import Fraction


def rank_correlation(scores, labels):
    # This fixture has distinct scores and labels, so Spearman is 1-6 Σd²/[n(n²-1)].
    assert len(set(scores)) == len(set(labels)) == len(scores)
    n = len(scores)
    x_order = {item: rank for rank, item in enumerate(sorted(scores), 1)}
    y_order = {item: rank for rank, item in enumerate(sorted(labels), 1)}
    squares = sum((x_order[x] - y_order[y]) ** 2 for x, y in zip(scores, labels, strict=True))
    return Fraction(1) - Fraction(6 * squares, n * (n * n - 1))


close = volume = 1e160
nonfinite_score = close * volume
assert math.isfinite(close) and math.isfinite(volume)
assert math.isinf(nonfinite_score)
finite_scores = [32 * v for v in range(1, 6)]
finite_labels = [Fraction(v, 32) for v in range(1, 6)]
reported = rank_correlation(finite_scores + [nonfinite_score], finite_labels + [Fraction(0)])
expected = rank_correlation(finite_scores, finite_labels)
assert reported == Fraction(1, 7) and expected == 1
print(json.dumps({"scope": "standalone float product and mathematical rank oracle",
                  "close_and_volume_finite": True,
                  "dollar_volume": "+inf",
                  "when_infinite_pair_is_ranked": {"n": 6, "rho": str(reported)},
                  "finite_pair_control": {"n": 5, "rho": str(expected)}}, indent=2))
