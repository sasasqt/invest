"""Apply each mutant to the repo COPY, run its target tests, then the wider set if it survives."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from mutants3 import MUTANTS3 as MUTANTS

R = Path(__file__).resolve().parent.parent
# Changed on 2027-01-01: absolute paths, because pytest runs inside REPO. With a relative
# MUTATION_REPO it imported the unchanged checkout, and every mutant seemed to survive.
REPO = Path(os.environ["MUTATION_REPO"]).resolve(strict=True)  # a throwaway copy of eb64ad8
INVEST = Path(os.environ["INVEST"]).resolve(strict=True)
if REPO == INVEST:
    sys.exit("MUTATION_REPO must be a copy: the mutants are written into its files")
PY = str(INVEST / ".venv/bin/python")
env = dict(os.environ)
env["PYTHONDONTWRITEBYTECODE"] = "1"
env["PYTHONPATH"] = ":".join(
    str(REPO / p)
    for p in (
        "data-pipeline/data-preparation/src",
        "data-mining-framework/src",
        "strategy-evaluation/src",
    )
)
env["PATH"] = f"{INVEST}/.venv/bin:" + env["PATH"]
only = set(sys.argv[1:])
if unknown := only - {mutant[0] for mutant in MUTANTS}:
    sys.exit(f"no such mutant: {sorted(unknown)}")
# Changed on 2027-01-01 (INV-PR61-002): MUTATION_OUT is required and checked before the run.
target_file = Path(os.environ["MUTATION_OUT"]) / (
    "results3_" + ("_".join(sorted(only)) if only else "all") + ".json"
)
if target_file.exists() or not target_file.parent.is_dir():
    sys.exit(f"{target_file} exists or its folder does not: nothing was run")
results = []


def run(tests):
    t = time.time()
    p = subprocess.run(
        [PY, "-m", "pytest", "-p", "no:cacheprovider", "-x", "-q", *tests],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
    )
    return p.returncode, round(time.time() - t, 1), p.stdout[-1500:]


for mid, edits, target, wider in MUTANTS:
    if only and mid not in only:
        continue
    saved = {}
    for rel, old, new in edits:
        f = REPO / rel
        src = saved.get(f) or f.read_text(encoding="utf-8")
        saved.setdefault(f, src)
        cur = f.read_text(encoding="utf-8")
        assert cur.count(old) == 1, (mid, rel, cur.count(old))
        f.write_text(cur.replace(old, new), encoding="utf-8")
    try:
        rc, dt, out = run(target)
        rec = {
            "id": mid,
            "edits": [e[0] for e in edits],
            "target": target,
            "target_rc": rc,
            "target_s": dt,
            "target_tail": out.strip().splitlines()[-3:],
        }
        if rc == 1:
            rec["verdict"] = "killed by target"
        elif rc == 0:
            rc2, dt2, out2 = run(wider)
            rec.update(
                {
                    "wider": wider,
                    "wider_rc": rc2,
                    "wider_s": dt2,
                    "wider_tail": out2.strip().splitlines()[-6:],
                }
            )
            rec["verdict"] = (
                "SURVIVED target; killed by wider set"
                if rc2 == 1
                else ("SURVIVED target and wider set" if rc2 == 0 else f"wider rc {rc2}")
            )
        else:
            rec["verdict"] = f"target error rc {rc}"
    finally:
        for f, src in saved.items():
            f.write_text(src, encoding="utf-8")
    print(json.dumps(rec), flush=True)
    results.append(rec)
with target_file.open("x") as saved:
    json.dump(results, saved, indent=1)
