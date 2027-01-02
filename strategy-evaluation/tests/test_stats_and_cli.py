# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license

import json
import math
import sys
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from invest_data.schemas import publish_market_bars, publish_signals
from invest_data.sources import SYNTHETIC_METADATA
from invest_evaluation.cli import main
from invest_evaluation.stats import (
    bootstrap_ci,
    deflated_sharpe,
    expected_max_sharpe,
    newey_west_mean,
    probabilistic_sharpe,
    stationary_bootstrap_indices,
)


def test_stationary_bootstrap_indices_are_reproducible_blocks():
    a = stationary_bootstrap_indices(100, 10.0, 50, np.random.default_rng(1))
    b = stationary_bootstrap_indices(100, 10.0, 50, np.random.default_rng(1))
    assert np.array_equal(a, b) and a.shape == (50, 100)
    continued = (np.diff(a, axis=1) % 100 == 1).mean()
    assert 0.85 < continued < 0.95  # restart probability 1/10


def test_bootstrap_ci_covers_point_estimate():
    r = pd.Series(np.random.default_rng(0).normal(0.001, 0.01, 500))
    ci = bootstrap_ci(r, 252, n_boot=500)
    sr = r.mean() / r.std() * math.sqrt(252)
    assert ci["sharpe_ci"][0] < sr < ci["sharpe_ci"][1]
    assert bootstrap_ci(r[:20], 252)["status"] == "insufficient_data"


def test_bootstrap_and_psr_need_their_documented_minimum_returns() -> None:
    """strategy-evaluation/README.md: the bootstrap needs 60 returns and PSR/DSR 30, the
    numbers `report.md` names (`MIN_BOOTSTRAP_RETURNS`, `MIN_PSR_RETURNS`)."""
    r = pd.Series(np.random.default_rng(5).normal(0.001, 0.01, 60))
    assert bootstrap_ci(r.iloc[:59], 252, n_boot=50)["status"] == "insufficient_data"
    assert bootstrap_ci(r, 252, n_boot=50)["status"] == "ok"
    assert probabilistic_sharpe(r.iloc[:29])["status"] == "insufficient_data"
    assert probabilistic_sharpe(r.iloc[:30])["status"] == "ok"


def test_probabilistic_and_deflated_sharpe():
    r = pd.Series(np.random.default_rng(3).normal(0.0008, 0.01, 750))
    psr = probabilistic_sharpe(r)
    x = r.to_numpy()
    sr = x.mean() / x.std(ddof=1)
    m = x - x.mean()
    g3 = np.mean(m**3) / np.mean(m**2) ** 1.5
    g4 = np.mean(m**4) / np.mean(m**2) ** 2
    z = sr * math.sqrt(len(x) - 1) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr**2)
    assert psr["psr"] == pytest.approx(NormalDist().cdf(z))
    assert expected_max_sharpe(1000, 0.01) > expected_max_sharpe(10, 0.01) > 0
    assert deflated_sharpe(r, 1000)["dsr"] < deflated_sharpe(r, 10)["dsr"] < psr["psr"]


def test_newey_west_mean():
    x = np.random.default_rng(0).normal(0, 1, 200)
    out = newey_west_mean(x, lags=0)
    assert out["se"] == pytest.approx(x.std(ddof=0) / math.sqrt(200))
    assert newey_west_mean(x[:10])["status"] == "insufficient_data"


def test_cli_run_writes_complete_report(tmp_path, market, reversal_signals, capsys):
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1, "n_trials": 37},
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"strategy": {"rebalance_every": 5}, "costs": {"impact_coef": 0.3}}))
    assert (
        main(
            [
                "run",
                "--data",
                str(tmp_path / "m"),
                "--signals",
                str(tmp_path / "s"),
                "--config",
                str(cfg),
                "--out",
                str(tmp_path / "run"),
                "--n-trials",
                "20",
            ]
        )
        == 0
    )
    run = tmp_path / "run"
    for rel in (
        "metrics.json",
        "statistics.json",
        "config.json",
        "manifest.json",
        "report.md",
        "tables/daily.csv",
        "tables/trades.csv",
        "tables/episodes.csv",
        "tables/scenarios.csv",
        "figures/equity_drawdown.png",
        "figures/diagnostics.png",
        "figures/scenarios.png",
    ):
        assert (run / rel).exists(), rel
    metrics = json.loads((run / "metrics.json").read_text())
    assert metrics["performance"]["sharpe"]["status"] == "ok"
    assert json.loads((run / "config.json").read_text())["costs"]["impact_coef"] == 0.3
    assert "Deflated Sharpe" in (run / "report.md").read_text()
    assert "Sharpe 95% stationary-bootstrap CI: [" in (run / "report.md").read_text()
    assert json.loads((run / "manifest.json").read_text())["n_trials"] == 20
    assert json.loads((run / "statistics.json").read_text())["deflated_sharpe"]["n_trials"] == 20
    with pytest.raises(SystemExit, match="not an empty directory"):
        main(
            [
                "run",
                "--data",
                str(tmp_path / "m"),
                "--signals",
                str(tmp_path / "s"),
                "--out",
                str(run),
                "--no-scenarios",
            ]
        )
    capsys.readouterr()


def test_sharpe_statistics_use_the_configured_excess_return_basis():
    from invest_evaluation.metrics import period_rate, return_metrics
    from invest_evaluation.stats import strategy_statistics

    annual = 0.10
    rf = period_rate(annual, 252)
    returns = pd.Series(rf + np.random.default_rng(0).normal(0, 0.0001, 252))
    stats = strategy_statistics(returns, 252, risk_free_annual=annual)
    metric = return_metrics(returns, v0=1000, annualization=252, risk_free_annual=annual)
    low, high = stats["bootstrap"]["sharpe_ci"]
    assert low < metric["sharpe"].value < high
    expected_psr = probabilistic_sharpe(returns - rf)
    assert stats["probabilistic_sharpe_vs_zero"] == expected_psr
    assert stats["deflated_sharpe"] == deflated_sharpe(returns - rf, 1)
    assert stats["sharpe_basis"] == "excess_returns"
    assert stats["risk_free_annual"] == annual


def test_flat_bootstrap_is_explicitly_undefined():
    with np.errstate(all="raise"):
        out = bootstrap_ci(pd.Series(np.zeros(65)), 252)
    assert out["status"] == "undefined"
    assert out["reason"] == "zero_excess_return_dispersion"
    assert out["sharpe_ci"] is None and out["share_sharpe_le_0"] is None
    assert out["valid_sharpe_replications"] == 0
    assert out["annual_mean_ci"] == [0.0, 0.0]


def test_cli_saves_flat_portfolio_and_undefined_statistics(tmp_path):
    dates = pd.bdate_range("2024-01-01", periods=65)
    bars = pd.DataFrame(
        [(d, "A", 10.0, 10.0, 10.0, 10.0, 1e9, 10.0) for d in dates],
        columns=["date", "instrument", "open", "high", "low", "close", "volume", "close_as_traded"],
    )
    signals = pd.DataFrame({"decision_date": [dates[0]], "instrument": ["A"], "score": [1.0]})
    publish_market_bars(bars, tmp_path / "data", dataset_id="flat", metadata=SYNTHETIC_METADATA)
    publish_signals(
        signals,
        tmp_path / "signals",
        dataset_id="s",
        metadata={"factor_id": "constant", "horizon_days": 1},
    )
    assert (
        main(
            [
                "run",
                "--data",
                str(tmp_path / "data"),
                "--signals",
                str(tmp_path / "signals"),
                "--out",
                str(tmp_path / "run"),
                "--no-scenarios",
            ]
        )
        == 0
    )
    stats = json.loads((tmp_path / "run" / "statistics.json").read_text())
    assert stats["bootstrap"]["status"] == "undefined"
    lines = (tmp_path / "run" / "report.md").read_text().splitlines()
    # README: report.md prints both lines for every status, with the reason.
    assert "Sharpe stationary-bootstrap CI: n/a (zero_excess_return_dispersion)" in lines
    assert "Deflated Sharpe ratio (n_trials=1): n/a (zero_dispersion)" in lines
    verdict = json.loads((tmp_path / "run" / "verdict.json").read_text())
    assert verdict["portfolio"]["status"] == "insufficient_data"
    assert verdict["factor"]["status"] == "not_confirmed"


@pytest.mark.parametrize("settlement_price", [8.0, 0.0])
def test_cli_applies_cash_settlements_to_base_and_stress_runs(tmp_path, settlement_price):
    dates = pd.bdate_range("2024-01-01", periods=65)
    bars = pd.DataFrame(
        [(d, "A", 10.0, 10.0, 10.0, 10.0, 1e9, 10.0) for d in dates],
        columns=["date", "instrument", "open", "high", "low", "close", "volume", "close_as_traded"],
    )
    signals = pd.DataFrame({"decision_date": dates, "instrument": "A", "score": 1.0})
    publish_market_bars(bars, tmp_path / "data", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        signals,
        tmp_path / "signals",
        dataset_id="s",
        metadata={"factor_id": "constant", "horizon_days": 1},
    )
    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps(
            {
                "initial_capital": 1000,
                "strategy": {"long_fraction": 1, "short_fraction": 0, "min_names": 1},
                "costs": {
                    "adv_window": 1,
                    "vol_window": 2,
                    "commission_bps": 0,
                    "half_spread_bps": 0,
                    "impact_coef": 0,
                },
            }
        )
    )
    events = [
        {
            "date": dates[40].date().isoformat(),
            "instrument": "A",
            "settlement_price": settlement_price,
        }
    ]
    event_file = tmp_path / "events.json"
    event_file.write_text(json.dumps(events))
    assert (
        main(
            [
                "run",
                "--data",
                str(tmp_path / "data"),
                "--signals",
                str(tmp_path / "signals"),
                "--config",
                str(cfg),
                "--delistings",
                str(event_file),
                "--out",
                str(tmp_path / "run"),
            ]
        )
        == 0
    )
    run = tmp_path / "run"
    trades = pd.read_csv(run / "tables" / "trades.csv")
    settlement = trades[trades["reason"] == "delisted_liquidation"]
    assert len(settlement) == 1 and settlement.iloc[0]["price"] == settlement_price
    daily = pd.read_csv(run / "tables" / "daily.csv")
    assert (daily["n_long"].iloc[40:] == 0).all()
    assert daily["equity"].iloc[40:].nunique() == 1
    assert json.loads((run / "manifest.json").read_text())["delisting_settlements"] == events
    scenarios = pd.read_csv(run / "tables" / "scenarios.csv")
    if settlement_price == 0:
        metrics = json.loads((run / "metrics.json").read_text())["performance"]
        assert metrics["total_return"]["value"] == pytest.approx(-1.0)
        assert metrics["max_drawdown"]["value"] >= 1.0 - 1e-12
        assert metrics["cagr"]["status"] == "invalid_input"
        assert scenarios["cagr"].isna().all()
        assert (scenarios["max_drawdown"] >= 1.0 - 1e-12).all()
        assert "insolvent_wealth_path" in (run / "report.md").read_text()
    else:
        assert (scenarios["cagr"] < 0).all()  # every scenario uses the loss-making settlement


def test_cli_reports_external_benchmark_next_to_equal_weight(
    tmp_path, market, reversal_signals, monkeypatch
):
    from matplotlib.axes import Axes

    curves = []
    original_plot = Axes.plot

    def plot(ax, *args, **kwargs):
        if kwargs.get("label") == "external benchmark":
            curves.append(args[0])
        return original_plot(ax, *args, **kwargs)

    monkeypatch.setattr(Axes, "plot", plot)
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    # A benchmark bundle that starts late: sessions before it have no benchmark return.
    spy = market[market["instrument"] == "SYN003"]
    gap = spy["date"].iloc[100]
    following = spy["date"].iloc[101]
    spy = spy[spy["date"] >= spy["date"].iloc[40]].assign(instrument="SPY")
    spy = spy[spy["date"] != gap]
    publish_market_bars(spy, tmp_path / "b", dataset_id="spy", metadata=SYNTHETIC_METADATA)
    base = [
        "run",
        "--data",
        str(tmp_path / "m"),
        "--signals",
        str(tmp_path / "s"),
        "--no-scenarios",
    ]
    assert main([*base, "--out", str(tmp_path / "run"), "--benchmark", str(tmp_path / "b")]) == 0

    metrics = json.loads((tmp_path / "run" / "metrics.json").read_text())
    ext, ew = metrics["external_benchmark"], metrics["benchmark"]
    assert ext["benchmark_total_return"]["extra"]["benchmark"] == "SPY close-to-close (spy)"
    assert ew["benchmark_total_return"]["extra"]["benchmark"].startswith("universe_equal_weight")
    closes = spy.set_index("date")["close"]
    daily = pd.read_csv(tmp_path / "run" / "tables" / "daily.csv", index_col=0, parse_dates=True)
    expected = closes.reindex(sorted(market["date"].unique())).pct_change(fill_method=None)
    aligned = expected.reindex(daily.index).dropna()
    assert ext["benchmark_total_return"]["extra"]["aligned_sessions"] == len(aligned)
    assert ext["benchmark_total_return"]["value"] == pytest.approx(np.prod(1 + aligned) - 1)
    assert daily["external_benchmark_return"].notna().sum() == len(aligned)
    assert daily.loc[[gap, following], "external_benchmark_return"].isna().all()
    assert curves[0].index[0] == aligned.index[0]  # no invented flat leading history
    assert curves[0].loc[gap:].isna().all()  # no growth path across unknown returns
    assert ext["beta"]["status"] == "ok"
    manifest = json.loads((tmp_path / "run" / "manifest.json").read_text())
    assert manifest["external_benchmark"]["instrument"] == "SPY"
    assert manifest["external_benchmark"]["metadata"] == SYNTHETIC_METADATA
    assert manifest["market_dataset"]["metadata"] == SYNTHETIC_METADATA
    assert "## External Benchmark" in (tmp_path / "run" / "report.md").read_text()
    report = (tmp_path / "run" / "report.md").read_text()
    external_report = report.split("## External Benchmark", 1)[1]
    assert "SPY close-to-close (spy)" in external_report
    assert (
        f"Aligned daily returns: {len(aligned)} of {len(daily)} evaluation sessions"
        in external_report
    )
    no_bench = tmp_path / "plain"
    assert main([*base, "--out", str(no_bench)]) == 0
    assert "external_benchmark" not in json.loads((no_bench / "metrics.json").read_text())
    assert "External Benchmark" not in (no_bench / "report.md").read_text()

    with pytest.raises(SystemExit, match="name one"):
        main([*base, "--out", str(tmp_path / "x"), "--benchmark", str(tmp_path / "m")])
    pick = ["--benchmark", str(tmp_path / "m"), "--benchmark-instrument", "SYN001"]
    assert main([*base, "--out", str(tmp_path / "y"), *pick]) == 0
    with pytest.raises(SystemExit, match="not in bundle"):
        main(
            [
                *base,
                "--out",
                str(tmp_path / "z"),
                "--benchmark",
                str(tmp_path / "b"),
                "--benchmark-instrument",
                "QQQ",
            ]
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("currency", "EUR"),
        ("price_adjustment", "unadjusted"),
        ("frequency", "1h"),
        ("calendar", "XAMS"),
        ("timezone", "Europe/Amsterdam"),
        ("timezone", None),
    ],
)
def test_cli_rejects_incomparable_benchmark_before_publication(
    tmp_path, market, reversal_signals, field, value
):
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    benchmark = market[market["instrument"] == "SYN003"].assign(instrument="SPY")
    publish_market_bars(
        benchmark, tmp_path / "b", dataset_id="b", metadata={**SYNTHETIC_METADATA, field: value}
    )
    out = tmp_path / "run"
    with pytest.raises(SystemExit, match=f"benchmark {field} mismatch"):
        main(
            [
                "run",
                "--data",
                str(tmp_path / "m"),
                "--signals",
                str(tmp_path / "s"),
                "--benchmark",
                str(tmp_path / "b"),
                "--out",
                str(out),
            ]
        )
    assert not out.exists()


@pytest.mark.parametrize("benchmark_bars", [1, 20])
def test_cli_reports_insufficient_external_benchmark_coverage(
    tmp_path, market, reversal_signals, benchmark_bars
):
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    benchmark = (
        market[market["instrument"] == "SYN003"].tail(benchmark_bars).assign(instrument="SPY")
    )
    publish_market_bars(benchmark, tmp_path / "b", dataset_id="spy", metadata=SYNTHETIC_METADATA)
    out = tmp_path / "run"
    assert (
        main(
            [
                "run",
                "--data",
                str(tmp_path / "m"),
                "--signals",
                str(tmp_path / "s"),
                "--benchmark",
                str(tmp_path / "b"),
                "--out",
                str(out),
                "--no-scenarios",
            ]
        )
        == 0
    )
    daily = pd.read_csv(out / "tables" / "daily.csv")
    aligned = benchmark_bars - 1
    assert daily["external_benchmark_return"].notna().sum() == aligned
    metric = json.loads((out / "metrics.json").read_text())["external_benchmark"]["benchmark"]
    assert metric["status"] == "insufficient_data"
    assert metric["extra"]["aligned_sessions"] == aligned
    assert metric["extra"]["evaluation_sessions"] == len(daily)
    report = (out / "report.md").read_text().split("## External Benchmark", 1)[1]
    assert "SPY close-to-close (spy)" in report
    assert f"Aligned daily returns: {aligned} of {len(daily)} evaluation sessions" in report
    assert "n/a (fewer_than_20_aligned_returns)" in report


def _git(repo, *args):
    import subprocess

    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


def test_code_revision_comes_from_the_code_checkout_not_the_working_directory(
    tmp_path, monkeypatch
):
    from invest_evaluation.cli import code_revision

    code, other = tmp_path / "code", tmp_path / "other"
    for repo in (code, other):
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "module.py").write_text("x = 1\n")
        _git(repo, "add", "module.py")
        _git(repo, "commit", "-q", "-m", "init")
    monkeypatch.chdir(other)  # run from another repository
    assert code_revision(code / "module.py") == (_git(code, "rev-parse", "HEAD"), False)
    (code / "module.py").write_text("x = 2\n")
    assert code_revision(code / "module.py") == (_git(code, "rev-parse", "HEAD"), True)
    (code / "module.py").write_text("x = 1\n")
    assert code_revision(code / "module.py") == (_git(code, "rev-parse", "HEAD"), False)
    # Untracked files count too, whatever status.showUntrackedFiles says: they can hold
    # code the run imported (K15). Files Git ignores do not.
    _git(code, "config", "status.showUntrackedFiles", "no")
    (code / "helper.py").write_text("y = 1\n")
    assert code_revision(code / "module.py") == (_git(code, "rev-parse", "HEAD"), True)
    (code / ".gitignore").write_text("helper.py\n")
    _git(code, "add", ".gitignore")
    _git(code, "commit", "-q", "-m", "ignore the helper")
    assert code_revision(code / "module.py") == (_git(code, "rev-parse", "HEAD"), False)
    # Code Git does not track there (an installed wheel) or outside any checkout: unknown.
    (code / "installed.py").write_text("")
    assert code_revision(code / "installed.py") == (None, None)
    (tmp_path / "loose.py").write_text("")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert code_revision(tmp_path / "loose.py") == (None, None)


@pytest.mark.parametrize("command", ["run", "quantiles"])
@pytest.mark.parametrize(
    ("adjustment", "message"),
    [
        ("unadjusted", "is not supported"),
        ("split_adjusted", "is not supported"),
        ("raw", "is not one of"),  # outside the contract
        (None, "is not one of"),
        (KeyError, r"metadata missing \['price_adjustment'\]"),
    ],
)
def test_cli_refuses_bars_without_total_return_closes(
    tmp_path, market, reversal_signals, command, adjustment, message
):
    """N1: returns from unadjusted closes count a split as a loss, so evaluation refuses them."""
    metadata = {**SYNTHETIC_METADATA, "price_adjustment": "unadjusted"}
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=metadata)
    # Values outside the contract can't be published; older or edited bundles may hold them.
    manifest = json.loads((tmp_path / "m" / "manifest.json").read_text())
    if adjustment is KeyError:
        del manifest["metadata"]["price_adjustment"]
    else:
        manifest["metadata"]["price_adjustment"] = adjustment
    (tmp_path / "m" / "manifest.json").write_text(json.dumps(manifest))
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    args = [command, "--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]
    with pytest.raises(SystemExit, match=message):
        main([*args, "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("command", ["run", "quantiles"])
def test_cli_refuses_min_price_without_as_traded_closes(
    tmp_path, market, reversal_signals, command
):
    """K11: a price level on adjusted closes is look-ahead, so it needs as-traded closes."""
    bars = market.drop(columns="close_as_traded")
    publish_market_bars(bars, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    args = [command, "--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]
    with pytest.raises(SystemExit, match="needs the as-traded close"):
        main([*args, "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()
    # A column with no known value is refused by the backtest, as a clean exit too.
    publish_market_bars(
        market.assign(close_as_traded=float("nan")),
        tmp_path / "n",
        dataset_id="n",
        metadata=SYNTHETIC_METADATA,
    )
    nulls = [command, "--data", str(tmp_path / "n"), "--signals", str(tmp_path / "s")]
    with pytest.raises(
        SystemExit, match="no session in the evaluation window has a positive finite one"
    ):
        main([*nulls, "--out", str(tmp_path / "out")])
    assert not (tmp_path / "out").exists()
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"execution": {"min_price": 0}}))
    extra = ["--no-scenarios"] if command == "run" else ["--min-names-per-bucket", "2"]
    assert main([*args, "--config", str(cfg), *extra, "--out", str(tmp_path / "out")]) == 0


def _published(tmp_path, market, reversal_signals):
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        reversal_signals,
        tmp_path / "s",
        dataset_id="s",
        metadata={"factor_id": "rev5", "horizon_days": 1},
    )
    return ["--data", str(tmp_path / "m"), "--signals", str(tmp_path / "s")]


def test_rolling_sharpe_figure_uses_the_risk_free_rate(
    tmp_path, market, reversal_signals, monkeypatch
):
    """N3: the rolling Sharpe uses the same excess-return basis as the reported Sharpe."""
    from matplotlib.axes import Axes

    plotted = []
    original_plot = Axes.plot

    def plot(ax, *args, **kwargs):
        plotted.append((ax, args))
        return original_plot(ax, *args, **kwargs)

    monkeypatch.setattr(Axes, "plot", plot)
    inputs = _published(tmp_path, market, reversal_signals)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"risk_free_annual": 0.2}))
    run = tmp_path / "run"
    assert main(["run", *inputs, "--config", str(cfg), "--no-scenarios", "--out", str(run)]) == 0
    rolling = [args[0] for ax, args in plotted if ax.get_title().startswith("Rolling")]
    assert len(rolling) == 1
    r = pd.read_csv(run / "tables" / "daily.csv", index_col=0, parse_dates=True)["return"]
    roll = (r - (1.2 ** (1 / 252) - 1)).rolling(126, min_periods=63)
    expected = roll.mean() / roll.std() * math.sqrt(252)
    pd.testing.assert_series_equal(rolling[0], expected, check_names=False)
    assert rolling[0].dropna().iloc[-1] < (r.rolling(126).mean() / r.rolling(126).std()).iloc[
        -1
    ] * math.sqrt(252)


def test_scenario_figure_draws_no_bar_for_an_undefined_sharpe(tmp_path, monkeypatch):
    """K16: an insolvent scenario has no Sharpe; it is labelled, never drawn as 0."""
    from matplotlib.axes import Axes

    from invest_evaluation.reporting import render

    calls = []
    for method in ("barh", "text"):
        original = getattr(Axes, method)

        def spy(ax, *args, _original=original, _method=method, **kwargs):
            calls.append((_method, args))
            return _original(ax, *args, **kwargs)

        monkeypatch.setattr(Axes, method, spy)
    root = tmp_path / "run"
    (root / "tables").mkdir(parents=True)
    (root / "figures").mkdir()
    idx = pd.bdate_range("2024-01-01", periods=80)
    columns = ["equity", "equity_before_costs", "return", "benchmark_return"]
    costs = ["commission_cost", "spread_cost", "impact_cost", "borrow_cost"]
    daily = pd.DataFrame(
        0.0, index=idx, columns=columns + costs + ["gross_exposure", "net_exposure"]
    )
    daily["equity"] = daily["equity_before_costs"] = 100.0
    daily["return"] = np.random.default_rng(0).normal(0, 0.01, len(idx))
    daily.to_csv(root / "tables" / "daily.csv")
    pd.DataFrame(
        {
            "scenario": ["base", "delay_1"],
            "sharpe": [0.8, None],
            "sharpe_reason": [None, "insolvent_wealth_path"],
            "insolvency": [None, "2024-03-01"],
        }
    ).to_csv(root / "tables" / "scenarios.csv", index=False)
    (root / "config.json").write_text(
        json.dumps({"initial_capital": 100.0, "annualization": 252, "risk_free_annual": 0.0})
    )
    monkeypatch.setattr("invest_evaluation.reporting._write_summary", lambda root: None)
    render(root)
    widths = [np.asarray(args[1], dtype=float) for method, args in calls if method == "barh"]
    assert len(widths) == 1 and widths[0][0] == 0.8 and np.isnan(widths[0][1])
    texts = [str(args[2]) for method, args in calls if method == "text"]
    assert any("insolvent 2024-03-01" in t for t in texts)


@pytest.mark.parametrize("command", ["run", "quantiles"])
@pytest.mark.parametrize("used", ["file", "non_empty"])
def test_cli_refuses_a_used_out_before_any_backtest(
    tmp_path, market, reversal_signals, monkeypatch, command, used
):
    """K10: a used --out is refused before reading inputs or running backtests."""

    def fail(*args, **kwargs):
        raise AssertionError("backtest ran before --out was checked")

    for name in ("run_backtest", "run_scenarios", "run_quantile_portfolios"):
        monkeypatch.setattr(f"invest_evaluation.cli.{name}", fail)
    inputs = _published(tmp_path, market, reversal_signals)
    out = tmp_path / "out"
    if used == "file":
        out.write_text("x")
    else:
        out.mkdir()
        (out / "keep.txt").write_text("x")
    with pytest.raises(SystemExit, match="not an empty directory"):
        main([command, *inputs, "--out", str(out)])
    assert (out.read_text() if used == "file" else (out / "keep.txt").read_text()) == "x"


@pytest.mark.parametrize("command", ["run", "quantiles"])
@pytest.mark.parametrize(
    ("option", "write", "message"),
    [
        ("--signals", None, "--signals: missing manifest.json"),
        ("--universe", None, "--universe: missing manifest.json"),
        ("--delistings", "not json", "--delistings: Expecting value"),
        ("--delistings", "{}", "--delistings: delistings JSON must be a list"),
        ("--config", "[1]", "--config: config must be a JSON object"),
        ("--config", None, "--config: .*No such file"),
    ],
)
def test_cli_unreadable_inputs_end_with_a_message(
    tmp_path, market, reversal_signals, command, option, write, message
):
    """Same class as REVIEW-13: an unreadable or invalid input is a clean exit, never a
    traceback, and nothing is written."""
    inputs = _published(tmp_path, market, reversal_signals)
    target = tmp_path / "input"
    if write is not None:
        target.write_text(write)
    if option == "--signals":
        inputs[inputs.index("--signals") + 1] = str(target)
        extra = []
    else:
        extra = [option, str(target)]
    out = tmp_path / "out"
    with pytest.raises(SystemExit, match=message):
        main([command, *inputs, *extra, "--out", str(out)])
    assert not out.exists()


def test_cli_unreadable_benchmark_ends_with_a_message(tmp_path, market, reversal_signals):
    inputs = _published(tmp_path, market, reversal_signals)
    out = tmp_path / "out"
    with pytest.raises(SystemExit, match=r"--benchmark: missing manifest\.json"):
        main(["run", *inputs, "--benchmark", str(tmp_path / "nope"), "--out", str(out)])
    assert not out.exists()


def test_universe_benchmark_path_stops_at_a_missing_session(tmp_path, monkeypatch):
    """K17: like the external benchmark, a gap stops the universe growth path rather than
    compounding through it as 0%; leading missing history is left out."""
    from matplotlib.axes import Axes

    from invest_evaluation.reporting import render

    curves = {}
    original_plot = Axes.plot

    def plot(ax, *args, **kwargs):
        curves[kwargs.get("label")] = args[0]
        return original_plot(ax, *args, **kwargs)

    monkeypatch.setattr(Axes, "plot", plot)
    root = tmp_path / "run"
    (root / "tables").mkdir(parents=True)
    (root / "figures").mkdir()
    idx = pd.bdate_range("2024-01-01", periods=80)
    costs = ["commission_cost", "spread_cost", "impact_cost", "borrow_cost"]
    daily = pd.DataFrame(0.0, index=idx, columns=["return", *costs, "gross_exposure"])
    daily["net_exposure"] = 0.0
    daily["equity"] = daily["equity_before_costs"] = 100.0
    daily["benchmark_return"] = 0.01
    daily.iloc[0, daily.columns.get_loc("benchmark_return")] = np.nan
    daily.iloc[40, daily.columns.get_loc("benchmark_return")] = np.nan
    daily.to_csv(root / "tables" / "daily.csv")
    (root / "config.json").write_text(
        json.dumps({"initial_capital": 100.0, "annualization": 252, "risk_free_annual": 0.0})
    )
    monkeypatch.setattr("invest_evaluation.reporting._write_summary", lambda root: None)
    render(root)
    path = curves["universe EW (gross)"]
    assert path.index[0] == idx[1] and path.iloc[0] == pytest.approx(1.01)
    assert path.loc[: idx[39]].notna().all() and path.loc[idx[40] :].isna().all()


def test_report_shows_why_a_portfolio_check_did_not_pass(tmp_path, market, reversal_signals):
    """K16/K19: the readable report carries each check's detail, not only verdict.json."""
    inputs = _published(tmp_path, market, reversal_signals)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"validation": {"benchmark": "universe", "min_sessions": 60}}))
    run = tmp_path / "run"
    assert main(["run", *inputs, "--config", str(cfg), "--out", str(run)]) == 0
    checks = json.loads((run / "verdict.json").read_text())["portfolio"]["checks"]
    report = (run / "report.md").read_text()
    assert "| check | status | value | threshold | detail |" in report
    for check in checks:
        assert f"| {check['detail']} |" in report


@pytest.mark.parametrize("without_pathconf", [False, True])
def test_cli_refuses_an_out_that_cannot_be_created(
    tmp_path, market, reversal_signals, monkeypatch, without_pathconf
):
    """K10 class: an --out under a file fails before any backtest, not in mkdir after them."""

    def fail(*args, **kwargs):
        raise AssertionError("backtest ran before --out was checked")

    for name in ("run_backtest", "run_scenarios", "run_quantile_portfolios"):
        monkeypatch.setattr(f"invest_evaluation.cli.{name}", fail)
    if without_pathconf:
        monkeypatch.delattr("invest_evaluation.cli.os.pathconf", raising=False)
    inputs = _published(tmp_path, market, reversal_signals)
    (tmp_path / "file").write_text("x", encoding="utf-8")
    outs = ["file/sub", "x" * 300, "ok/" + "x" * 300]
    try:
        # Windows refuses symbolic links without Developer Mode or administrator rights.
        (tmp_path / "dangling").symlink_to(tmp_path / "missing" / "target")
        (tmp_path / "loop").symlink_to(tmp_path / "loop")
        outs += ["dangling", "dangling/sub", "loop"]
    except OSError:
        if sys.platform != "win32":
            raise
    for out in outs:
        for command in ("run", "quantiles"):
            with pytest.raises(SystemExit, match="cannot be created"):
                main([command, *inputs, "--out", str(tmp_path / out)])


def test_benchmark_instrument_without_benchmark_is_refused(tmp_path, market, reversal_signals):
    inputs = _published(tmp_path, market, reversal_signals)
    with pytest.raises(SystemExit, match="--benchmark-instrument needs --benchmark"):
        main(["run", *inputs, "--benchmark-instrument", "SPY", "--out", str(tmp_path / "o")])
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("command", ["run", "quantiles"])
@pytest.mark.parametrize("existing", [False, True])
def test_cli_output_preflight_works_without_unix_pathconf(tmp_path, monkeypatch, command, existing):
    """Windows has no os.pathconf; a valid --out must reach input validation there too."""
    monkeypatch.delattr("invest_evaluation.cli.os.pathconf", raising=False)
    out = tmp_path / "new" / "run"
    if existing:
        out.mkdir(parents=True)
    before = set(tmp_path.rglob("*"))
    with pytest.raises(SystemExit, match=r"--data: missing manifest\.json"):
        main(
            [
                command,
                "--data",
                str(tmp_path / "missing"),
                "--signals",
                "missing",
                "--out",
                str(out),
            ]
        )
    assert set(tmp_path.rglob("*")) == before  # creation probes leave no directories behind


@pytest.mark.parametrize("command", ["run", "quantiles"])
@pytest.mark.parametrize(
    "bad_event",
    [
        None,
        1,
        "bad",
        [],
        {},
        {"date": "2020-01-01", "instrument": ["SYN001"], "settlement_price": 1},
    ],
)
def test_cli_checks_each_delisting_record_before_backtesting(
    tmp_path, market, reversal_signals, monkeypatch, command, bad_event
):
    """A valid JSON list can still contain non-records or non-string identifiers."""
    inputs = _published(tmp_path, market, reversal_signals)
    valid = {
        "date": str(market.iloc[0]["date"].date()),
        "instrument": market.iloc[0]["instrument"],
        "settlement_price": 1.0,
    }
    path = tmp_path / "delistings.json"
    path.write_text(json.dumps([valid, bad_event]))

    def fail(*args, **kwargs):
        raise AssertionError("backtest ran before malformed delistings were refused")

    for name in ("run_backtest", "run_scenarios", "run_quantile_portfolios"):
        monkeypatch.setattr(f"invest_evaluation.cli.{name}", fail)
    out = tmp_path / "out"
    with pytest.raises(SystemExit, match=r"--delistings:.*event 2"):
        main([command, *inputs, "--delistings", str(path), "--out", str(out)])
    assert not out.exists()


def test_statistics_of_an_insolvent_wealth_path_are_invalid():
    """BH-2026-10-15-2: METRICS.md section 6 and README "Insolvency": once wealth reaches zero,
    the Sharpe interval, PSR and DSR carry an invalid-input status, not a plausible value."""
    from invest_evaluation.metrics import return_metrics
    from invest_evaluation.stats import strategy_statistics

    returns = pd.Series(np.r_[np.full(99, 0.04), -1.0])  # wealth 1.04**99 * 0 = 0 at the end
    stats = strategy_statistics(returns, 252, n_trials=3)
    for key in ("bootstrap", "probabilistic_sharpe_vs_zero", "deflated_sharpe"):
        assert stats[key]["status"] == "invalid_input", key
        assert stats[key]["reason"] == "insolvent_wealth_path", key
        assert stats[key]["n"] == 100, key  # saved in statistics.json: every return counts
    assert stats["bootstrap"].get("sharpe_ci") is None
    assert "dsr" not in stats["deflated_sharpe"]
    assert stats["deflated_sharpe"]["n_trials"] == 3
    assert "psr" not in stats["probabilistic_sharpe_vs_zero"]
    # Quantile rows call the bootstrap directly; too few returns do not hide known insolvency.
    assert bootstrap_ci(returns, 252)["status"] == "invalid_input"
    assert bootstrap_ci(returns.iloc[-20:], 252)["reason"] == "insolvent_wealth_path"
    assert bootstrap_ci(pd.Series(np.r_[np.full(80, 0.01), -1.5]), 252)["status"] == (
        "invalid_input"
    )
    # Insolvency beats insufficient_data for PSR and DSR too (README: known insolvency
    # gives `rejected`, even with too few sessions).
    short = strategy_statistics(pd.Series([0.1, -1.0]), 252)
    for key in ("bootstrap", "probabilistic_sharpe_vs_zero", "deflated_sharpe"):
        assert short[key]["status"] == "invalid_input", key
    # Every running product counts: two returns below -1 multiply back to a positive total.
    twice = pd.Series(np.r_[np.full(80, 0.01), -1.5, -1.5])
    assert bootstrap_ci(twice, 252)["status"] == "invalid_input"
    assert strategy_statistics(twice, 252)["deflated_sharpe"]["status"] == "invalid_input"
    # The HAC mean test and autocorrelations describe the observed returns and stay.
    noisy = pd.Series(np.r_[np.random.default_rng(1).normal(0.01, 0.02, 99), -1.0])
    observed = strategy_statistics(noisy, 252)
    assert observed["deflated_sharpe"]["status"] == "invalid_input"
    assert observed["hac_mean_return"]["status"] == "ok"
    assert np.isfinite(observed["return_autocorrelation"]["lag_1"])
    solvent = returns.copy()
    solvent.iloc[-1] = -0.5  # wealth halves but stays positive
    statuses = strategy_statistics(solvent, 252)
    assert statuses["bootstrap"]["status"] == "ok"
    assert statuses["deflated_sharpe"]["status"] == "ok"
    # Solvency is a property of the raw returns, not of the excess returns PSR/DSR use:
    # a -99.999% day leaves wealth positive, though its excess return is below -1.
    near_ruin = pd.Series(
        np.r_[np.full(80, 0.01), -0.99999], index=pd.bdate_range("2020-01-01", periods=81)
    )
    assert return_metrics(near_ruin, v0=1.0, annualization=252)["sharpe"].status == "ok"
    kept = strategy_statistics(near_ruin, 252, risk_free_annual=0.05)
    for key in ("bootstrap", "probabilistic_sharpe_vs_zero", "deflated_sharpe"):
        assert kept[key]["status"] != "invalid_input", key


def _insolvent_run_inputs(tmp_path):
    """A long-only book in A, whose cash settlement at 0 on the last session ends all wealth."""
    dates = pd.bdate_range("2020-01-01", periods=120)
    closes = 10 * np.cumprod(np.full(len(dates), 1.04))
    opens = np.r_[10.0, closes[:-1]]
    market = pd.concat(
        [
            pd.DataFrame(
                {
                    "date": dates,
                    "instrument": name,
                    "open": opens * scale,
                    "close": closes * scale,
                    "high": closes * scale,
                    "low": opens * scale,
                    "volume": 1e15,
                }
            )
            for name, scale in (("A", 1.0), ("B", 0.5))
        ],
        ignore_index=True,
    )
    signals = pd.concat(
        [
            pd.DataFrame({"decision_date": dates, "instrument": name, "score": score})
            for name, score in (("A", 1.0), ("B", 0.0))
        ],
        ignore_index=True,
    )
    cfg = {
        "initial_capital": 1000.0,
        "strategy": {
            "long_fraction": 0.5,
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
    events = [{"date": str(dates[-1].date()), "instrument": "A", "settlement_price": 0.0}]
    publish_market_bars(market, tmp_path / "m", dataset_id="m", metadata=SYNTHETIC_METADATA)
    publish_signals(
        signals, tmp_path / "s", dataset_id="s", metadata={"factor_id": "fixed", "horizon_days": 1}
    )
    (tmp_path / "cfg.json").write_text(json.dumps(cfg), encoding="utf-8")
    (tmp_path / "events.json").write_text(json.dumps(events), encoding="utf-8")
    return [
        "--data",
        str(tmp_path / "m"),
        "--signals",
        str(tmp_path / "s"),
        "--config",
        str(tmp_path / "cfg.json"),
        "--delistings",
        str(tmp_path / "events.json"),
    ]


def test_cli_insolvent_run_reports_no_sharpe_interval_or_dsr(tmp_path, capsys):
    """BH-2026-10-15-2 and RA-2026-11-01-4: report.md, statistics.json and verdict.json give
    an insolvent run's Sharpe statistics with their invalid-input reason, and its unrecovered
    drawdown duration as right-censored (METRICS.md section 6)."""
    out = tmp_path / "run"
    assert main(["run", *_insolvent_run_inputs(tmp_path), "--no-scenarios", "--out", str(out)]) == 0
    capsys.readouterr()
    metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["performance"]["sharpe"]["reason"] == "insolvent_wealth_path"
    stats = json.loads((out / "statistics.json").read_text(encoding="utf-8"))
    assert stats["bootstrap"]["status"] == "invalid_input"
    assert stats["deflated_sharpe"]["status"] == "invalid_input"
    lines = (out / "report.md").read_text().splitlines()
    ci = [line for line in lines if "stationary-bootstrap CI" in line]
    dsr = [line for line in lines if line.startswith("Deflated Sharpe ratio")]
    assert ci == ["Sharpe stationary-bootstrap CI: n/a (insolvent_wealth_path)"]
    assert dsr == ["Deflated Sharpe ratio (n_trials=1): n/a (insolvent_wealth_path)"]
    duration = next(line for line in lines if line.startswith("| max_drawdown_duration |"))
    assert "right-censored" in duration
    portfolio = json.loads((out / "verdict.json").read_text(encoding="utf-8"))["portfolio"]
    assert portfolio["status"] == "rejected"
    checks = {c["name"]: c for c in portfolio["checks"]}
    assert checks["net_sharpe_ci"]["status"] == "undefined"
    assert checks["net_sharpe_ci"]["value"] is None
    assert "insolvent_wealth_path" in checks["net_sharpe_ci"]["detail"]
    assert checks["deflated_sharpe"]["status"] == "undefined"
    assert checks["deflated_sharpe"]["detail"] == "insolvent_wealth_path"


def test_cli_quantiles_give_an_insolvent_bucket_no_sharpe_interval(tmp_path, capsys):
    """BH-2026-10-15-2: the quantile table leaves the interval of an invalid Sharpe empty."""
    out = tmp_path / "quantiles"
    args = ["quantiles", *_insolvent_run_inputs(tmp_path), "--buckets", "2", "--tails", "0.5"]
    assert main([*args, "--min-names-per-bucket", "1", "--out", str(out)]) == 0
    capsys.readouterr()
    table = pd.read_csv(out / "tables" / "portfolios.csv").set_index("portfolio")
    assert table.loc["q2", "reason"] == "insolvent_wealth_path"
    assert table.loc["q2", ["net_sharpe_ci_low", "net_sharpe_ci_high"]].isna().all()
    rows = json.loads((out / "quantiles.json").read_text(encoding="utf-8"))["portfolios"]
    q2 = next(r for r in rows if r["portfolio"] == "q2")
    assert q2["net_sharpe_ci_low"] is None and q2["net_sharpe_ci_high"] is None
    line = next(x for x in (out / "report.md").read_text().splitlines() if x.startswith("| q2 |"))
    assert line.split(" | ")[6] == "–"  # the Sharpe 95% CI column


def test_report_names_every_unavailable_statistic_and_keeps_an_undrawn_duration_bare(tmp_path):
    """BH-2026-10-09-6: with too few returns the bootstrap and DSR lines say why they are
    missing (the REVIEW-21 note: print every status with its reason); a flat book never
    drew down, so its drawdown duration is not censored and stays a bare number."""
    from invest_evaluation.config import BacktestConfig, ExecutionConfig, StrategyConfig
    from invest_evaluation.engine import run_backtest
    from invest_evaluation.metrics import compute_metrics
    from invest_evaluation.reporting import save_run
    from invest_evaluation.stats import strategy_statistics

    class Flat:
        def target_weights(self, scores):
            return pd.Series(dtype=float)

    dates = pd.bdate_range("2024-01-01", periods=20)
    bars = pd.DataFrame(
        [[d, "A", 10.0, 10.0, 10.0, 10.0, 1e9] for d in dates],
        columns=["date", "instrument", "open", "high", "low", "close", "volume"],
    )
    signals = pd.DataFrame({"decision_date": [dates[0]], "instrument": ["A"], "score": [1.0]})
    cfg = BacktestConfig(
        strategy=StrategyConfig(min_names=1), execution=ExecutionConfig(min_price=0.0)
    )
    result = run_backtest(bars, signals, cfg, Flat())
    stats = strategy_statistics(result.returns, 252)
    assert stats["bootstrap"]["status"] == "insufficient_data"
    assert stats["deflated_sharpe"]["status"] == "insufficient_data"
    metrics = compute_metrics(result)
    assert not metrics["performance"]["max_drawdown_duration"].get("extra", {}).get("censored")
    save_run(tmp_path / "run", result, metrics, stats, None, {})
    lines = (tmp_path / "run" / "report.md").read_text().splitlines()
    n = len(result.returns)
    assert n < 30
    assert (
        f"Sharpe stationary-bootstrap CI: n/a (insufficient_data: {n} returns, needs 60)" in lines
    )
    assert (
        f"Deflated Sharpe ratio (n_trials=1): n/a (insufficient_data: {n} returns, needs 30)"
        in (lines)
    )
    assert "| max_drawdown_duration | 0 |" in lines


@pytest.mark.parametrize(
    ("closes", "sessions", "censored"),
    [
        # Under the 12 peak for its last 4 sessions (11, 10.5, 11, 11.5): open, the longest.
        ([10.0] * 5 + [12.0, 11.0, 10.5, 11.0, 11.5], 4, True),
        # 11, 10.5 and back above 12 at 12.5: 3 sessions, recovered.
        ([10.0] * 5 + [12.0, 11.0, 10.5, 12.5, 13.0], 3, False),
    ],
)
def test_report_marks_a_right_censored_drawdown_duration(tmp_path, closes, sessions, censored):
    """RA-2026-11-01-4: METRICS.md section 6 calls an unrecovered drawdown's duration
    right-censored; report.md says so next to the count, and a recovered one stays bare."""
    from invest_evaluation.config import (
        BacktestConfig,
        CostModel,
        ExecutionConfig,
        StrategyConfig,
    )
    from invest_evaluation.engine import run_backtest
    from invest_evaluation.metrics import compute_metrics
    from invest_evaluation.reporting import save_run
    from invest_evaluation.stats import strategy_statistics

    class Hold:
        def target_weights(self, scores):
            return pd.Series(1.0, index=scores.index[:1])

    dates = pd.bdate_range("2024-01-01", periods=len(closes))
    bars = pd.DataFrame(
        [[d, "A", c, c, c, c, 1e12] for d, c in zip(dates, closes, strict=True)],
        columns=["date", "instrument", "open", "high", "low", "close", "volume"],
    )
    signals = pd.DataFrame({"decision_date": dates, "instrument": "A", "score": 1.0})
    cfg = BacktestConfig(
        strategy=StrategyConfig(min_names=1, rebalance_every=1),
        execution=ExecutionConfig(min_price=0.0),
        costs=CostModel(
            commission_bps=0,
            half_spread_bps=0,
            impact_coef=0,
            borrow_bps_annual=0,
            adv_window=1,
            vol_window=2,
        ),
    )
    result = run_backtest(bars, signals, cfg, Hold())
    metrics = compute_metrics(result)
    duration = metrics["performance"]["max_drawdown_duration"]
    assert duration["value"] == sessions
    assert bool(duration.get("extra", {}).get("censored")) is censored
    save_run(tmp_path / "run", result, metrics, strategy_statistics(result.returns, 252), None, {})
    row = next(
        line
        for line in (tmp_path / "run" / "report.md").read_text().splitlines()
        if line.startswith("| max_drawdown_duration |")
    )
    if censored:
        assert row == (
            f"| max_drawdown_duration | {duration['value']} "
            "(right-censored: last drawdown not recovered) |"
        )
    else:
        assert row == f"| max_drawdown_duration | {duration['value']} |"


def test_censored_marker_appears_only_when_the_longest_drawdown_is_open() -> None:
    """RA-2026-11-01-4 with BH-2026-10-14-8: the marker sits next to the longest duration, so
    it appears only when that longest episode is the open one; a shorter open episode after a
    longer recovered one leaves the exact maximum bare."""
    from invest_evaluation.metrics import drawdown_metrics
    from invest_evaluation.reporting import _fmt

    index = pd.bdate_range("2024-01-01", periods=5)
    # From 100: a 110 peak, down to 100, recovered at 120 (2 sessions), then 119 open (1).
    wealth = pd.Series([110.0, 100.0, 120.0, 119.0], index=index[:4])
    duration = drawdown_metrics(wealth, 100.0)["max_drawdown_duration"].to_dict()
    assert duration["value"] == 2 and duration["extra"]["censored"] is False
    assert _fmt(duration) == "2"
    # One more session below 120: the open episode is now 2 sessions too (a tie), so the
    # maximum is a lower bound.
    longer = pd.Series([110.0, 100.0, 120.0, 119.0, 118.0], index=index)
    duration = drawdown_metrics(longer, 100.0)["max_drawdown_duration"].to_dict()
    assert duration["value"] == 2 and duration["extra"]["censored"] is True
    assert _fmt(duration) == "2 (right-censored: last drawdown not recovered)"
    recovered = drawdown_metrics(wealth.iloc[:3], 100.0)["max_drawdown_duration"].to_dict()
    assert recovered["value"] == 2 and _fmt(recovered) == "2"
