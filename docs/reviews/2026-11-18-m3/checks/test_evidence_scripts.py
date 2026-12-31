"""Checks of the evidence scripts themselves (ChatGPT review of #61, 2026-12-31).

Run from a checkout with the packages installed; CI does not collect this folder:
`uv run pytest docs/reviews/2026-11-18-m3/checks`. The command-line tools are replaced by
stand-ins, so this needs no data. It takes about a minute.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from invest_data.schemas import publish_signals, read_signals

HERE = Path(__file__).resolve().parent.parent
SCRIPTS = sorted(HERE.rglob("*.sh"))
CUT = "2024-01-19"

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the evidence scripts are bash scripts")

STUB = """#!{python}
import json, pathlib, sys
args = sys.argv[1:]
out = pathlib.Path(args[args.index("--out") + 1])
out.mkdir(parents=True)
n = int(args[args.index("--n-trials") + 1]) if "--n-trials" in args else 47
dump = lambda name, value: (out / name).write_text(json.dumps(value))
dump("manifest.json", {{"metadata": {{"n_trials": n}}}})
dump("statistics.json", {{"deflated_sharpe": {{"n_trials": n, "dsr": 1 / n}}}})
check = {{"name": "deflated_sharpe", "status": "pass" if n == 1 else "fail"}}
dump("verdict.json", {{"portfolio": {{"checks": [check], "status": "stub", "reasons": []}}}})
"""


def bash(script: Path, cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    keep = {"PATH": os.environ["PATH"], **env}
    return subprocess.run(
        ["bash", str(script)], cwd=cwd, env=keep, capture_output=True, text=True, timeout=60
    )


@pytest.fixture
def invest(tmp_path: Path) -> Path:
    """A stand-in checkout whose tools write only what the trial-count script reads."""
    root = tmp_path / "invest"
    tools = root / ".venv" / "bin"
    tools.mkdir(parents=True)
    for name in ("invest-mine", "invest-eval"):
        (tools / name).write_text(STUB.format(python=sys.executable), encoding="utf-8")
        (tools / name).chmod(0o755)
    (tools / "python").symlink_to(sys.executable)
    config = root / "strategy-evaluation" / "examples" / "quantile_long_short.json"
    config.parent.mkdir(parents=True)
    config.write_text("{}", encoding="utf-8")
    return root


@pytest.fixture
def caller(tmp_path: Path) -> Path:
    """The folder a reader runs the script from, with a file at the script's scratch path."""
    keep = tmp_path / "caller" / "r1" / "out" / "keep.txt"
    keep.parent.mkdir(parents=True)
    keep.write_text("mine", encoding="utf-8")
    return tmp_path / "caller"


def make_scratch(path: Path) -> Path:
    for folder in ("market", "universe", "search/factors"):
        (path / "syn" / folder).mkdir(parents=True)
    (path / "syn/search/factors/f_f4031d273d5d.json").write_text("{}", encoding="utf-8")
    return path


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_every_shell_script_parses(script: Path) -> None:
    done = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_index_names_every_script() -> None:
    index = (HERE / "README.md").read_text(encoding="utf-8")
    scripts = [p for p in HERE.rglob("*") if p.suffix in {".sh", ".py"}]
    ignore = {"run_mutants.py", "run_mutants2.py", "run_mutants3.py"}  # named as run_mutants*.py
    assert [p.name for p in scripts if p.name not in index and p.name not in ignore] == []


# Every script that deletes, with a file inside the folder that it deletes under $OUT.
DELETES = {
    "handoffs/ntrials_lowered.sh": "r1/out/keep.txt",
    "handoffs/r1_import_frequency.sh": "work/import_freq/keep.txt",
    "handoffs/r1_matching_market_control.sh": "work/control_on7/keep.txt",
    "handoffs/r1_signals_market_and_horizon.sh": "work/x_eval_on8/keep.txt",
    "research/ledger/ledger_labels.sh": "ledger/labels/keep.txt",
    "research/ledger/ledger_paths.sh": "ledger/work/keep.txt",
}


def test_every_script_that_deletes_is_checked() -> None:
    deleting = [
        path.relative_to(HERE).as_posix()
        for path in HERE.rglob("*")
        if path.suffix in {".sh", ".py"}
        and path.parent.name != "checks"
        and any(word in path.read_text(encoding="utf-8") for word in ("rm -", "rmtree", "unlink"))
    ]
    assert sorted(deleting) == sorted(DELETES)


@pytest.mark.parametrize("script", DELETES)
@pytest.mark.parametrize("out", ["missing", "", None, "a-file", "empty", ".", "not-set-up"])
def test_a_bad_scratch_folder_stops_before_deleting(
    script: str, out: str | None, invest: Path, tmp_path: Path
) -> None:
    caller = tmp_path / "caller"
    kept = [caller / DELETES[script], caller / "not-set-up" / DELETES[script], caller / "a-file"]
    for path in kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("mine", encoding="utf-8")
    (caller / "empty").mkdir()
    before = sorted(caller.rglob("*"))
    env = {"INVEST": str(invest)} | ({} if out is None else {"OUT": out})
    done = bash(HERE / script, caller, **env)
    assert done.returncode != 0
    assert done.stdout == ""
    assert sorted(caller.rglob("*")) == before
    assert [path.read_text(encoding="utf-8") for path in kept] == ["mine"] * 3


@pytest.mark.parametrize("relative", [True, False])
def test_a_relative_and_an_absolute_scratch_folder_both_work(
    relative: bool, invest: Path, caller: Path
) -> None:
    scratch = make_scratch(caller / "scratch")
    env = (
        {"OUT": "scratch", "INVEST": os.path.relpath(invest, caller)}
        if relative
        else {"OUT": str(scratch), "INVEST": str(invest)}
    )
    done = bash(HERE / "handoffs/ntrials_lowered.sh", caller, CDPATH="/tmp", **env)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[0].startswith("exit of --n-trials 1 run: 0")
    assert "eval_default: n_trials=47" in done.stdout and "eval_n1: n_trials=1 " in done.stdout
    assert (caller / "r1/out/keep.txt").read_text(encoding="utf-8") == "mine"


def test_the_timing_script_keeps_a_folder_that_holds_files(caller: Path) -> None:
    script = HERE / "handoffs/r1_declared_timing_metadata.py"
    done = subprocess.run([sys.executable, str(script), str(caller)], capture_output=True)
    assert done.returncode != 0
    assert (caller / "r1/out/keep.txt").exists()


@pytest.mark.parametrize("out", ["", None, "missing"])
def test_the_mutant_copies_need_a_scratch_folder(out: str | None, tmp_path: Path) -> None:
    script = HERE / "mutation/run_decisions_probe.py"
    env = {"INVEST": str(tmp_path)} | ({} if out is None else {"OUT": out})
    done = subprocess.run([sys.executable, str(script)], cwd=tmp_path, env=env, capture_output=True)
    assert done.returncode != 0
    assert not list(tmp_path.iterdir())


# --- compare_keyed.py: a difference of each kind must be reported ---


def make_outputs(root: Path) -> Path:
    """A minimal output folder with every table compare_keyed.py reads."""
    days = pd.bdate_range("2024-01-01", periods=20)
    names = ["A", "B"]
    pairs = pd.DataFrame([(d, n) for d in days for n in names], columns=["date", "instrument"])
    pairs["x"] = range(len(pairs))
    scores = pairs.rename(columns={"date": "decision_date", "x": "score"})
    publish_signals(
        scores.astype({"score": float}),
        root / "sig1",
        dataset_id="s",
        metadata={"factor_id": "f", "horizon_days": 5},
    )
    for folder in ("diag7/tables", "eval/tables", "quant/tables"):
        (root / folder).mkdir(parents=True)
    (root / "diag7/config.json").write_text('{"horizon": 5}', encoding="utf-8")
    daily = pd.DataFrame({"date": days, "v": [0.1 * i for i in range(20)]})
    for name in ("diag7/tables/daily_ic.csv", "diag7/tables/quantile_returns.csv"):
        daily.to_csv(root / name, index=False)
    daily.to_csv(root / "eval/tables/daily.csv", index=False)
    daily.to_csv(root / "quant/tables/daily_returns.csv.gz", index=False)
    scores.astype({"score": float}).to_csv(root / "quant/tables/memberships.csv.gz", index=False)
    trades = pairs.assign(decision_date=pairs["date"], reason=None, price=10.0, shares=2.0)
    trades.to_csv(root / "eval/tables/trades.csv", index=False)
    episodes = pd.DataFrame(
        {"instrument": "A", "side": 1, "entry_date": days[:-1], "exit_date": days[1:], "pnl": 1.0}
    )
    episodes.to_csv(root / "eval/tables/episodes.csv", index=False)
    return root


def compare(base: Path, other: Path, *options: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(HERE / "research/compare_keyed.py"), str(base), str(other)]
    return subprocess.run([*command, CUT, *options], capture_output=True, text=True)


def edit(path: Path, change: str) -> None:
    signals = path.is_dir()
    manifest, table = read_signals(path) if signals else (None, None)
    if table is None:
        table = pd.read_csv(path, float_precision="round_trip")
    table = table.reset_index(drop=True)
    if change == "missing row":
        table = table.drop(index=3)
    elif change == "unmatched key":  # same row count and values, another key
        key = table.columns[0]
        table.loc[3, key] = pd.Timestamp("2024-01-06") if signals else "2024-01-06"
    elif change == "value":
        table.loc[3, table.columns[-1]] += 1e-12
    elif change == "after the cut":
        table.loc[len(table) - 1, table.columns[-1]] += 1.0
    if manifest is None:
        table.to_csv(path, index=False)
        return
    shutil.rmtree(path)
    columns = table[["decision_date", "instrument", "score"]]
    publish_signals(columns, path, dataset_id="s", metadata={"factor_id": "f", "horizon_days": 5})


TABLES = [
    "sig1",
    "diag7/tables/daily_ic.csv",
    "diag7/tables/quantile_returns.csv",
    "eval/tables/daily.csv",
    "eval/tables/episodes.csv",
    "eval/tables/trades.csv",
    "quant/tables/daily_returns.csv.gz",
    "quant/tables/memberships.csv.gz",
]


def test_equal_outputs_pass(tmp_path: Path) -> None:
    done = compare(make_outputs(tmp_path / "a"), make_outputs(tmp_path / "b"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "DIFF" not in done.stdout
    same = [line.split(":")[0].removeprefix("same ") for line in done.stdout.splitlines()]
    read = [name.replace("diag7/tables/", "diag7/") for name in TABLES]
    assert sorted(name for name in same if name in read) == sorted(read)
    assert f"0 of {len(TABLES)} tables differ" in done.stdout


@pytest.mark.parametrize("folder", ["sig1", "diag7"])
def test_outputs_missing_on_both_sides_are_reported(folder: str, tmp_path: Path) -> None:
    for name in ("a", "b"):
        shutil.rmtree(make_outputs(tmp_path / name) / folder)
    done = compare(tmp_path / "a", tmp_path / "b")
    assert done.returncode == 1 and "no such output on either side" in done.stdout


@pytest.mark.parametrize(
    ("column", "base", "other"),
    [("price", None, 10.0), ("shares", None, 2.0), ("price", 10.0, None), ("shares", 2.0, 700.0)],
)
def test_a_trade_without_a_price_is_compared_too(
    column: str, base: float | None, other: float | None, tmp_path: Path
) -> None:
    for name, value in (("a", base), ("b", other)):
        path = make_outputs(tmp_path / name) / "eval/tables/trades.csv"
        trades = pd.read_csv(path)
        if column == "shares":
            trades.loc[0, "price"] = None
        trades.loc[0, column] = value
        trades.to_csv(path, index=False)
    done = compare(tmp_path / "a", tmp_path / "b", "--rtol", "1e-9", "--rescaled-prices")
    assert done.returncode == 1 and "DIFF eval/tables/trades.csv" in done.stdout


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("change", ["missing row", "unmatched key", "value", "after the cut"])
@pytest.mark.parametrize("side", ["a", "b"])
def test_each_kind_of_difference_is_reported(
    table: str, change: str, side: str, tmp_path: Path
) -> None:
    for name in ("a", "b"):
        make_outputs(tmp_path / name)
    edit(tmp_path / side / table, change)
    done = compare(tmp_path / "a", tmp_path / "b")
    changed = [line for line in done.stdout.splitlines() if line.startswith("DIFF")]
    name = table.replace("diag7/tables/", "diag7/")
    expected = [] if change == "after the cut" else [f"DIFF {name}"]
    assert [line.split(":")[0] for line in changed] == expected, done.stdout + done.stderr
    assert done.returncode == len(expected)


@pytest.mark.parametrize(("shares", "same"), [(1.0, True), (1.0 + 1e-6, False)])
def test_rescaled_prices_need_one_factor_and_the_same_notional(
    shares: float, same: bool, tmp_path: Path
) -> None:
    for name in ("a", "b"):
        make_outputs(tmp_path / name)
    path = tmp_path / "b/eval/tables/trades.csv"
    trades = pd.read_csv(path)
    trades["price"] *= trades["instrument"].map({"A": 0.25, "B": 3.0})
    trades["shares"] = 20.0 / trades["price"]
    trades.loc[0, "shares"] *= shares
    trades.to_csv(path, index=False)
    assert compare(tmp_path / "a", tmp_path / "b").returncode == 1
    done = compare(tmp_path / "a", tmp_path / "b", "--rtol", "1e-9", "--rescaled-prices")
    assert (done.returncode == 0) == same, done.stdout


def test_one_moving_price_factor_is_reported(tmp_path: Path) -> None:
    for name in ("a", "b"):
        make_outputs(tmp_path / name)
    path = tmp_path / "b/eval/tables/trades.csv"
    trades = pd.read_csv(path)
    trades.loc[0, "price"] *= 2
    trades.loc[0, "shares"] /= 2
    trades.to_csv(path, index=False)
    done = compare(tmp_path / "a", tmp_path / "b", "--rtol", "1e-9", "--rescaled-prices")
    assert done.returncode == 1 and "one constant price factor" in done.stdout
