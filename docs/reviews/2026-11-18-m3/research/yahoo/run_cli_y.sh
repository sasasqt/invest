#!/usr/bin/env bash
set -euo pipefail
DATA="$1"; OUT="$2"
B=${INVEST:?set INVEST to an invest checkout at eb64ad8}/.venv/bin
CFG=${EVAL_CONFIG:?set EVAL_CONFIG to the eval-config.json that scripts/historical_workflow.sh wrote}
# Changed on 2027-01-01 (INV-PR61-002): the inputs are checked, OUT must not exist yet, and a
# failed command in the background stops the run.
for need in "$DATA/market" "$CFG"; do
  [[ -e "$need" ]] || { echo "missing $need: nothing was run" >&2; exit 1; }
done
mkdir -- "$OUT" || { echo "$OUT is not a new folder: nothing was run" >&2; exit 1; }
pids=()
trap 'kill $(jobs -p) 2> /dev/null || true' EXIT   # a failure stops the other commands too
finish() { local p; for p in "${pids[@]}"; do wait "$p"; done; pids=(); }
i=0
while IFS= read -r expr; do
  [[ -z "$expr" ]] && continue
  i=$((i+1))
  "$B"/invest-mine freeze --expr "$expr" --horizon 5 --orientation -1 --out "$OUT/f$i.json" > /dev/null
  "$B"/invest-mine export --data "$DATA/market" --factor "$OUT/f$i.json" --format parquet --out "$OUT/sig$i" > /dev/null & pids+=($!)
done < "$(dirname "$0")/exprs.txt"
for expr in "close / delay(close, 5) - 1" "cs_rank(dollar_volume)"; do
  i=$((i+1))
  "$B"/invest-mine evaluate --data "$DATA/market" --expr "$expr" --horizon 5 --orientation -1 \
    --min-cross-section 10 --out "$OUT/diag$i" > /dev/null & pids+=($!)
done
finish
"$B"/invest-eval run --data "$DATA/market" --signals "$OUT/sig1" --config "$CFG" --no-scenarios --out "$OUT/eval" > /dev/null & pids+=($!)
"$B"/invest-eval quantiles --data "$DATA/market" --signals "$OUT/sig1" --config "$CFG" --out "$OUT/quant" > /dev/null & pids+=($!)
finish
echo "done $OUT"
