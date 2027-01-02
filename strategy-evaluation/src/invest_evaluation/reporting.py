# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 sasasqt and other human contributors
# AI-assisted work; license terms: https://github.com/sasasqt/invest#license
"""Persist backtest results, then render figures and a summary from the saved files only."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from invest_evaluation.engine import BacktestResult
from invest_evaluation.metrics import period_rate
from invest_evaluation.stats import MIN_BOOTSTRAP_RETURNS, MIN_PSR_RETURNS


def write_json(path: Path, obj: Any) -> None:
    """Write ``obj`` as indented JSON; NaN/inf raise, so wrap values that may hold them
    in ``finite``."""
    path.write_text(json.dumps(obj, indent=2, default=str, allow_nan=False) + "\n")


def save_run(
    out: str | os.PathLike[str],
    result: BacktestResult,
    metrics: dict[str, Any],
    statistics: dict[str, Any],
    scenarios: pd.DataFrame | None,
    provenance: dict[str, Any],
    external_benchmark: pd.Series | None = None,
    verdict: dict[str, Any] | None = None,
) -> Path:
    root = Path(out)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f"run directory {root} is not empty")
    (root / "tables").mkdir(parents=True, exist_ok=True)
    (root / "figures").mkdir(exist_ok=True)
    daily = result.daily.copy()
    daily["return"] = result.returns
    daily["gross_return"] = result.gross_returns
    daily["benchmark_return"] = result.benchmark
    if external_benchmark is not None:
        # NaN where the benchmark has no return for a backtest session.
        daily["external_benchmark_return"] = external_benchmark.reindex(daily.index)
    daily.to_csv(root / "tables" / "daily.csv")
    result.trades.to_csv(root / "tables" / "trades.csv", index=False)
    result.episodes.to_csv(root / "tables" / "episodes.csv", index=False)
    if scenarios is not None:
        scenarios.to_csv(root / "tables" / "scenarios.csv", index=False)
    write_json(root / "config.json", result.config.to_dict())
    write_json(root / "metrics.json", metrics)
    write_json(root / "statistics.json", finite(statistics))
    write_json(root / "manifest.json", {**provenance, "warnings": result.warnings})
    if verdict is not None:
        write_json(root / "verdict.json", finite(verdict))
    render(root)
    return root


def finite(obj: Any) -> Any:
    """Copy of ``obj`` with NumPy scalars as Python numbers and NaN/inf as ``None``."""
    if isinstance(obj, dict):
        return {k: finite(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [finite(v) for v in obj]
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        obj = float(obj)
    if isinstance(obj, float) and not np.isfinite(obj):
        return None
    return obj


def render(root: Path) -> None:
    d = pd.read_csv(root / "tables" / "daily.csv", index_col=0, parse_dates=True)
    cfg = json.loads((root / "config.json").read_text())
    v0 = cfg["initial_capital"]
    a = cfg["annualization"]

    fig, ax = plt.subplots(
        2, 1, figsize=(10, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]}
    )
    ax[0].plot(d["equity"] / v0, label="net", color="#1f4e79")
    ax[0].plot(d["equity_before_costs"] / v0, label="before costs", color="#7fa7d1", lw=1)
    # Leading unavailable history is omitted; an internal gap stops a benchmark's wealth
    # path. Its missing interval cannot be treated as zero or skipped in a growth curve.
    for col, label, color in (
        ("benchmark_return", "universe EW (gross)", "#999999"),
        ("external_benchmark_return", "external benchmark", "#5a8f3c"),
    ):
        if col not in d:
            continue
        bench = d[col]
        first = bench.first_valid_index()
        ax[0].plot(
            (1 + bench.loc[first:]).cumprod(skipna=False) if first is not None else bench,
            label=label,
            color=color,
            lw=1,
        )
    ax[0].set_ylabel("growth of 1")
    ax[0].legend(loc="upper left")
    ax[0].set_title("Equity")
    wealth = np.concatenate([[v0], d["equity"].to_numpy()])
    dd = wealth / np.maximum.accumulate(wealth) - 1
    ax[1].fill_between(d.index, dd[1:] * 100, 0, color="#b33a3a", alpha=0.6)
    ax[1].set_ylabel("drawdown (%)")
    fig.tight_layout()
    fig.savefig(root / "figures" / "equity_drawdown.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(2, 2, figsize=(11, 7))
    r = d["return"]
    # The same excess-return basis as the reported Sharpe ratio.
    roll = (r - period_rate(cfg["risk_free_annual"], a)).rolling(126, min_periods=63)
    ax[0, 0].plot(roll.mean() / roll.std() * np.sqrt(a), color="#1f4e79")
    ax[0, 0].axhline(0, color="black", lw=0.6)
    ax[0, 0].set_title("Rolling 6-month Sharpe (net, excess of risk-free)")
    ax[0, 1].hist(r * 1e4, bins=60, color="#1f4e79")
    ax[0, 1].set_title("Daily net returns (bp)")
    costs = d[["commission_cost", "spread_cost", "impact_cost", "borrow_cost"]].cumsum()
    ax[1, 0].stackplot(
        d.index, costs.T.to_numpy() / v0 * 100, labels=["commission", "spread", "impact", "borrow"]
    )
    ax[1, 0].legend(loc="upper left", fontsize=8)
    ax[1, 0].set_title("Cumulative costs (% of initial capital)")
    ax[1, 1].plot(d["gross_exposure"], label="gross", color="#1f4e79")
    ax[1, 1].plot(d["net_exposure"], label="net", color="#c07d10")
    ax[1, 1].legend(loc="upper left", fontsize=8)
    ax[1, 1].set_title("Exposure (fraction of NAV)")
    fig.tight_layout()
    fig.savefig(root / "figures" / "diagnostics.png", dpi=120)
    plt.close(fig)

    scen_path = root / "tables" / "scenarios.csv"
    if scen_path.exists():
        s = pd.read_csv(scen_path)
        fig, ax = plt.subplots(figsize=(9, 4))
        # A missing Sharpe draws no bar, never a 0 one; the label says why it is missing.
        # Numeric rows: with every Sharpe missing, category labels alone set no y range.
        y = np.arange(len(s))
        ax.barh(y, pd.to_numeric(s["sharpe"], errors="coerce"), color="#1f4e79")
        ax.set_yticks(y, s["scenario"])
        ax.set_ylim(-0.6, len(s) - 0.4)
        for i, row in enumerate(s.itertuples(index=False)):
            if pd.isna(row.sharpe):
                why = getattr(row, "insolvency", None)
                why = (
                    f"insolvent {why}"
                    if isinstance(why, str)
                    else getattr(row, "sharpe_reason", None)
                )
                label = f"n/a ({why if isinstance(why, str) else 'undefined'})"
                # x in axes fractions: an all-missing column leaves no data range to place it.
                ax.text(0.01, i, label, va="center", transform=ax.get_yaxis_transform())
        ax.axvline(0, color="black", lw=0.6)
        ax.set_xlabel("net Sharpe")
        ax.set_title("Stress scenarios (fixed signal and rules; no bar = Sharpe undefined)")
        fig.tight_layout()
        fig.savefig(root / "figures" / "scenarios.png", dpi=120)
        plt.close(fig)

    _write_summary(root)


def _fmt(m: dict[str, Any]) -> str:
    if m.get("value") is None:
        return f"n/a ({m.get('reason')})"
    v = m["value"]
    if isinstance(v, float):
        text = f"{v:.2%}" if m.get("unit", "").startswith("fraction") else f"{v:,.3f}"
    else:
        text = str(v)
    if (m.get("extra") or {}).get("censored"):
        # METRICS.md section 6: an unrecovered episode's duration is right-censored.
        # `drawdown_metrics` sets the flag only when the longest episode is the open last
        # one (BH-2026-10-14-8), so the value is then a lower bound. A `metrics.json`
        # written before that flags any open last episode; the renderer prints what was
        # saved and does not recompute (docs/REPORTING.md).
        text += " (right-censored: last drawdown not recovered)"
    return text


def _unavailable(entry: dict[str, Any], minimum: int) -> str:
    """``n/a (<reason>)`` for a statistic whose status is not ``ok``."""
    status = entry.get("status")
    if status == "insufficient_data" and entry.get("n") is not None:
        return f"n/a (insufficient_data: {entry['n']} returns, needs {minimum})"
    return f"n/a ({entry.get('reason') or status})"


def _number(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, list):
        return "[" + ", ".join(_number(v) for v in value) + "]"
    return f"{value:.4g}" if isinstance(value, float) else str(value)


def _verdict_lines(verdict: dict[str, Any]) -> list[str]:
    """Factor confirmation and portfolio validation as two separate sections."""
    factor, portfolio = verdict["factor"], verdict["portfolio"]
    lines = ["## Factor confirmation", ""]
    if factor["status"] == "not_confirmed":
        lines += [f"Status: **not_confirmed** ({factor['reason']}).", ""]
    else:
        window = factor["confirmation_window"]
        stats = factor["statistics"]
        lines += [
            f"Status: **{factor['status']}** (test outcome: {factor['test_outcome']}; "
            f"confirmation use: {factor['confirmation_use']}).",
            "",
            "| field | value |",
            "|---|---|",
            f"| factor | {factor['factor_id']} |",
            f"| experiment | {factor['experiment_id']} ({factor['source']}) |",
            f"| confirmation window | {window['start']} to {window['end']} |",
            f"| family size | {factor['family_size']} |",
            *(f"| {k} | {_number(v)} |" for k, v in stats.items()),
            "",
        ]
        if factor["confirmation_use"] == "exploratory":
            lines += ["The confirmation data had been used before, so this is exploratory.", ""]
    lines += [
        "## Portfolio validation",
        "",
        f"Status: **{portfolio['status']}**, from the declared rules in `config.json` "
        "(`validation`), separate from the factor status above.",
        "",
        "| check | status | value | threshold | detail |",
        "|---|---|---|---|---|",
        *(
            f"| {c['name']} | {c['status']} | {_number(c['value'])} | {c['threshold']} "
            f"| {c.get('detail', '')} |"
            for c in portfolio["checks"]
        ),
        "",
    ]
    return lines


def _write_summary(root: Path) -> None:
    metrics = json.loads((root / "metrics.json").read_text())
    stats = json.loads((root / "statistics.json").read_text())
    lines = ["# Backtest summary", ""]
    verdict_path = root / "verdict.json"
    if verdict_path.exists():
        lines += _verdict_lines(json.loads(verdict_path.read_text()))
    picks = {
        "performance": [
            "total_return",
            "cagr",
            "annual_volatility",
            "sharpe",
            "sortino",
            "calmar",
            "max_drawdown",
            "max_drawdown_duration",
            "var_loss_95",
            "expected_shortfall_95",
        ],
        "gross_of_costs": ["cagr", "sharpe"],
        "trading": [
            "total_costs",
            "cost_drag_annual",
            "turnover_one_way_annual",
            "average_gross_exposure",
            "rejected_orders",
            "participation_capped_fills",
        ],
        "trades": [
            "closed_trades",
            "win_rate",
            "payoff_ratio",
            "profit_factor",
            "average_holding_sessions",
        ],
        "benchmark": ["benchmark", "benchmark_total_return", "beta", "information_ratio"],
        "external_benchmark": [
            "benchmark",
            "benchmark_total_return",
            "beta",
            "alpha_annual",
            "correlation",
            "information_ratio",
        ],
    }
    for section, keys in picks.items():
        if section not in metrics:
            continue
        lines += [f"## {section.replace('_', ' ').title()}", ""]
        if section in ("benchmark", "external_benchmark"):
            coverage = (
                metrics[section]
                .get("benchmark_total_return", metrics[section].get("benchmark", {}))
                .get("extra", {})
            )
            if "aligned_sessions" in coverage:
                lines += [
                    f"Benchmark: {coverage['benchmark']}",
                    "",
                    f"Aligned daily returns: {coverage['aligned_sessions']} of "
                    f"{coverage.get('evaluation_sessions', 'unknown')} evaluation sessions. "
                    "Benchmark total return compounds only those aligned intervals.",
                    "",
                ]
        lines += ["| metric | value |", "|---|---|"]
        for k in keys:
            if k in metrics.get(section, {}):
                lines.append(f"| {k} | {_fmt(metrics[section][k])} |")
        lines.append("")
    # The bootstrap interval and the DSR get a line for every status; one that is not
    # ``ok`` says why (REVIEW-21).
    b = stats.get("bootstrap") or {}
    if b.get("status") == "ok" and b.get("sharpe_ci") is not None:
        lo, hi = b["sharpe_ci"]
        lines.append(f"Sharpe {b['level']:.0%} stationary-bootstrap CI: [{lo:.2f}, {hi:.2f}]")
    elif b:
        lines.append(f"Sharpe stationary-bootstrap CI: {_unavailable(b, MIN_BOOTSTRAP_RETURNS)}")
    dsr = stats.get("deflated_sharpe") or {}
    label = "Deflated Sharpe ratio" + (
        f" (n_trials={dsr['n_trials']})" if dsr.get("n_trials") is not None else ""
    )
    if dsr.get("status") == "ok":
        lines.append(f"{label}: {dsr['dsr']:.3f}")
    elif dsr:
        lines.append(f"{label}: {_unavailable(dsr, MIN_PSR_RETURNS)}")
    lines += ["", "Figures: `figures/`. Tables: `tables/`. Full metrics: `metrics.json`."]
    (root / "report.md").write_text("\n".join(lines) + "\n")
