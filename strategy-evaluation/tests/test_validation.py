# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Portfolio verdicts follow declared rules and stay separate from factor evidence."""

import json

import numpy as np
import pandas as pd
import pytest

from invest_data.schemas import publish_market_bars, publish_signals
from invest_data.sources import SYNTHETIC_METADATA
from invest_evaluation.cli import main
from invest_evaluation.config import BacktestConfig, ValidationConfig
from invest_evaluation.metrics import return_metrics
from invest_evaluation.stats import strategy_statistics
from invest_evaluation.validation import factor_section, portfolio_verdict

RETURNS = pd.Series(0.001, index=pd.bdate_range("2020-01-01", periods=300))
SCENARIOS = pd.DataFrame({"scenario": ["base", "costs_x2", "delay_1"], "sharpe": [1.0, 0.5, 0.2]})
METRICS = {
    "performance": {"sharpe": {"value": 1.0, "status": "ok"}},
    "benchmark": {"information_ratio": {"value": 0.3, "status": "ok"}},
}


def _stats(ci=(0.2, 1.8), dsr=0.99):
    return {
        "bootstrap": {"status": "ok", "level": 0.95, "sharpe_ci": list(ci)},
        "deflated_sharpe": {"status": "ok", "dsr": dsr, "n_trials": 3},
    }


def _verdict(rules=None, returns=RETURNS, metrics=METRICS, stats=None, scenarios=SCENARIOS):
    rules = rules or ValidationConfig()
    return portfolio_verdict(rules, returns, metrics, stats or _stats(), scenarios)


def test_supported_only_when_every_declared_rule_passes():
    verdict = _verdict(ValidationConfig(benchmark="universe"))
    assert verdict["status"] == "supported" and verdict["reasons"] == []
    assert verdict["evaluation_window"] == {"start": "2020-01-01", "end": "2021-02-23"}
    assert [c["name"] for c in verdict["checks"]] == [
        "solvency",
        "net_sharpe_validity",
        "sessions",
        "net_sharpe_ci",
        "deflated_sharpe",
        "stress:costs_x2",
        "stress:delay_1",
        "benchmark:universe",
    ]
    assert verdict["rules"]["stress_scenarios"] == ["costs_x2", "delay_1"]


@pytest.mark.parametrize(
    ("kwargs", "status", "failed"),
    [
        ({"stats": _stats(ci=(-1.5, -0.1))}, "rejected", "net_sharpe_ci"),
        ({"stats": _stats(ci=(-0.3, 1.2))}, "inconclusive", "net_sharpe_ci"),
        ({"stats": _stats(dsr=0.5)}, "inconclusive", "deflated_sharpe"),
        (
            {"scenarios": SCENARIOS.assign(sharpe=[1.0, -0.2, 0.3])},
            "inconclusive",
            "stress:costs_x2",
        ),
        ({"scenarios": None}, "inconclusive", "stress:costs_x2"),
        (
            {"rules": ValidationConfig(benchmark="external"), "metrics": {}},
            "inconclusive",
            "benchmark:external",
        ),
        ({"returns": RETURNS.iloc[:100]}, "insufficient_data", "sessions"),
        (
            {"stats": {"bootstrap": {"status": "undefined", "reason": "zero_dispersion"}}},
            "insufficient_data",
            "net_sharpe_ci",
        ),
    ],
)
def test_verdict_statuses_name_the_rule_behind_them(kwargs, status, failed):
    verdict = _verdict(**kwargs)
    assert verdict["status"] == status
    assert any(reason.startswith(f"{failed}:") for reason in verdict["reasons"])


def test_undefined_scenario_sharpe_cannot_support_a_portfolio():
    verdict = _verdict(scenarios=SCENARIOS.assign(sharpe=[1.0, float("nan"), 0.3]))
    check = next(c for c in verdict["checks"] if c["name"] == "stress:costs_x2")
    assert verdict["status"] == "inconclusive" and check["status"] == "undefined"


@pytest.mark.parametrize("loss", [-1.0, -1.1])
def test_insolvency_overrides_positive_statistics_without_stress_rules(loss):
    returns = pd.Series(
        np.random.default_rng(0).normal(0.044, 0.001, 400),
        index=pd.bdate_range("2020-01-01", periods=400),
    )
    returns.iloc[-1] = loss
    performance = return_metrics(returns, v0=1000.0, annualization=252)
    metrics = {"performance": {key: value.to_dict() for key, value in performance.items()}}
    # The statistics layer no longer gives an insolvent path an interval or DSR
    # (REVIEW-21); positive ones supplied by a caller still cannot support it.
    assert strategy_statistics(returns, 252)["bootstrap"]["status"] == "invalid_input"
    stats = _stats()
    assert metrics["performance"]["sharpe"]["status"] == "invalid_input"
    verdict = portfolio_verdict(
        ValidationConfig(stress_scenarios=[]), returns, metrics, stats, None
    )
    assert verdict["status"] == "rejected"
    assert any(reason.startswith("solvency: fail") for reason in verdict["reasons"])


def test_known_insolvency_is_rejected_even_with_too_few_returns():
    returns = pd.Series([0.1, -1.0], index=pd.bdate_range("2020-01-01", periods=2))
    verdict = portfolio_verdict(ValidationConfig(), returns, {}, {}, None)
    assert verdict["status"] == "rejected"
    assert any(reason.startswith("solvency: fail") for reason in verdict["reasons"])


def test_saved_insolvency_metric_overrides_apparently_valid_returns():
    metrics = {
        "performance": {
            **METRICS["performance"],
            "insolvency": {"value": "2020-06-01", "status": "ok"},
        }
    }
    assert _verdict(metrics=metrics)["status"] == "rejected"


@pytest.mark.parametrize(
    "sharpe",
    [
        None,
        {"value": 1.0, "status": "invalid_input", "reason": "invalid_net_returns"},
        {"value": None, "status": "undefined", "reason": "zero_dispersion"},
        {"value": float("inf"), "status": "ok"},
        {"value": True, "status": "ok"},
    ],
)
def test_invalid_or_missing_base_sharpe_cannot_be_supported(sharpe):
    verdict = _verdict(
        rules=ValidationConfig(stress_scenarios=[]), metrics={"performance": {"sharpe": sharpe}}
    )
    assert verdict["status"] == "inconclusive"
    assert any(reason.startswith("net_sharpe_validity: undefined") for reason in verdict["reasons"])


def test_missing_and_non_finite_returns_cannot_establish_solvency():
    for returns in (RETURNS.iloc[:0], RETURNS.copy()):
        if len(returns):
            returns.iloc[-1] = float("inf")
        verdict = _verdict(returns=returns)
        assert verdict["status"] != "supported"
        assert any(reason.startswith("solvency: undefined") for reason in verdict["reasons"])


def test_factor_section_copies_evidence_or_reports_its_absence():
    assert factor_section({"factor_id": "f"}) == {
        "status": "not_confirmed",
        "factor_id": "f",
        "reason": "the signals carry no factor confirmation evidence",
    }
    evidence = {"status": "rejected", "factor_id": "f"}
    assert factor_section({"factor_id": "f", "factor_evidence": evidence}) == evidence


@pytest.mark.parametrize(
    "validation",
    [
        {"min_sessions": 10},
        {"min_deflated_sharpe": 1.5},
        {"stress_scenarios": "costs_x2"},
        {"stress_scenarios": ["delay_1", "delay_1"]},
        {"benchmark": "spy"},
        {"unknown": 1},
    ],
)
def test_invalid_validation_rules_are_rejected(validation):
    with pytest.raises(ValueError):
        BacktestConfig.from_dict({"validation": validation})


def _evidence():
    return {
        "evidence_version": 2,
        "factor_id": "rev5",
        "horizon_days": 1,
        "experiment_id": "e_1",
        "source": "confirm",
        "confirmation_use": "exploratory",
        "test_outcome": "confirmation_passed",
        "status": "exploratory",
        "family_size": 1,
        "confirmation_window": {"start": "2020-06-01", "end": "2020-12-31"},
        "statistics": {
            "confirm_mean_rank_ic": 0.05,
            "confirm_t": 4.0,
            "p_one_sided": 3e-5,
            "p_holm": 3e-5,
            "n_dates": 150,
        },
    }


def test_cli_reports_factor_and_portfolio_verdicts_separately(
    tmp_path, market, reversal_signals, capsys
):
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    metadata = {"factor_id": "rev5", "horizon_days": 1, "factor_evidence": _evidence()}
    publish_signals(reversal_signals, tmp_path / "s", dataset_id="s", metadata=metadata)
    base = ["run", "--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]
    assert main([*base, "--out", str(tmp_path / "run")]) == 0
    printed = json.loads(capsys.readouterr().out)
    verdict = json.loads((tmp_path / "run" / "verdict.json").read_text())
    assert verdict["verdict_version"] == 2
    assert verdict["factor"] == _evidence()
    assert printed["factor_status"] == "exploratory"
    assert printed["portfolio_status"] == verdict["portfolio"]["status"]
    assert verdict["portfolio"]["status"] in ("supported", "rejected", "inconclusive")
    saved = json.loads((tmp_path / "run" / "config.json").read_text())
    assert saved["validation"]["stress_scenarios"] == ["costs_x2", "delay_1"]
    report = (tmp_path / "run" / "report.md").read_text()
    factor_part, portfolio_part = report.split("## Portfolio validation")
    assert "## Factor confirmation" in factor_part and "**exploratory**" in factor_part
    assert "e_1 (confirm)" in factor_part and "2020-06-01 to 2020-12-31" in factor_part
    assert f"**{verdict['portfolio']['status']}**" in portfolio_part
    assert "| stress:delay_1 |" in portfolio_part

    # Without scenarios, the required stress checks are not run: never supported.
    assert main([*base, "--no-scenarios", "--out", str(tmp_path / "quick")]) == 0
    quick = json.loads((tmp_path / "quick" / "verdict.json").read_text())["portfolio"]
    assert quick["status"] != "supported"
    assert any(r.startswith("stress:costs_x2: not_run") for r in quick["reasons"])

    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"validation": {"stress_scenarios": ["costs_x9"]}}))
    with pytest.raises(SystemExit, match="unknown scenarios"):
        main([*base, "--config", str(cfg), "--out", str(tmp_path / "x")])
    cfg.write_text(json.dumps({"validation": {"benchmark": "external"}}))
    with pytest.raises(SystemExit, match="needs --benchmark"):
        main([*base, "--config", str(cfg), "--out", str(tmp_path / "x")])
    assert not (tmp_path / "x").exists()


def test_cli_rejects_insolvent_portfolio_without_sharpe_statistics(tmp_path, capsys):
    dates = pd.bdate_range("2020-01-01", periods=400)
    closes = 10 * np.cumprod(np.full(len(dates), 1.04))
    opens = np.r_[10.0, closes[:-1]]
    market = pd.DataFrame(
        {
            "date": dates,
            "instrument": "A",
            "open": opens,
            "close": closes,
            "high": closes,
            "low": opens,
            "volume": 1e15,
        }
    )
    signals = pd.DataFrame({"decision_date": dates, "instrument": "A", "score": 1.0})
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        signals, tmp_path / "s", dataset_id="s", metadata={"factor_id": "fixed", "horizon_days": 1}
    )
    cfg = {
        "initial_capital": 1000.0,
        "strategy": {
            "long_fraction": 1.0,
            "short_fraction": 0.0,
            "gross_leverage": 1.1,
            "rebalance_every": 1,
            "min_names": 1,
        },
        "execution": {"max_participation": 1.0, "min_price": 0.0},
        "costs": {
            "commission_bps": 0,
            "half_spread_bps": 0,
            "impact_coef": 0,
            "borrow_bps_annual": 0,
            "adv_window": 1,
            "vol_window": 2,
        },
        "validation": {"stress_scenarios": []},
    }
    (tmp_path / "cfg.json").write_text(json.dumps(cfg))
    (tmp_path / "events.json").write_text(
        json.dumps(
            [
                {"date": str(dates[-1].date()), "instrument": "A", "settlement_price": 0.0},
            ]
        )
    )
    out = tmp_path / "run"
    assert (
        main(
            [
                "run",
                "--data",
                str(tmp_path / "m"),
                "--signals",
                str(tmp_path / "s"),
                "--config",
                str(tmp_path / "cfg.json"),
                "--delistings",
                str(tmp_path / "events.json"),
                "--no-scenarios",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["portfolio_status"] == "rejected"
    stats = json.loads((out / "statistics.json").read_text())
    assert stats["bootstrap"]["status"] == "invalid_input"
    assert stats["deflated_sharpe"]["reason"] == "insolvent_wealth_path"
    perf = json.loads((out / "metrics.json").read_text())["performance"]
    assert perf["sharpe"]["reason"] == "insolvent_wealth_path"
    verdict = json.loads((out / "verdict.json").read_text())["portfolio"]
    assert verdict["status"] == "rejected"
    assert any(reason.startswith("solvency: fail") for reason in verdict["reasons"])
    report = (out / "report.md").read_text()
    assert "Status: **rejected**" in report and "| solvency | fail |" in report


def test_cli_rejects_a_book_that_opens_insolvent_and_recovers_by_the_close(tmp_path, capsys):
    """BH-2026-11-02-2 through the CLI and the default QuantileStrategy: long A (score 2) and
    short B (score 1) at half of 1000 each, 50 and 25 shares. B opens at 80 on session 30,
    so equity at that open is 1000 + 50 * 10 - 25 * 80 = -500, and closes at 320. Orders
    sized on -500 would invert both legs, and that book closes at +250, so the close check
    saw nothing and verdict.json reported solvency `pass`."""
    dates = pd.bdate_range("2024-01-01", periods=40)
    event = 30
    rows = []
    for k, d in enumerate(dates):
        rows.append([d, "A", 10.0, 10.0, 10.0, 10.0, 1e9])
        b_open = 20.0 if k < event else 80.0 if k == event else 320.0
        b_close = 20.0 if k < event else 320.0
        rows.append([d, "B", b_open, max(b_open, b_close), min(b_open, b_close), b_close, 1e9])
    market = pd.DataFrame(
        rows, columns=["date", "instrument", "open", "high", "low", "close", "volume"]
    )
    signals = pd.DataFrame(
        [[d, name, score] for d in dates for name, score in (("A", 2.0), ("B", 1.0))],
        columns=["decision_date", "instrument", "score"],
    )
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        signals, tmp_path / "s", dataset_id="s", metadata={"factor_id": "fixed", "horizon_days": 1}
    )
    cfg = {
        "initial_capital": 1000.0,
        "strategy": {
            "long_fraction": 0.5,
            "short_fraction": 0.5,
            "gross_leverage": 1.0,
            "rebalance_every": 1,
            "min_names": 2,
        },
        "execution": {"max_participation": 1.0, "min_price": 0.0},
        "costs": {
            "commission_bps": 0,
            "half_spread_bps": 0,
            "impact_coef": 0,
            "borrow_bps_annual": 0,
            "adv_window": 1,
            "vol_window": 2,
        },
        "validation": {"stress_scenarios": []},
    }
    (tmp_path / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "run"
    args = ["run", "--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]
    args += ["--config", str(tmp_path / "cfg.json"), "--no-scenarios", "--out", str(out)]
    assert main(args) == 0
    capsys.readouterr()
    verdict = json.loads((out / "verdict.json").read_text(encoding="utf-8"))["portfolio"]
    solvency = next(check for check in verdict["checks"] if check["name"] == "solvency")
    assert solvency["status"] == "fail", solvency
    assert verdict["status"] == "rejected"
    perf = json.loads((out / "metrics.json").read_text(encoding="utf-8"))["performance"]
    assert perf["insolvency"]["value"] == str(dates[event].date())


def test_cli_refuses_fewer_trials_than_the_search_family(tmp_path, market, reversal_signals):
    """`--n-trials` cannot undercut the candidates a search tried (K8)."""
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    start = str(reversal_signals["decision_date"].min().date())
    evidence = {
        **_evidence(),
        "source": "search",
        "confirmation_use": "confirmatory",
        "status": "confirmation_passed",
        "family_size": 3,
        "confirmation_window": {"start": start, "end": "2030-12-31"},
    }
    metadata = {"factor_id": "rev5", "horizon_days": 1, "n_trials": 40, "factor_evidence": evidence}
    publish_signals(reversal_signals, tmp_path / "s", dataset_id="s", metadata=metadata)
    base = ["run", "--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]
    with pytest.raises(SystemExit, match="below the 40 candidates"):
        main([*base, "--n-trials", "39", "--out", str(tmp_path / "x")])
    assert not (tmp_path / "x").exists()
    assert main([*base, "--n-trials", "40", "--no-scenarios", "--out", str(tmp_path / "ok")]) == 0


def test_insolvent_stress_scenario_fails_and_names_its_insolvency():
    """K16: losing all capital under a stress is a failed check with its date, not undefined."""
    scenarios = SCENARIOS.assign(
        sharpe=[1.0, 0.5, float("nan")],
        sharpe_reason=[None, None, "insolvent_wealth_path"],
        insolvency=[None, None, "2023-10-16"],
    )
    verdict = _verdict(scenarios=scenarios)
    check = next(c for c in verdict["checks"] if c["name"] == "stress:delay_1")
    assert check["status"] == "fail"
    assert "insolvent 2023-10-16" in check["detail"]
    assert verdict["status"] == "inconclusive"
    assert any("insolvent 2023-10-16" in r for r in verdict["reasons"])


def test_undefined_stress_sharpe_keeps_the_scenario_reason():
    scenarios = SCENARIOS.assign(
        sharpe=[1.0, float("nan"), 0.3], sharpe_reason=[None, "zero_volatility", None]
    )
    check = next(
        c for c in _verdict(scenarios=scenarios)["checks"] if c["name"] == "stress:costs_x2"
    )
    assert check["status"] == "undefined" and "zero_volatility" in check["detail"]


@pytest.mark.parametrize("benchmark", ["universe", "external"])
def test_benchmark_rule_with_too_few_aligned_returns_keeps_its_reason(benchmark):
    """K19: a benchmark section with too few aligned returns is undefined, with its reason."""
    from invest_evaluation.metrics import benchmark_metrics

    section = {
        k: m.to_dict() for k, m in benchmark_metrics(RETURNS, RETURNS.iloc[:10] * 0.5, 252).items()
    }
    key = "benchmark" if benchmark == "universe" else "external_benchmark"
    verdict = _verdict(ValidationConfig(benchmark=benchmark), metrics={**METRICS, key: section})
    check = next(c for c in verdict["checks"] if c["name"] == f"benchmark:{benchmark}")
    assert check["status"] == "undefined"
    assert "fewer_than_20_aligned_returns" in check["detail"]
    assert verdict["status"] == "inconclusive"


def test_stress_scenario_table_records_insolvency(tmp_path):
    """K16 end to end: the scenario row carries the insolvency date and the Sharpe reason."""
    from invest_evaluation.robustness import run_scenarios

    n_days, names = 320, [f"S{i}" for i in range(10)]
    dates = pd.bdate_range("2023-01-02", periods=n_days)
    rng = np.random.default_rng(0)
    rows, sig = [], []
    jump = 200  # S0 closes at 4x on session `jump` and opens there from `jump + 1` on
    for name in names:
        px = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n_days)))
        open_, close = px.copy(), px.copy()
        if name == "S0":
            close[jump:] *= 4
            open_[jump + 1 :] *= 4
        for t, d in enumerate(dates):
            hi, lo = max(open_[t], close[t]), min(open_[t], close[t])
            rows.append((d, name, open_[t], hi, lo, close[t], 1e6))
    bars = pd.DataFrame(
        rows, columns=["date", "instrument", "open", "high", "low", "close", "volume"]
    )
    for t, d in enumerate(dates[30:], start=30):
        for j, name in enumerate(names):
            # S0 scores lowest (shorted) until the decision before the jump, then highest.
            score = (-1.0 if t < jump - 1 else 100.0) if name == "S0" else float(j)
            sig.append((d, name, score))
    signals = pd.DataFrame(sig, columns=["decision_date", "instrument", "score"])
    from invest_evaluation.config import ExecutionConfig, StrategyConfig

    cfg = BacktestConfig(
        execution=ExecutionConfig(min_price=0.0),
        strategy=StrategyConfig(
            long_fraction=0.1, short_fraction=0.1, rebalance_every=1, min_names=10
        ),
    )
    table = run_scenarios(bars, signals, cfg, scenarios={"base": {}, "delay_1": {"delay": 1}})
    base, delayed = table.set_index("scenario").loc[["base", "delay_1"]].to_dict("records")
    assert pd.isna(base["insolvency"]) and pd.isna(base["sharpe_reason"])
    assert isinstance(delayed["insolvency"], str) and np.isnan(delayed["sharpe"])
    assert delayed["sharpe_reason"] == "insolvent_wealth_path"
