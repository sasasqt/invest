"""Exact synthetic arithmetic for marked books. No repository imports or data."""
from fractions import Fraction as F
import json


def invariant(open_equity, limit, retained, targets, expected_scale):
    """Check that the proposed target scale uses the available gross capacity."""
    retained_gross = sum(abs(v) for v in retained)
    free_gross = sum(abs(w) for w in targets) * expected_scale
    assert retained_gross + free_gross == open_equity * limit
    assert 0 < expected_scale < open_equity
    return {
        "scale": str(expected_scale),
        "retained_gross": str(retained_gross),
        "free_gross": str(free_gross),
        "gross_at_open": str((retained_gross + free_gross) / open_equity),
        "old_full_equity_gross": str(
            (retained_gross + sum(abs(w) for w in targets) * open_equity) / open_equity
        ),
    }


def book(open_cash, start_marks, end_marks, cost_rate=F(0)):
    """Transfers at open prices conserve marked equity except for explicit costs."""
    transfers = [end - start for start, end in zip(start_marks, end_marks, strict=True)]
    costs = sum(map(abs, transfers)) * cost_rate
    end_cash = open_cash - sum(transfers) - costs
    end_equity = end_cash + sum(end_marks)
    assert end_equity == open_cash + sum(start_marks) - costs
    return {
        "cash": str(end_cash),
        "equity": str(end_equity),
        "costs": str(costs),
        "same_mark_reported_gross": str(sum(map(abs, end_marks)) / end_equity),
    }


E = F(1000)
L = F(4, 5)
trades = {
    "blocked_exit": invariant(E, L, [F(400)], [L], F(500)),
    "partial_same_side_trim": invariant(E, L, [F(290)], [F(3, 5)], F(850)),
    "blocked_short_cover": invariant(E, L, [F(-250)], [L], F(1375, 2)),
}
trades["blocked_exit"].update(book(F(600), [F(400), F(0)], [F(400), F(400)]))
trades["partial_same_side_trim"].update(
    book(F(600), [F(400), F(0)], [F(290), F(510)], F(1, 100))
)
trades["blocked_short_cover"].update(book(F(1250), [F(-250), F(0)], [F(-250), F(550)]))
assert trades["partial_same_side_trim"]["cash"] == "969/5"
assert trades["partial_same_side_trim"]["equity"] == "4969/5"
assert F(trades["partial_same_side_trim"]["same_mark_reported_gross"]) > L
assert all(F(row["gross_at_open"]) < F(row["old_full_equity_gross"]) for row in trades.values())
trades["full_fill_control"] = {
    "scale": str(E),
    **book(F(600), [F(400), F(0)], [F(0), F(800)]),
}
assert trades["full_fill_control"]["same_mark_reported_gross"] == "4/5"
trades["unavoidable_excess_control"] = {
    "scale": "0",
    **book(F(100), [F(900), F(0)], [F(900), F(0)]),
}
assert F(trades["unavoidable_excess_control"]["same_mark_reported_gross"]) > L

# A fill-open price exists; prior trading can still leave a positive trailing estimate.
zero_fill = {"decision_window_dollar_volumes": [90_000, 30_000, 0],
             "fill_session_volume": 0, "fill_open": 25, "max_participation": "1/10"}
adv = F(sum(zero_fill["decision_window_dollar_volumes"]), 3)
cap_shares = F(zero_fill["max_participation"]) * adv / zero_fill["fill_open"]
assert cap_shares == 160
zero_fill.update({"estimated_capacity_shares": str(cap_shares), "physical_capacity_shares": 0,
                  "all_zero_adv_control_capacity": 0})

print(json.dumps({"scope": "synthetic arithmetic only; no engine or CLI execution",
                  "open_equity": str(E), "configured_gross": str(L), "books": trades,
                  "zero_fill_volume_control": zero_fill}, indent=2))
