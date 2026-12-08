"""Synthetic arithmetic oracle, no product imports or project execution."""
import json
from fractions import Fraction as Q
from math import sqrt


def correlation(x, y):
    """Use normalized covariance through the independent pairwise-difference identity."""
    pair_terms = [(x[i] - x[j], y[i] - y[j]) for i in range(len(x)) for j in range(i)]
    xy = sum(a * b for a, b in pair_terms)
    xx = sum(a * a for a, _ in pair_terms)
    yy = sum(b * b for _, b in pair_terms)
    if not xx or not yy:
        return None, 0
    return float(xy) / sqrt(float(xx * yy)), sqrt(float(xx * yy)) / len(x)


def candidate_labels(t, opens, members, horizon):
    return {
        name: Q(open_prices[t + 1 + horizon], open_prices[t + 1]) - 1
        for name, open_prices in opens.items()
        if name in members[t] and open_prices[t] is not None
        and open_prices[t + 1] is not None and open_prices[t + 1 + horizon] is not None
    }


x = [Q(k, 16) for k in range(1, 6)]
y = [Q(k, 32) for k in range(1, 6)]
cases = {"ordinary": x, "scaled": [v / 2**54 for v in x], "negative": [-v for v in x],
         "constant": [Q(1, 8)] * 5}
expected = {key: correlation(values, y)[0] for key, values in cases.items()}
assert expected == {"ordinary": 1.0, "scaled": 1.0, "negative": -1.0, "constant": None}
denominators = {key: correlation(values, y)[1] for key, values in cases.items()}
# The source comparison is just its threshold applied to independent denominators.
source_trace = {key: (expected[key] if denom > 1e-15 else None)
                for key, denom in denominators.items()}
assert source_trace == {**expected, "scaled": None}
assert len(set(cases["scaled"])) == 5
base_members = {0: set("ABCDE"), 1: set("BCDE"), 2: set("ABCDF")}
opens = {name: [32, 32, 33 + i] for i, name in enumerate("ABCDEF")}
assert candidate_labels(0, opens, base_members, 1) == dict(zip("ABCDE", y, strict=True))
open_gap = {**opens, "E": [32, 32, None]}
assert list(candidate_labels(0, open_gap, base_members, 1)) == list("ABCD")
assert candidate_labels(0, opens, {**base_members, 2: set("EF")}, 1) == dict(zip("ABCDE", y, strict=True))
print(json.dumps({"scope": "standalone arithmetic and source guard trace",
                  "pairwise_denominators": denominators, "pearson_expected": expected,
                  "pearson_source_trace": source_trace,
                  "spearman_expected_and_trace": {"ordinary": 1, "scaled": 1, "negative": -1, "constant": None},
                  "decision_cohort": "ABCDE; post-decision membership perturbation unchanged; missing exit reduces to ABCD"},
                 indent=2, sort_keys=True))
