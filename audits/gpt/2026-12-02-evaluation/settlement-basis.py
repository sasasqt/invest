"""Standalone synthetic accounting. No invest imports or market observations."""
from fractions import Fraction as F
import json
from statistics import mean, stdev
from math import sqrt


def output(as_traded, adjusted, cash_per_actual_share, supplied, weight):
    capital = F(1000)
    # Economic cash: shares are sized in actual share units.
    actual_shares = capital * weight / as_traded
    economic_pnl = actual_shares * (cash_per_actual_share - as_traded)
    # Static trace: engine sizes in adjusted units and settles at supplied price.
    simulated_shares = capital * weight / adjusted
    simulated_pnl = simulated_shares * (supplied - adjusted)
    benchmark_economic = (cash_per_actual_share / as_traded - 1) / 3
    benchmark_trace = (supplied / adjusted - 1) / 3
    return {
        "actual_shares": str(actual_shares), "simulated_shares": str(simulated_shares),
        "economic_pnl": str(economic_pnl), "engine_equation_pnl": str(simulated_pnl),
        "economic_equity": str(capital + economic_pnl),
        "engine_equation_equity": str(capital + simulated_pnl),
        "benchmark_economic": str(benchmark_economic),
        "benchmark_engine_equation": str(benchmark_trace),
    }


def diagnostic_ir(event_return):
    # A hypothetical portfolio that has no exposure to the settled name.
    # All other comparator returns are zero; 252 equal-length synthetic intervals.
    portfolio = [F(1, 1000), F(-1, 1000)] * 126
    benchmark = [F(0)] * len(portfolio)
    benchmark[125] = event_return
    active = [p - b for p, b in zip(portfolio, benchmark, strict=True)]
    return float(mean(active)) / float(stdev(active)) * sqrt(252)


def main():
    raw = output(F(100), F(50), F(80), F(80), F(1))
    aligned = output(F(100), F(50), F(80), F(40), F(1))
    short = output(F(100), F(50), F(80), F(80), F(-1))
    worthless = output(F(100), F(50), F(0), F(0), F(1, 3))
    native_scale = output(F(100), F(100), F(80), F(80), F(1))
    assert raw["economic_equity"] == "800"
    assert raw["engine_equation_equity"] == "1600"
    assert raw["benchmark_economic"] == "-1/15"
    assert raw["benchmark_engine_equation"] == "1/5"
    assert aligned["engine_equation_equity"] == raw["economic_equity"]
    assert native_scale["engine_equation_equity"] == raw["economic_equity"]
    assert short["economic_equity"] == "1200" and short["engine_equation_equity"] == "400"
    assert worthless["economic_equity"] == worthless["engine_equation_equity"]
    ir_economic = diagnostic_ir(F(-1, 15))
    ir_trace = diagnostic_ir(F(1, 5))
    assert ir_economic > 0 > ir_trace
    print(json.dumps({"raw_nonzero_long": raw, "aligned_nonzero_long": aligned,
                      "raw_nonzero_short": short, "zero_equal_weight": worthless,
                      "same_scale_control": native_scale,
                      "hypothetical_ir": {"economic_basis":ir_economic,"mixed_basis":ir_trace}},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
