#!/usr/bin/env bash
# K8 remainder (not R2-1, its first label): invest-eval run accepts --n-trials below the signals' recorded n_trials
# when the signals carry no factor_evidence (search factor exported with --factor).
# Changed on 2026-12-31 and 2027-01-01 (INV-PR61-002): OUT and INVEST are resolved to absolute
# folders, every path hangs off them, a failed step stops the run, and the results go to a
# folder that must not exist yet. The commands and what they print are those of 2026-11-18.
set -euo pipefail
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
B=$INVEST/.venv/bin
CFG=$INVEST/strategy-evaluation/examples/quantile_long_short.json
D=$R/syn
W=$R/r1/out
for need in "$D/market" "$D/universe" "$D/search/factors/f_f4031d273d5d.json" "$CFG" "$B/invest-eval"; do
  [[ -e "$need" ]] || { echo "missing $need: run the \$OUT/syn setup in the evidence index first" >&2; exit 1; }
done
mkdir -p -- "$R/r1"
mkdir -- "$W" || { echo "$W is not a new folder: nothing was run" >&2; exit 1; }
"$B/invest-mine" export --data "$D/market" --universe "$D/universe" \
  --factor "$D/search/factors/f_f4031d273d5d.json" --out "$W/signals" > /dev/null
"$B/invest-eval" run --data "$D/market" --signals "$W/signals" --universe "$D/universe" \
  --config "$CFG" --out "$W/eval_default" > /dev/null
code=0
"$B/invest-eval" run --data "$D/market" --signals "$W/signals" --universe "$D/universe" \
  --config "$CFG" --n-trials 1 --out "$W/eval_n1" > /dev/null || code=$?
echo "exit of --n-trials 1 run: $code  (expected: refusal, README.md:149)"
"$B/python" - "$W" <<'PY'
import json, sys
root = sys.argv[1]
print("signals metadata n_trials:", json.load(open(f"{root}/signals/manifest.json"))["metadata"]["n_trials"])
for d in ("eval_default", "eval_n1"):
    s = json.load(open(f"{root}/{d}/statistics.json"))["deflated_sharpe"]
    v = json.load(open(f"{root}/{d}/verdict.json"))["portfolio"]
    dsr_check = [c for c in v["checks"] if c["name"] == "deflated_sharpe"][0]
    print(f"{d}: n_trials={s['n_trials']} dsr={s['dsr']:.4f} check={dsr_check['status']} portfolio={v['status']} reasons={v['reasons']}")
PY
