#!/usr/bin/env bash
# Control for r1_signals_market_and_horizon.sh: the same signals (scored on synthetic-7)
# evaluated on the market they were scored on, with the same config, then on synthetic-8.
# Needs the $OUT/work setup of the evidence index. Written on 2026-12-31 for the ChatGPT
# review of #61 (INV-PR61-DOC-05).
set -euo pipefail
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
B=$INVEST/.venv/bin
W=$R/work
CFG=$INVEST/strategy-evaluation/examples/quantile_long_short.json
[[ -e "$W/sig7" && -e "$W/syn7" && -e "$W/syn8" ]] || { echo "missing $W: run the \$OUT/work setup first" >&2; exit 1; }
for m in 7 8; do
  rm -rf -- "$W/control_on$m"
  "$B/invest-eval" run --data "$W/syn$m" --universe "$W/uni$m" --signals "$W/sig7" \
    --config "$CFG" --out "$W/control_on$m" > "$W/control_on$m.stdout"
  "$B/python" - "$W" "$m" <<'PY'
import json, sys
w, m = sys.argv[1:]
out = json.load(open(f"{w}/control_on{m}.stdout"))
ev = json.load(open(f"{w}/control_on{m}/manifest.json"))
print(f"signals of synthetic-7 on {ev['market_dataset']['id']}: net CAGR {out['cagr']:.4f}, Sharpe {out['sharpe']:.2f}, "
      f"factor_status {out['factor_status']}")
print("  warnings:", ev["warnings"] or "none")
PY
done
