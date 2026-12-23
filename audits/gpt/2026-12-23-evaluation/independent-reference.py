"""Synthetic book and information ratio. Imports no repository packages."""

from fractions import Fraction
from math import isclose, sqrt
from statistics import mean, stdev


CAPITAL = Fraction(1000)
RAW_MARK = Fraction(10)
RAW_PROCEEDS = Fraction(8)
EVENT_SESSION = 30
SESSIONS = 60
ANNUALIZATION = 252


def ratio(portfolio, benchmark):
    active = [p - b for p, b in zip(portfolio, benchmark, strict=True) if b is not None]
    if len(active) < 20:
        return None, "fewer_than_20_aligned_returns"
    tracking_error = stdev(active)
    if tracking_error == 0:
        return None, "zero_tracking_error"
    return float(mean(active)) / tracking_error * sqrt(ANNUALIZATION), "ok"


def long_book(mark, proceeds):
    units = CAPITAL / mark
    nav = units * mark
    if proceeds is None:
        return units, Fraction(0), nav, Fraction(0)
    cash = units * proceeds
    return Fraction(0), cash, cash, cash - nav


def case(mark, proceeds):
    retained_units, cash, nav, pnl = long_book(mark, proceeds)
    assert nav == cash + retained_units * mark == CAPITAL + pnl
    strategy_event = (nav - CAPITAL) / CAPITAL
    a_return = (proceeds - mark) / mark if proceeds is not None else None
    universe_event = a_return / 2 if a_return is not None else Fraction(0)
    portfolio = [Fraction(0)] * SESSIONS
    universe = [Fraction(0)] * SESSIONS
    external = [Fraction(0)] * SESSIONS
    portfolio[EVENT_SESSION] = strategy_event
    universe[EVENT_SESSION] = universe_event
    universe_ir, universe_status = ratio(portfolio, universe)
    external_ir, external_status = ratio(portfolio, external)
    return (retained_units, cash, nav, pnl, strategy_event, universe_event,
            universe_ir, universe_status, external_ir, external_status)


def summarize(label, row):
    _, cash, nav, pnl, portfolio, universe, ir, status, external, external_status = row
    optional_gate = "undefined" if ir is None else "pass" if ir > 0 else "fail"
    ir_display = f"{ir:+.9f}" if ir is not None else status
    ex_display = f"{external:+.9f}" if external is not None else external_status
    print(f"{label}: cash={cash}, nav={nav}, pnl={pnl}; "
          f"net={float(portfolio):+.2%}, universe={float(universe):+.2%}, "
          f"universe_ir={ir_display}, positive_ir_gate={optional_gate}, "
          f"external_ir={ex_display}")


def main():
    reference = case(RAW_MARK, RAW_PROCEEDS)
    multiplier = Fraction(1, 2)
    same_basis = case(multiplier * RAW_MARK, multiplier * RAW_PROCEEDS)
    mixed_basis = case(multiplier * RAW_MARK, RAW_PROCEEDS)
    assert reference == same_basis
    assert reference[:6] == (0, 800, 800, -200, Fraction(-1, 5), Fraction(-1, 10))
    assert mixed_basis[:6] == (0, 1600, 1600, 600, Fraction(3, 5), Fraction(3, 10))
    expected_magnitude = sqrt(ANNUALIZATION / SESSIONS)
    assert isclose(reference[6], -expected_magnitude)
    assert isclose(mixed_basis[6], expected_magnitude)
    assert isclose(reference[8], -expected_magnitude)
    assert isclose(mixed_basis[8], expected_magnitude)
    absent = case(RAW_MARK, None)
    assert absent[:6] == (100, 0, 1000, 0, 0, 0)
    assert absent[6:8] == (None, "zero_tracking_error")
    worthless = case(RAW_MARK, Fraction(0))
    assert worthless == case(multiplier * RAW_MARK, Fraction(0))
    assert ratio([Fraction(0)] * 20, [None] + [Fraction(0)] * 19) == (
        None, "fewer_than_20_aligned_returns"
    )
    summarize("constant-scale reference", reference)
    summarize("adjusted-consistent negative control", same_basis)
    summarize("mixed basis", mixed_basis)
    summarize("absent-settlement negative control", absent)
    summarize("zero-settlement negative control", worthless)
    print("19 aligned observations: fewer_than_20_aligned_returns")


if __name__ == "__main__":
    main()
