"""Audit-only arithmetic on invented prices, with projected effects labeled."""
from collections import Counter
from fractions import Fraction
import json

NAMES = 5
MIN_DATES = 60


def opening(session, name):
    return 100 * Fraction(100 + name, 100) ** (session + 2)


def rank_order(values):
    return [sorted(values).index(v) + 1 for v in values]


def rank_correlation(scores, labels):
    # All executed nonconstant comparisons have five complete, untied names.
    squared = sum((a - b) ** 2 for a, b in zip(rank_order(scores), rank_order(labels)))
    n = len(scores)
    return 1 - Fraction(6 * squared, n * (n * n - 1))


def scores(session, pattern):
    # For log, rank order agrees with its positive argument. Nonpositive inputs
    # have no real value. The sign and ranks are exact rational OHLC arithmetic.
    if pattern == "constant":
        return [Fraction(1)] * NAMES
    close = []
    for name in range(NAMES):
        r = (name + session) % NAMES + 1
        if pattern == "all_nonpositive" or (pattern == "one_nonpositive" and name == NAMES - 1):
            r = -r
        close.append(opening(session, name) * (1 + Fraction(r, 100)))
    returns = [price / opening(session, name) - 1 for name, price in enumerate(close)]
    return [value if value > 0 else None for value in returns]


def summarize(sessions, pattern):
    eligible_label_days = 0
    eligible_pair_days = 0
    ic = []
    pair_counts = Counter()
    for decision in range(sessions):
        if decision + 2 >= sessions:
            continue
        labels = [
            opening(decision + 2, name) / opening(decision + 1, name) - 1
            for name in range(NAMES)
        ]
        eligible_label_days += 1
        score = scores(decision, pattern)
        pairs = sum(value is not None for value in score)
        pair_counts[pairs] += 1
        if pairs < NAMES:
            continue
        eligible_pair_days += 1
        if len(set(score)) == 1 or len(set(labels)) == 1:
            continue
        ic.append(rank_correlation(score, labels))
    return dict(sessions=sessions,pattern=pattern,
                complete_label_days=eligible_label_days,
                complete_pair_days=eligible_pair_days,rank_ic_days=len(ic),
                pair_histogram=dict(sorted(pair_counts.items())),
                exact_rank_ic_histogram={str(k): v for k,v in sorted(Counter(ic).items())})


def main():
    cases = {
        "pairless": summarize(67, "all_nonpositive"),
        "four_pairs": summarize(67, "one_nonpositive"),
        "paired": summarize(67, "positive"),
        "constant": summarize(67, "constant"),
        "too_few_label_days": summarize(61, "positive"),
    }
    expected = {
        "pairless": (65,0,0), "four_pairs": (65,0,0), "paired": (65,65,65),
        "constant": (65,65,0), "too_few_label_days": (59,59,59),
    }
    for key, counts in expected.items():
        row = cases[key]
        assert tuple(row[name] for name in ("complete_label_days","complete_pair_days","rank_ic_days")) == counts
    assert len(cases["paired"]["exact_rank_ic_histogram"]) > 1
    assert cases["too_few_label_days"]["complete_label_days"] < MIN_DATES <= cases["pairless"]["complete_label_days"]
    print(json.dumps({
        "scope": "exact synthetic h=1 label endpoints and rank-pair counts; no repository code, ledger, CLI or HAC calculation",
        "cases": cases,
        "source_projected_effects": {
            "pairless_initial_fresh_confirm": {"append_family_size": 1, "raw_test_status": "insufficient_data",
                "test_outcome": "inconclusive", "confirmation_use": "confirmatory", "n_dates": 0, "p_holm_placeholder": 1},
            "pairless_after_record": {"ledger_check_refuses_inside_reservation": False,
                "same_window_reconfirmation_use": "exploratory", "strict_reconfirmation_refuses": True},
            "empty_family_search": {"confirmation_window_counted_by_used_windows": False,
                "exact_repeat_id_may_still_be_exploratory": True},
            "labels_refusal": "preflight stops before output preparation and append",
            "factor_and_portfolio": "for evidence attached to a valid exported scored input, factor remains inconclusive; portfolio is evaluated separately",
        },
    }, indent=2))


if __name__ == "__main__":
    main()
