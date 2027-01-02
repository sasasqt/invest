#!/usr/bin/env bash
# Control for r1_signals_market_and_horizon.sh: the same signals (scored on synthetic-7), config
# and universe bundle, evaluated first on the market they were scored on and then on
# synthetic-8, so that only the market differs. A third run also swaps the universe, which is
# the pair the script above evaluates. Needs the $OUT/work setup of the evidence index.
# Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-05); the run that holds the
# universe fixed was added on 2027-01-01 (INV-PR61-DOC-08), with a results folder that must not
# exist yet (INV-PR61-002).
set -euo pipefail
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
B=$INVEST/.venv/bin
W=$R/work
CFG=$INVEST/strategy-evaluation/examples/quantile_long_short.json
for need in "$W"/{sig7,syn7,syn8,uni7,uni8} "$CFG"; do
  [[ -e "$need" ]] || { echo "missing $need: run the \$OUT/work setup first" >&2; exit 1; }
done
C=$W/control
mkdir -- "$C" || { echo "$C is not a new folder: nothing was run" >&2; exit 1; }
for pair in "7 7" "8 7" "8 8"; do
  read -r market universe <<< "$pair"
  run=$C/syn$market-uni$universe
  args=(--data "$W/syn$market" --universe "$W/uni$universe" --signals "$W/sig7" --config "$CFG")
  printf '%s\n' "${args[@]}" > "$run.args"   # what was passed; no run manifest names the universe
  "$B/invest-eval" run "${args[@]}" --out "$run" > "$run.stdout"
done
"$B/python" - "$C" <<'PY'
import json, sys
c = sys.argv[1]
load = lambda path: json.load(open(path))
inputs = {}
for market, universe in ((7, 7), (8, 7), (8, 8)):
    run = f"{c}/syn{market}-uni{universe}"
    out, ev = load(f"{run}.stdout"), load(f"{run}/manifest.json")
    args = open(f"{run}.args").read().splitlines()
    passed = load(args[args.index("--universe") + 1] + "/manifest.json")
    inputs[market, universe] = {
        "signals": ev["signals"]["sha256"],
        "config": load(f"{run}/config.json"),
        "universe": passed["content_sha256"],
        "market": ev["market_dataset"]["sha256"],
    }
    print(f"signals of synthetic-7 on {ev['market_dataset']['id']} with {passed['dataset_id']}: "
          f"net CAGR {out['cagr']:.4f}, Sharpe {out['sharpe']:.2f}, factor_status {out['factor_status']}")
    print("  warnings:", ev["warnings"] or "none")
def changed(a, b):
    return [name for name in inputs[a] if inputs[a][name] != inputs[b][name]]
print("inputs that differ between the first two runs:", changed((7, 7), (8, 7)))
print("inputs that differ between the last two runs:", changed((8, 7), (8, 8)))
assert changed((7, 7), (8, 7)) == ["market"] and changed((8, 7), (8, 8)) == ["universe"]
PY
