"""Checks of the evidence scripts themselves (ChatGPT reviews of #61, 2026-12-31 to 2027-01-02).

Run from a checkout with the packages installed; CI does not collect this folder:
`uv run pytest docs/reviews/2026-11-18-m3/checks`. The command-line tools are replaced by
stand-ins, so this needs no data. It takes about a minute.
"""

import dataclasses
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path

import pandas as pd
import pytest

from invest_data.schemas import publish_market_bars, publish_signals, read_signals
from invest_data.sources import SYNTHETIC_METADATA, SyntheticConfig, synthetic_market
from invest_data.testing import write_fake_snapshot

HERE = Path(__file__).resolve().parent.parent
SCRIPTS = sorted(HERE.rglob("*.sh"))
CUT = "2024-01-19"
Applied = Callable[[Path, Iterable[tuple[str, str, str]]], AbstractContextManager[None]]

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the evidence scripts are bash scripts")

# The command-line tools, replaced: each call is logged, and `--out` gets what the scripts read.
# Only `import-csv` is the real one, because a script reads the published bars back.
STUB = """#!{python}
import json, pathlib, subprocess, sys
here, args = pathlib.Path(sys.argv[0]), sys.argv[1:]
value = lambda name: args[args.index(name) + 1] if name in args else None
with (here.parent / "calls.log").open("a") as log:
    print(here.name, *args, file=log)
if args[:2] == ["ledger", "reserve"]:
    pathlib.Path(value("--ledger")).write_text(json.dumps({{"kind": "reserve"}}))
elif args[0] == "import-csv":
    sys.exit(subprocess.call([pathlib.Path(sys.executable).parent / here.name, *args]))
elif value("--out"):
    out = pathlib.Path(value("--out"))
    out.mkdir(parents=True)
    n = int(value("--n-trials") or 47)
    dump = lambda name, value: (out / name).write_text(json.dumps(value))
    market = pathlib.Path(value("--data") or "none").name
    dump("config.json", {{
        "annualization": 252,
        "strategy": {{"rebalance_every": 5}},
        "execution": {{"delay": 0}},
    }})
    evidence = {{"confirmation_use": "stub", "status": "stub", "test_outcome": "stub"}}
    dump("manifest.json", {{
        "metadata": {{"n_trials": n, "horizon_days": 1, "factor_evidence": evidence}},
        "provenance": {{"market_dataset_id": market}},
        "signals": {{"sha256": value("--signals")}},
        "market_dataset": {{"id": market, "sha256": market}},
        "warnings": [],
    }})
    dump("statistics.json", {{"deflated_sharpe": {{"n_trials": n, "dsr": 1 / n}}}})
    check = {{"name": "deflated_sharpe", "status": "pass" if n == 1 else "fail"}}
    portfolio = {{"checks": [check], "status": "stub", "reasons": []}}
    dump("verdict.json", {{"portfolio": portfolio, "factor": {{"horizon_days": 1}}}})
    (out / "report.md").write_text("stub")
    print(json.dumps({{"cagr": 0.1, "sharpe": 1.0, "factor_status": "stub"}}))
"""
PYTHON = """#!/bin/sh
echo python >> "$(dirname "$0")/calls.log"
exec "{python}" "$@"
"""
WORKFLOW = HERE.parents[2] / "scripts" / "historical_workflow.sh"


def run(
    command: list[str], cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    keep = {"PATH": os.environ["PATH"], **(env or {})}
    return subprocess.run(command, cwd=cwd, env=keep, capture_output=True, text=True, timeout=60)


@pytest.fixture
def invest(tmp_path: Path) -> Path:
    """A stand-in checkout whose tools only log their calls and write small files."""
    root = tmp_path / "it's in $vest"
    tools = root / ".venv" / "bin"
    tools.mkdir(parents=True)
    for name, text in (("invest-mine", STUB), ("invest-data", STUB), ("invest-eval", STUB)):
        (tools / name).write_text(text.format(python=sys.executable), encoding="utf-8")
    (tools / "python").write_text(PYTHON.format(python=sys.executable), encoding="utf-8")
    for tool in tools.iterdir():
        tool.chmod(0o755)
    example = "strategy-evaluation/examples/quantile_long_short.json"
    for name in (example, "scripts/historical_workflow.sh"):
        (root / name).parent.mkdir(parents=True)
        shutil.copy(HERE.parents[2] / name, root / name)
    (root / "ledgers").mkdir()
    (root / "ledgers/yahoo-test.jsonl").write_text("", encoding="utf-8")
    return root


def calls(invest: Path) -> list[str]:
    log = invest / ".venv/bin/calls.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def tree(root: Path) -> dict[str, bytes | None]:
    """Every path under a folder, with the content of its files."""
    found = sorted(root.rglob("*"))
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None for p in found}


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_every_shell_script_parses(script: Path) -> None:
    done = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_index_names_every_script() -> None:
    index = (HERE / "README.md").read_text(encoding="utf-8")
    scripts = [p for p in HERE.rglob("*") if p.suffix in {".sh", ".py"}]
    assert [p.name for p in scripts if p.name not in index] == []


# --- No script deletes or overwrites: each one writes to a folder or file of its own ---

# Every shell script, with its arguments and the folder it writes, both inside the scratch folder.
WRITES: dict[str, tuple[list[str], str]] = {
    "handoffs/ntrials_lowered.sh": ([], "r1/out"),
    "handoffs/r1_import_frequency.sh": ([], "work/import_freq"),
    "handoffs/r1_matching_market_control.sh": ([], "work/control"),
    "handoffs/r1_signals_market_and_horizon.sh": ([], "work/wrong_market"),
    "research/ledger/ledger_labels.sh": ([], "ledger/labels"),
    "research/ledger/ledger_paths.sh": ([], "ledger/work"),
    "research/perturb/run_cli.sh": (["syn", "outO"], "outO"),
    "research/yahoo/run_cli_y.sh": (["syn", "outO"], "outO"),
    "research/yahoo/replay_snapshot.sh": ([], "hist"),
}
# The scripts that take their scratch folder from $OUT.
WITH_OUT = [name for name, (args, _) in WRITES.items() if not args]


def make_scratch(path: Path) -> Path:
    """The `$OUT/work` and `$OUT/syn` layouts of the index, and a synthetic Yahoo snapshot."""
    for name in ("syn7", "syn8", "uni7", "uni8", "search7", "sig7"):
        (path / "work" / name).mkdir(parents=True)
        (path / "work" / name / "manifest.json").write_text(
            json.dumps({"content_sha256": name, "dataset_id": name}), encoding="utf-8"
        )
    manifest = path / "work/sig7/manifest.json"
    made = {"provenance": {"market_dataset_id": "syn7"}, "metadata": {"horizon_days": 1}}
    manifest.write_text(json.dumps(made), encoding="utf-8")
    shutil.rmtree(path / "work/syn7")
    weeks = synthetic_market(SyntheticConfig(n_instruments=2, n_days=15, seed=1))
    publish_market_bars(
        weeks, path / "work/syn7", dataset_id="syn7", metadata=dict(SYNTHETIC_METADATA)
    )
    for name in ("market", "universe", "fundamentals", "search/factors"):
        (path / "syn" / name).mkdir(parents=True)
    (path / "syn/search/factors/f_f4031d273d5d.json").write_text("{}", encoding="utf-8")
    bars = synthetic_market(SyntheticConfig(n_instruments=2, n_days=5, seed=1))
    write_fake_snapshot(bars, path / "snap shot")
    return path


def settings(invest: Path, scratch: Path, cwd: Path | None = None) -> dict[str, str]:
    """The variables the index sets, absolute or relative to `cwd`; the snapshot is accepted."""
    saved = invest / "runs/yahoo-test/2026-10-07/snapshot"
    saved.mkdir(parents=True)
    shutil.copy(scratch / "snap shot/snapshot.json", saved)
    config = invest / "strategy-evaluation/examples/quantile_long_short.json"
    paths = {"INVEST": invest, "OUT": scratch, "SNAPSHOT": scratch / "snap shot"}
    named = {k: str(v) if cwd is None else os.path.relpath(v, cwd) for k, v in paths.items()}
    return {**named, "EVAL_CONFIG": str(config)}


def test_no_script_deletes_and_every_shell_script_is_checked() -> None:
    assert [str(p.relative_to(HERE)) for p in SCRIPTS] == sorted(WRITES)
    for path in HERE.rglob("*"):
        if path.suffix in {".sh", ".py"} and path.parent.name != "checks":
            text = path.read_text(encoding="utf-8")
            words = re.findall(r"\brm -|rmtree|unlink|\brmdir|-delete\b|\bmv ", text)
            assert words == [], path.name


@pytest.mark.parametrize("script", WRITES)
def test_earlier_output_is_kept(script: str, invest: Path, tmp_path: Path) -> None:
    """With a complete setup the script runs its tools; with its folder in the way, none."""
    args, folder = WRITES[script]
    scratch = make_scratch(tmp_path / "out put")
    env = settings(invest, scratch)
    (scratch / folder).mkdir(parents=True)
    (scratch / folder / "keep.txt").write_text("mine", encoding="utf-8")
    before = tree(scratch)
    done = run(["bash", str(HERE / script), *args], scratch, env)
    assert done.returncode != 0 and "is not a new folder" in done.stderr
    assert tree(scratch) == before
    assert calls(invest) == []
    shutil.move(scratch / folder, tmp_path / "moved away")
    run(["bash", str(HERE / script), *args], scratch, env)
    assert calls(invest) != [] and (scratch / folder).is_dir()


@pytest.mark.parametrize("script", WRITES)
def test_every_script_finishes_below_awkward_folders(
    script: str, invest: Path, tmp_path: Path
) -> None:
    """A folder name may hold anything: it reaches Python as an argument, not inside its code."""
    scratch = make_scratch(tmp_path / """it's "an" $OUT""")
    args, _ = WRITES[script]
    done = run(["bash", str(HERE / script), *args], scratch, settings(invest, scratch))
    assert (done.returncode, "Error" in done.stderr) == (0, False), done.stderr


# Starts a second run of the same script just before the first command that runs a tool. Bash
# calls it before that command's redirections open their files.
OVERLAP = """
unset BASH_ENV
second() {
  case "$BASH_COMMAND" in
    "[["* | "for "*) return 0 ;;
    *'$B'* | "PATH="*) ;;
    *) return 0 ;;
  esac
  trap - DEBUG
  local code=0
  bash "$0" "$@" < /dev/null > "$SECOND" 2>&1 || code=$?
  echo "second run: exit $code" >> "$SECOND"
}
trap 'second "$@"' DEBUG
"""


@pytest.mark.parametrize("script", WRITES)
def test_of_two_overlapping_runs_one_stops(script: str, invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    args, _ = WRITES[script]
    hook, second = tmp_path / "overlap.bash", tmp_path / "second.txt"
    hook.write_text(OVERLAP, encoding="utf-8")
    env = settings(invest, scratch) | {"BASH_ENV": str(hook), "SECOND": str(second)}
    done = run(["bash", str(HERE / script), *args], scratch, env)
    assert done.returncode == 0, done.stderr
    told = second.read_text(encoding="utf-8")
    assert "is not a new folder" in told and told.endswith("second run: exit 1\n")
    if script == "handoffs/r1_signals_market_and_horizon.sh":
        assert "factor_status" in (scratch / "work/wrong_market/eval.stdout").read_text()


@pytest.mark.parametrize(
    ("script", "out"),
    [
        (script, out)
        for script in WITH_OUT
        for out in ("missing", "", None, "a-file", "empty", ".")
        # An empty folder is what the replay script asks for: it needs no setup there.
        if (script, out) != ("research/yahoo/replay_snapshot.sh", "empty")
    ],
)
def test_a_bad_scratch_folder_runs_nothing(
    script: str, out: str | None, invest: Path, tmp_path: Path
) -> None:
    env = settings(invest, make_scratch(tmp_path / "out put"))
    del env["OUT"]
    caller = tmp_path / "caller"
    (caller / WRITES[script][1]).mkdir(parents=True)
    (caller / WRITES[script][1] / "keep.txt").write_text("mine", encoding="utf-8")
    (caller / "a-file").write_text("mine", encoding="utf-8")
    (caller / "empty").mkdir()
    before = tree(caller)
    done = run(["bash", str(HERE / script)], caller, env | ({} if out is None else {"OUT": out}))
    assert done.returncode != 0 and done.stdout == ""
    assert tree(caller) == before and calls(invest) == []


@pytest.mark.parametrize("relative", [True, False])
@pytest.mark.parametrize(
    ("script", "lines"),
    [
        ("handoffs/ntrials_lowered.sh", ["eval_default: n_trials=47", "eval_n1: n_trials=1 "]),
        (
            "handoffs/r1_matching_market_control.sh",
            ["the first two runs: ['market']", "the last two runs: ['universe']"],
        ),
    ],
)
def test_a_relative_and_an_absolute_scratch_folder_both_work(
    script: str, lines: list[str], relative: bool, invest: Path, tmp_path: Path
) -> None:
    caller = tmp_path / "caller"
    (caller / "r1/out").mkdir(parents=True)
    (caller / "r1/out/keep.txt").write_text("mine", encoding="utf-8")
    before = tree(caller)
    env = settings(invest, make_scratch(tmp_path / "out put"), caller if relative else None)
    done = run(["bash", str(HERE / script)], caller, {"CDPATH": "/tmp", **env})
    assert done.returncode == 0, done.stderr
    assert [line for line in lines if line not in done.stdout] == []
    assert tree(caller) == before


def test_the_control_changes_only_the_market(invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    script = HERE / "handoffs/r1_matching_market_control.sh"
    done = run(["bash", str(script)], scratch, settings(invest, scratch))
    assert done.returncode == 0, done.stderr
    runs = [line for line in calls(invest) if line.startswith("invest-eval run")]
    inputs = [re.findall(r"--(?:data|universe|signals) \S+ put/work/(\w+)", line) for line in runs]
    assert inputs == [["syn7", "uni7", "sig7"], ["syn8", "uni7", "sig7"], ["syn8", "uni8", "sig7"]]
    # The script's own check reads what was passed: swapping the universe too must stop it.
    planted = tmp_path / "planted.sh"
    text = script.read_text(encoding="utf-8")
    assert '--universe "$W/uni$universe"' in text
    planted.write_text(text.replace('uni$universe" --sig', 'uni$market" --sig'), encoding="utf-8")
    shutil.move(scratch / "work/control", tmp_path / "moved away")
    done = run(["bash", str(planted)], scratch, {"OUT": str(scratch), "INVEST": str(invest)})
    assert done.returncode != 0 and "AssertionError" in done.stderr


RUN_CLI = ["research/perturb/run_cli.sh", "research/yahoo/run_cli_y.sh"]


@pytest.mark.parametrize("script", RUN_CLI)
@pytest.mark.parametrize("failing", ["export", "evaluate", "run", "quantiles"])
def test_a_failed_background_command_stops_the_run(
    script: str, failing: str, invest: Path, tmp_path: Path
) -> None:
    scratch = make_scratch(tmp_path / "out put")
    tool = (
        invest / ".venv/bin" / ("invest-eval" if failing in {"run", "quantiles"} else "invest-mine")
    )
    tool.write_text(f'#!/bin/sh\n[ "$1" != {failing} ] || exit 3\n', encoding="utf-8")
    done = run(["bash", str(HERE / script), "syn", "outO"], scratch, settings(invest, scratch))
    assert done.returncode == 3 and "done" not in done.stdout
    if failing in {"export", "evaluate"}:
        assert not any(line.startswith("invest-eval") for line in calls(invest))


@pytest.mark.parametrize("script", RUN_CLI)
def test_no_command_goes_on_after_a_failed_one(script: str, invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    late = tmp_path / "late"
    tool = f"""#!/bin/sh
case $1 in
  export) exit 3 ;;
  evaluate) trap 'kill $!; exit 1' TERM; sleep 1 & wait; echo >> "{late}" ;;
esac
"""
    (invest / ".venv/bin/invest-mine").write_text(tool, encoding="utf-8")
    done = run(["bash", str(HERE / script), "syn", "outO"], scratch, settings(invest, scratch))
    time.sleep(1.5)
    assert done.returncode == 3 and not late.exists()


def test_a_refused_evaluation_is_reported(invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    refuse = "#!/bin/sh\necho 'other market' >&2\nexit 3\n"
    (invest / ".venv/bin/invest-eval").write_text(refuse, encoding="utf-8")
    script = str(HERE / "handoffs/r1_signals_market_and_horizon.sh")
    done = run(["bash", script], scratch, settings(invest, scratch))
    assert (done.returncode, done.stderr) == (3, "other market\n")


@pytest.mark.parametrize("script", RUN_CLI)
def test_a_missing_input_runs_nothing(script: str, invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    done = run(["bash", str(HERE / script), "sny", "outO"], scratch, settings(invest, scratch))
    assert done.returncode != 0 and "missing sny/market" in done.stderr
    assert calls(invest) == [] and not (scratch / "outO").exists()


RUN_MUTANTS = [sys.executable, str(HERE / "mutation/run_mutants.py")]


def mutant_edits(batch: str, mutant: str) -> list[tuple[str, str, str]]:
    mutants = runpy.run_path(str(HERE / f"mutation/mutants{batch}.py"))[f"MUTANTS{batch}"]
    found = next(entry for entry in mutants if entry[0] == mutant)
    edits: list[tuple[str, str, str]] = found[1] if batch else [found[1:4]]
    return edits


@dataclasses.dataclass(frozen=True)
class MutantRun:
    """A copy that holds one mutant's original text, and the settings to run that mutant."""

    source: Path
    original: str
    python: Path
    env: dict[str, str]

    def restored(self) -> bool:
        return self.source.read_text(encoding="utf-8") == self.original


def mutant_run(
    invest: Path, folder: Path, batch: str = "", mutant: str = "M9", fails: str = ""
) -> MutantRun:
    """`fails` is a shell test: the stand-in for pytest fails when it holds, and by default when a
    file on its module path holds the mutated line."""
    name, old, new = mutant_edits(batch, mutant)[0]
    source = folder / "copy" / name
    source.parent.mkdir(parents=True)
    source.write_text(old, encoding="utf-8")
    (folder / "results").mkdir()
    line = folder / "mutated-line"
    line.write_text(new, encoding="utf-8")
    search = fails or f'grep -rqxFf "{line}" $PYTHONPATH 2> /dev/null'
    python = invest / ".venv/bin/python"
    python.write_text(f"#!/bin/sh\necho tested\nIFS=:\n! {search}\n", encoding="utf-8")
    env = {
        "PATH": os.environ["PATH"],
        "INVEST": str(invest),
        "MUTATION_REPO": str(folder / "copy"),
        "MUTATION_OUT": str(folder / "results"),
    }
    return MutantRun(source, old, python, env)


@pytest.mark.parametrize("relative", [True, False])
@pytest.mark.parametrize(("batch", "mutant"), [("", "M9"), ("2", "M21"), ("3", "M22")])
def test_a_mutant_is_tested_in_the_copy(
    batch: str, mutant: str, relative: bool, invest: Path, tmp_path: Path
) -> None:
    """pytest runs inside the copy, so relative source paths would miss the mutated files."""
    case = mutant_run(invest, tmp_path, batch, mutant)
    env = {
        name: os.path.relpath(value, tmp_path) if relative and name != "PATH" else value
        for name, value in case.env.items()
    }
    done = run([*RUN_MUTANTS, mutant], tmp_path, env)
    assert json.loads(done.stdout)["verdict"] == "killed by target", done.stderr
    assert case.restored()


def test_an_unknown_mutant_or_the_checkout_itself_is_refused(invest: Path, tmp_path: Path) -> None:
    case = mutant_run(invest, tmp_path)
    for mutant, env in (("M99", case.env), ("M9", case.env | {"MUTATION_REPO": str(invest)})):
        assert run([*RUN_MUTANTS, mutant], tmp_path, env).returncode != 0
    assert list((tmp_path / "results").iterdir()) == []


@pytest.mark.parametrize(
    ("folder", "fails", "says"),
    [
        # PYTHONPATH is split at a colon, and the unchanged checkout would be tested.
        ("at 20:57", "", "must not hold ':'"),
        # Without pytest, python exits with 1, like a run in which a test fails.
        ("plain", "missing", "No module named pytest"),
        ("plain", "true", "fails on the unchanged copy"),
    ],
)
def test_a_mutant_is_not_judged_without_a_valid_run(
    folder: str, fails: str, says: str, invest: Path, tmp_path: Path
) -> None:
    case = mutant_run(invest, tmp_path / folder, fails=fails)
    if fails == "missing":
        no_pytest = "#!/bin/sh\necho 'No module named pytest' >&2\nexit 1\n"
        case.python.write_text(no_pytest, encoding="utf-8")
    done = run([*RUN_MUTANTS, "M9"], tmp_path, case.env)
    assert done.returncode != 0 and says in done.stderr and done.stdout == ""
    assert case.restored()


def test_a_second_mutant_run_with_the_same_results_file_stops(invest: Path, tmp_path: Path) -> None:
    case = mutant_run(invest, tmp_path)
    second = tmp_path / "second"
    # Stands in for pytest: starts a second run while the first one tests its mutant.
    command = " ".join(f'"{part}"' for part in RUN_MUTANTS)
    fake = f'#!/bin/sh\necho tested\n{command} M9 > "{second}" 2>&1\necho "exit $?" >> "{second}"\n'
    case.python.write_text(fake, encoding="utf-8")
    done = run([*RUN_MUTANTS, "M9"], tmp_path, case.env)
    assert done.returncode == 0, done.stderr
    told = second.read_text(encoding="utf-8")
    assert "nothing was run" in told and told.splitlines()[-1] == "exit 1"
    assert case.restored()


@pytest.fixture
def applied(monkeypatch: pytest.MonkeyPatch) -> Applied:
    found: Applied = runpy.run_path(str(HERE / "mutation/applied.py"))["applied"]
    return found


EDITS = [("a.py", "one", "1"), ("b.py", "two", "2"), ("a.py", "three", "3")]


def two_files(tmp_path: Path) -> dict[str, bytes | None]:
    (tmp_path / "a.py").write_bytes(b"one\r\nthree\n")
    (tmp_path / "b.py").write_bytes(b"two\n")
    return tree(tmp_path)


def test_edits_are_made_and_taken_out_again(applied: Applied, tmp_path: Path) -> None:
    before = two_files(tmp_path)
    with applied(tmp_path, EDITS):
        assert tree(tmp_path) == {"a.py": b"1\r\n3\n", "b.py": b"2\n"}
    assert tree(tmp_path) == before
    with pytest.raises(RuntimeError, match="the test run"), applied(tmp_path, EDITS):
        raise RuntimeError("the test run")
    assert tree(tmp_path) == before


@pytest.mark.parametrize("original", ["missing", "twice"])
def test_no_file_is_changed_when_a_later_edit_does_not_fit(
    original: str, applied: Applied, tmp_path: Path
) -> None:
    two_files(tmp_path)
    (tmp_path / "b.py").write_bytes(b"" if original == "missing" else b"two two")
    before = tree(tmp_path)
    with pytest.raises(ValueError, match=r"b\.py holds"), applied(tmp_path, EDITS):
        pytest.fail("the mutant would be tested with one edit missing")
    assert tree(tmp_path) == before


@pytest.mark.parametrize("partly", [False, True])
def test_files_are_put_back_when_a_later_write_fails(
    partly: bool, applied: Applied, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = two_files(tmp_path)
    write = Path.write_bytes

    def refuse_the_second(path: Path, data: bytes) -> int:
        if path.name == "b.py" and data == b"2\n":
            if partly:
                write(path, b"")
            raise OSError("no space left")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", refuse_the_second)
    with pytest.raises(OSError, match="no space left"), applied(tmp_path, EDITS):
        pytest.fail("the mutant would be tested with one edit missing")
    assert tree(tmp_path) == before


def test_a_mutant_with_two_edits_is_put_back_when_the_second_does_not_fit(
    invest: Path, tmp_path: Path
) -> None:
    """The same through the runner, with M18, the mutant that changes two files."""
    case = mutant_run(invest, tmp_path, "2", "M18")
    second = tmp_path / "copy" / mutant_edits("2", "M18")[1][0]
    assert second != case.source
    second.parent.mkdir(parents=True)
    second.write_text("something else", encoding="utf-8")
    before = tree(tmp_path / "copy")
    done = run([*RUN_MUTANTS, "M18"], tmp_path, case.env)
    assert done.returncode != 0 and "holds the original text 0 times" in done.stderr
    assert tree(tmp_path / "copy") == before


def test_two_runs_on_one_copy_take_turns(applied: Applied, invest: Path, tmp_path: Path) -> None:
    case = mutant_run(invest, tmp_path)
    ((name, old, _),) = mutant_edits("", "M9")
    with applied(tmp_path / "copy", [(name, old, old + " ")]):
        other = subprocess.Popen(
            [*RUN_MUTANTS, "M9"], env=case.env, stdout=subprocess.PIPE, text=True
        )
        with pytest.raises(subprocess.TimeoutExpired):
            other.wait(timeout=1.5)
        assert case.source.read_text(encoding="utf-8") == old + " "
    told, _ = other.communicate(timeout=30)
    assert json.loads(told)["verdict"] == "killed by target"
    assert case.restored()


def test_the_python_scripts_keep_earlier_files(tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    for name in ("out/weekly.csv", "out/config.json", "results_M9.json", "keep.txt"):
        (tmp_path / name).write_text("mine", encoding="utf-8")
    before = tree(tmp_path)
    env = {"INVEST": str(HERE.parents[2]), "MUTATION_OUT": ".", "MUTATION_REPO": str(tmp_path)}
    commands = [
        ["handoffs/weekly/make_weekly.py"],
        ["handoffs/weekly/eval_weekly.py"],
        ["handoffs/r1_declared_timing_metadata.py", "."],
        ["mutation/run_mutants.py", "M9"],
    ]
    for script, *args in commands:
        done = run([sys.executable, str(HERE / script), *args], tmp_path, env)
        assert done.returncode != 0, script
        assert tree(tmp_path) == before, script


def test_no_python_script_opens_a_file_it_could_overwrite() -> None:
    writes = re.compile(r"write_text\(|write_bytes\(|[\"']w[bt]?[\"']\)|to_csv\((?!.*mode=\"x\")")
    allowed = {"applied.py", "run_decisions_probe.py"}
    found = {
        path.name
        for path in HERE.rglob("*.py")
        if path.parent.name != "checks" and writes.search(path.read_text(encoding="utf-8"))
    }
    assert found <= allowed  # those two edit source files in a copy of the checkout only


@pytest.mark.parametrize("out", ["", None, "missing"])
def test_the_mutant_copies_need_a_scratch_folder(out: str | None, tmp_path: Path) -> None:
    script = HERE / "mutation/run_decisions_probe.py"
    env = {"INVEST": str(tmp_path)} | ({} if out is None else {"OUT": out})
    done = run([sys.executable, str(script)], tmp_path, env)
    assert done.returncode != 0
    assert not list(tmp_path.iterdir())


def test_the_decisions_probe_stops_when_it_would_test_nothing(invest: Path, tmp_path: Path) -> None:
    script = str(HERE / "mutation/run_decisions_probe.py")
    for source in (
        "data-mining-framework",
        "strategy-evaluation",
        "data-pipeline/data-preparation",
    ):
        (invest / source / "src").mkdir(parents=True)
    (invest / "strategy-evaluation/src/pytest.py").write_text("raise SystemExit(1)\n")
    for name in ("plain", "at 20:57"):
        (tmp_path / name).mkdir()
        env = {"INVEST": str(invest), "OUT": str(tmp_path / name)}
        done = run([sys.executable, script], tmp_path, env)
        assert done.returncode != 0 and "PASSED" not in done.stdout
        assert ("must not hold ':'" in done.stderr) == (":" in name)
    assert list((tmp_path / "at 20:57").iterdir()) == []


# --- What two of the probes observe ---


def test_the_scale_probe_sees_a_change_in_the_other_scores_only() -> None:
    probe = runpy.run_path(str(HERE / "handoffs/r1_scale_invariance_probe.py"))
    bars = synthetic_market(SyntheticConfig(n_instruments=8, n_days=60, seed=4))
    before = sorted(bars["date"].unique())[50]
    pair = probe["panels"](bars, before)
    own = probe["SYMBOL"]

    def changed(text: str) -> tuple[int, int, int]:
        """Scores of the rescaled stock, how many of them change, and how many of the others'."""
        t = probe["compare"](text, pair, before)
        return int(t["scores"][own]), int(t["changed"][own]), int(t["changed"].drop(own).sum())

    # A level, which the mining check refuses: the stock stays below the mean when its price
    # falls, and the falling mean moves another stock from below it to above it.
    assert changed("sign(cs_demean(close))") == (50, 0, 97)
    assert changed("close / delay(close, 5) - 1") == (45, 0, 0)
    assert changed("ts_mean(close, 250) / close") == (0, 0, 0)


def test_a_settlement_on_another_basis_gives_a_wrong_gain() -> None:
    script = HERE / "handoffs/settlement_basis.py"
    done = run([sys.executable, str(script)], HERE)
    assert done.stdout == (HERE / "handoffs/out/repeat/settlement_basis.txt").read_text()
    assert [line.split("P&L ")[1] for line in done.stdout.splitlines()] == [
        "0 (right: 0), benchmark on the day +0%",
        "1000000 (right: 0), benchmark on the day +100%",
    ]


# --- replay_snapshot.sh: no download, whatever the folder holds ---


@pytest.mark.parametrize("snapshot", ["misspelled", "", None, "empty", "other"])
def test_a_wrong_snapshot_folder_runs_nothing(
    snapshot: str | None, invest: Path, tmp_path: Path
) -> None:
    scratch = make_scratch(tmp_path / "out put")
    env = settings(invest, scratch)
    del env["SNAPSHOT"]
    (tmp_path / "empty").mkdir()
    bars = synthetic_market(SyntheticConfig(n_instruments=2, n_days=5, seed=2))
    write_fake_snapshot(bars, tmp_path / "other")  # a valid snapshot, but not the saved one
    before = tree(scratch)
    script = HERE / "research/yahoo/replay_snapshot.sh"
    wrong = {} if snapshot is None else {"SNAPSHOT": snapshot}
    done = run(["bash", str(script)], tmp_path, env | wrong)
    assert done.returncode != 0
    assert tree(scratch) == before and calls(invest) == []


def test_the_workflow_alone_would_download(invest: Path, tmp_path: Path) -> None:
    """Why the guard exists, and that the stand-in tools would show a download."""
    path = f"{invest}/.venv/bin:{os.environ['PATH']}"
    env = {"PATH": path, "SNAPSHOT": str(tmp_path / "misspelled")}
    run(["bash", str(WORKFLOW), str(tmp_path / "hist")], tmp_path, env)
    assert any(line.startswith("invest-data yahoo download") for line in calls(invest))


@pytest.mark.parametrize("relative", [True, False])
def test_the_saved_snapshot_is_replayed(relative: bool, invest: Path, tmp_path: Path) -> None:
    scratch = make_scratch(tmp_path / "out put")
    env = settings(invest, scratch, tmp_path if relative else None)
    # Settings of the caller's own must not reach the workflow.
    env |= {"START": "1999-01-01", "RECORD": str(tmp_path / "record"), "CONFIG": "missing"}
    script = HERE / "research/yahoo/replay_snapshot.sh"
    done = run(["bash", str(script)], tmp_path, env)
    assert done.returncode == 0, done.stderr
    assert "Replaying existing snapshot" in done.stderr
    made = [line for line in calls(invest) if line.startswith("invest-data")]
    assert len(made) == 2 and not any("download" in line for line in made)
    assert all(f"publish --snapshot {scratch / 'snap shot'}" in line for line in made)
    assert (invest / "ledgers/yahoo-test.jsonl").read_text(encoding="utf-8") == ""
    assert (scratch / "hist/eval-config.json").is_file() and not (tmp_path / "record").exists()


# --- scan_history.py: what it inventories ---


def test_the_history_scan_lists_every_path_of_old_commits(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    who = {
        f"GIT_{role}_{key}": "x" for role in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")
    }

    def git(*args: str) -> str:
        done = run(["git", *args], repo, who)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def commit(files: dict[str, str]) -> str:
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")
        git("add", "--all")
        git("commit", "-q", "-m", "a commit")
        return git("rev-parse", "HEAD")

    git("init", "-q")
    raw = json.dumps({"chart": {"result": [{"close": [1.0]}]}})  # a raw Yahoo response
    commit({"snapshot/raw/AAA.json": raw, "notes.md": raw, "a.py": "x = 1"})
    (repo / "snapshot/raw/AAA.json").unlink()
    first = commit({"a.py": "x = 2"})
    fake_login = "https://user:" + "made-up@example.com"
    last = commit({"prices.csv": raw, "b.py": fake_login, "b.md": fake_login})
    script = HERE / "history/scan_history.py"
    done = run([sys.executable, str(script), str(repo), last, first], tmp_path)
    lines = done.stdout.splitlines()
    assert lines[0].endswith("before " + first) and lines[0].startswith("3 commits")
    assert "  earlier commits: snapshot/raw/AAA.json" in lines
    assert "  reviewed commits: prices.csv" in lines
    assert "MATCH address with a login: b.md = b.py line 1" in lines and "1 matches" in lines
    assert done.returncode == 1


# --- compare_keyed.py: a difference of each kind must be reported ---


def make_outputs(root: Path, n_days: int = 20) -> Path:
    """A minimal output folder with every table compare_keyed.py reads."""
    days = pd.bdate_range("2024-01-01", periods=n_days)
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
    daily = pd.DataFrame({"date": days, "v": [0.1 * i for i in range(n_days)]})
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


def compare(
    base: Path, other: Path, *options: str, cut: str = CUT
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(HERE / "research/compare_keyed.py"), str(base), str(other)]
    return subprocess.run([*command, cut, *options], capture_output=True, text=True)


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


@pytest.mark.parametrize(("visible", "labels"), [(1, 0), (6, 0), (7, 1), (8, 2)])
def test_only_labels_known_by_the_cut_are_compared(
    visible: int, labels: int, tmp_path: Path
) -> None:
    """Horizon 5 of 10 sessions: the label of session t ends at t + 6, so 7 must be visible."""
    for name in ("a", "b"):
        make_outputs(tmp_path / name, n_days=10)
    path = tmp_path / "b/diag7/tables/daily_ic.csv"
    table = pd.read_csv(path)
    table.loc[labels:, "v"] += 1.0  # only labels that are not known yet differ
    table.to_csv(path, index=False)
    cut = str(pd.bdate_range("2024-01-01", periods=10)[visible - 1].date())
    done = compare(tmp_path / "a", tmp_path / "b", cut=cut)
    if labels:
        assert f"same diag7/daily_ic.csv: {labels} rows" in done.stdout
        assert f"same diag7/quantile_returns.csv: {labels} rows" in done.stdout
    else:
        assert "DIFF diag7/daily_ic.csv: no comparable row up to the cut" in done.stdout
        assert "DIFF diag7/quantile_returns.csv: no comparable row up to the cut" in done.stdout
        assert done.returncode == 1


# The columns yahoo/compare_y.py compares, which the small tables lack.
YAHOO_DAILY = (
    "equity cash traded_notional commission_cost spread_cost impact_cost borrow_cost n_rejected "
    "n_clipped return gross_return benchmark_return"
).split()
YAHOO_TRADES = "notional commission spread impact participation".split()


@pytest.mark.parametrize("script", ["perturb/compare.py", "yahoo/compare_y.py"])
@pytest.mark.parametrize(("visible", "labels"), [(6, 0), (7, 1)])
def test_the_first_comparers_stop_without_a_known_label(
    script: str, visible: int, labels: int, tmp_path: Path
) -> None:
    source = HERE / "research" / script
    exprs = (source.parent / "exprs.txt").read_text(encoding="utf-8")
    (tmp_path / "exprs.txt").write_text(exprs, encoding="utf-8")
    n = len(exprs.split("\n")) - 1
    for name in ("out_YO", "out_Y1", "out_Y2"):
        root = make_outputs(tmp_path / name, n_days=10)
        for i in range(2, n + 1):
            shutil.copytree(root / "sig1", root / f"sig{i}")
        for i in {n + 1, n + 2} - {7}:
            shutil.copytree(root / "diag7", root / f"diag{i}")
        for table, columns in (("daily", YAHOO_DAILY), ("trades", YAHOO_TRADES)):
            path = root / f"eval/tables/{table}.csv"
            pd.read_csv(path).assign(**dict.fromkeys(columns, 1.0)).to_csv(path, index=False)
    cut = str(pd.bdate_range("2024-01-01", periods=10)[visible - 1].date())
    folders = [tmp_path / "out_YO", tmp_path / "out_Y1"] if "perturb" in script else [tmp_path]
    command = [sys.executable, str(source), *map(str, folders), cut]
    done = run(command, tmp_path)
    assert (f"no label is known by {cut}" in done.stderr) == (labels == 0), done.stderr
    assert ("labels known by" in done.stdout) == (labels > 0)
    if labels:
        assert done.returncode == 0, done.stdout
        path = tmp_path / "out_Y1/eval/tables/daily.csv"
        pd.read_csv(path).assign(equity=2.0).to_csv(path, index=False)
        done = run(command, tmp_path)
        assert done.returncode == 1 and "PROBLEMS: 1" in done.stdout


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
