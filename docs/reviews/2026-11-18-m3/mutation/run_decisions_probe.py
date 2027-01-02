"""Runs `causality_decisions_probe.py` and `causality_variant_probe.py` on the checkout's code
and on copies of it with mutant M2 or M3 applied, and prints each test's outcome.

Usage: OUT=<scratch folder> INVEST=<checkout of eb64ad8> python run_decisions_probe.py
Writes to $OUT/mutation, which must not exist yet. Written on 2026-12-31 for the ChatGPT
review of #61 (INV-PR61-DOC-02).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from mutants import MUTANTS

HERE = Path(__file__).resolve().parent
SOURCES = (
    "data-pipeline/data-preparation/src",
    "data-mining-framework/src",
    "strategy-evaluation/src",
)
PROBES = ("causality_decisions_probe.py", "causality_variant_probe.py")
TITLES = {
    "": "eb64ad8, unchanged",
    "M2": "mutant M2 (liquidity one session ahead)",
    "M3": "mutant M3 (scores one session ahead)",
}


def main() -> int:
    if not os.environ.get("OUT") or not os.environ.get("INVEST"):
        sys.exit("set OUT to a scratch folder and INVEST to an invest checkout at eb64ad8")
    invest = Path(os.environ["INVEST"]).resolve(strict=True)
    scratch = Path(os.environ["OUT"]).resolve(strict=True) / "mutation"
    if os.pathsep in str(scratch):
        # PYTHONPATH would be split there, and the tests would import the unchanged checkout.
        sys.exit(f"the path of OUT must not hold {os.pathsep!r}: {scratch}")
    scratch.mkdir()
    edits = {mutant[0]: mutant[1:4] for mutant in MUTANTS}
    for name, title in TITLES.items():
        copy = scratch / (name or "clean")
        for source in SOURCES:
            shutil.copytree(invest / source, copy / source)
        if name:
            rel, old, new = edits[name]
            text = (copy / rel).read_text(encoding="utf-8")
            assert text.count(old) == 1, (name, rel)
            (copy / rel).write_text(text.replace(old, new), encoding="utf-8")
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(copy / s) for s in SOURCES)}
        command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts="]
        tests = [str(HERE / probe) for probe in PROBES]
        done = subprocess.run(
            [*command, "-v", "--tb=no", *tests], cwd=copy, env=env, capture_output=True, text=True
        )
        print(f"== {title}")
        for probe, test, outcome in re.findall(
            r"([a-z_]+\.py)::(\S+) (PASSED|FAILED|ERROR)", done.stdout
        ):
            print(f"{probe}::{test} {outcome}")
        if done.returncode not in (0, 1) or not done.stdout:
            print(done.stdout[-2000:], done.stderr[-2000:], file=sys.stderr)
            return done.returncode or 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
