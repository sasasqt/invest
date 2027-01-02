"""Apply each mutant to a copy of the checkout, run its named tests, then the wider set if it
survives.

Usage: MUTATION_REPO=<throwaway copy of eb64ad8> INVEST=<checkout of eb64ad8>
       MUTATION_OUT=<folder> python run_mutants.py [mutant ids; default all three batches]

Until 2027-01-02 each batch had its own copy of this script. Changed since the run of
2026-11-18, for the ChatGPT reviews of #61: absolute paths, because pytest runs inside the copy
(with a relative one it imported the unchanged checkout, and every mutant seemed to survive);
the results file is made before the run, so a second run with the same name stops; the tests
must pass on the unchanged copy first, and a run in which pytest does not start stops.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from applied import applied
from mutants import MUTANTS
from mutants2 import MUTANTS2
from mutants3 import MUTANTS3

SOURCES = (
    "data-pipeline/data-preparation/src",
    "data-mining-framework/src",
    "strategy-evaluation/src",
)
VERDICTS = {
    (1,): "killed by target",
    (0, 1): "SURVIVED target; killed by wider set",
    (0, 0): "SURVIVED target and wider set",
}

Edits = list[tuple[str, str, str]]
Record = dict[str, object]


def all_mutants() -> dict[str, tuple[Edits, list[str], list[str]]]:
    """Each mutant's edits, named tests and wider tests."""
    first = {
        name: ([(file, old, new)], tests, more) for name, file, old, new, tests, more in MUTANTS
    }
    return first | {name: (edits, tests, more) for name, edits, tests, more in MUTANTS2 + MUTANTS3}


def main(wanted: list[str]) -> None:
    mutants = all_mutants()
    if unknown := set(wanted) - set(mutants):
        sys.exit(f"no such mutant: {sorted(unknown)}")
    repo = Path(os.environ["MUTATION_REPO"]).resolve(strict=True)
    invest = Path(os.environ["INVEST"]).resolve(strict=True)
    if repo == invest:
        sys.exit("MUTATION_REPO must be a copy: the mutants are written into its files")
    if os.pathsep in str(repo):
        # PYTHONPATH would be split there, and the tests would import the unchanged checkout.
        sys.exit(f"the path of MUTATION_REPO must not hold {os.pathsep!r}: {repo}")
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join(str(repo / source) for source in SOURCES),
        "PATH": f"{invest}/.venv/bin{os.pathsep}{os.environ['PATH']}",
    }
    target_file = Path(os.environ["MUTATION_OUT"]) / f"results_{'_'.join(wanted) or 'all'}.json"
    try:
        results_file = target_file.open("x")
    except OSError as error:
        sys.exit(f"{error}: nothing was run")

    def run(edits: Edits, tests: list[str]) -> tuple[int, float, list[str]]:
        start = time.time()
        command = [str(invest / ".venv/bin/python"), "-m", "pytest", "-p", "no:cacheprovider"]
        with applied(repo, edits):
            done = subprocess.run(
                [*command, "-x", "-q", *tests], cwd=repo, env=env, capture_output=True, text=True
            )
        if done.returncode not in (0, 1) or not done.stdout:
            sys.exit(f"pytest did not run the tests: {done.stdout[-1500:]}{done.stderr[-1500:]}")
        return done.returncode, round(time.time() - start, 1), done.stdout.strip().splitlines()[-6:]

    clean: set[tuple[str, ...]] = set()
    results: list[Record] = []
    for name in wanted or mutants:
        edits, *sets = mutants[name]
        codes: list[int] = []
        record: Record = {"id": name, "edits": [file for file, _, _ in edits]}
        for label, tests in zip(("target", "wider"), sets, strict=True):
            if tuple(tests) not in clean and run([], tests)[0]:
                sys.exit(f"{' '.join(tests)} fails on the unchanged copy: nothing can be said")
            clean.add(tuple(tests))
            code, seconds, tail = run(edits, tests)
            record |= {label: tests, f"{label}_rc": code, f"{label}_s": seconds}
            record |= {f"{label}_tail": tail}
            codes.append(code)
            if code:
                break
        record["verdict"] = VERDICTS[tuple(codes)]
        print(json.dumps(record), flush=True)
        results.append(record)
    with results_file:
        json.dump(results, results_file, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
