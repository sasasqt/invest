#!/usr/bin/env bash
# Run the mining and evaluation CLIs on one set of bundles (DATA dir holds market/,
# universe/, fundamentals/) into OUT. SIG_FOR_EVAL optionally names a signals bundle to
# backtest instead of the one exported here (to isolate the engine from the signals).
set -euo pipefail
DATA="$1"; OUT="$2"; SIG_FOR_EVAL="${3:-}"
B=${INVEST:?set INVEST to an invest checkout at eb64ad8}/.venv/bin
CFG=${INVEST:?set INVEST to an invest checkout at eb64ad8}/strategy-evaluation/examples/quantile_long_short.json
# Changed on 2027-01-01 (INV-PR61-002): the inputs are checked, OUT must not exist yet, and a
# failed command in the background stops the run.
for need in "$DATA"/{market,universe,fundamentals} "${SIG_FOR_EVAL:-$DATA}" "$CFG"; do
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
  "$B"/invest-mine freeze --expr "$expr" --horizon 5 --out "$OUT/f$i.json" > /dev/null
  "$B"/invest-mine export --data "$DATA/market" --universe "$DATA/universe" \
    --fundamentals "$DATA/fundamentals" --factor "$OUT/f$i.json" --out "$OUT/sig$i" > /dev/null & pids+=($!)
done < "$(dirname "$0")/exprs.txt"
for expr in "cs_rank(fund_book_to_price)" "close / delay(close, 5) - 1"; do
  i=$((i+1))
  "$B"/invest-mine evaluate --data "$DATA/market" --universe "$DATA/universe" \
    --fundamentals "$DATA/fundamentals" --expr "$expr" --horizon 5 --orientation -1 \
    --min-cross-section 10 --out "$OUT/diag$i" > /dev/null & pids+=($!)
done
finish
SIG="${SIG_FOR_EVAL:-$OUT/sig1}"
"$B"/invest-eval run --data "$DATA/market" --signals "$SIG" --universe "$DATA/universe" \
  --config "$CFG" --no-scenarios --out "$OUT/eval" > /dev/null & pids+=($!)
"$B"/invest-eval quantiles --data "$DATA/market" --signals "$SIG" --universe "$DATA/universe" \
  --config "$CFG" --out "$OUT/quant" > /dev/null & pids+=($!)
finish
echo "done $OUT"
