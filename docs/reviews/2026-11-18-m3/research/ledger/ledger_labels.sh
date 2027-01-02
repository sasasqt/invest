#!/usr/bin/env bash
# The confirmation-use label and the reserved-window guard, with and without a ledger, on the
# synthetic market of the evidence index's $OUT/syn setup and a temporary ledger.
# Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-04).
set -euo pipefail
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
B=$INVEST/.venv/bin
D=$R/syn
W=$R/ledger/labels
[[ -e "$D/market" && -e "$D/universe" ]] || { echo "missing $D: run the \$OUT/syn setup first" >&2; exit 1; }
mkdir -p -- "$R/ledger"
mkdir -- "$W" || { echo "$W is not a new folder: nothing was run" >&2; exit 1; }
L=$W/ledger.jsonl
label() { # name, then the search options that differ
  local name=$1; shift
  "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 \
    --confirm-start 2022-01-03 "$@" --out "$W/$name" > /dev/null 2>&1
  "$B/invest-mine" export --data "$D/market" --universe "$D/universe" --from-search "$W/$name" \
    --out "$W/sig_$name" > /dev/null
  "$B/python" - "$W/sig_$name/manifest.json" "$name" <<'PY'
import json, sys
e = json.load(open(sys.argv[1]))["metadata"]["factor_evidence"]
print(f"{sys.argv[2]}: confirmation_use={e['confirmation_use']} status={e['status']} test_outcome={e['test_outcome']}")
PY
}
code() { # description, then a command: print its exit code
  local what=$1 rc=0; shift
  "$@" > /dev/null 2>&1 || rc=$?
  echo "$what: exit $rc"
}
"$B/invest-mine" ledger reserve --ledger "$L" --start 2022-01-03 --note "test reservation" > /dev/null
label without_ledger
label first_with_ledger --ledger "$L"
label second_with_ledger --seed 1 --ledger "$L"
"$B/invest-mine" evaluate --data "$D/market" --expr "returns" --ledger "$W/inspected.jsonl" \
  --out "$W/eval_inspected" > /dev/null 2>&1
label first_after_a_recorded_evaluate --ledger "$W/inspected.jsonl"
E="close / delay(close, 5) - 1"
# A fresh ledger, whose reservation is still unused; the one in $L was used by the first search.
"$B/invest-mine" ledger reserve --ledger "$W/unused.jsonl" --start 2022-01-03 --note "test reservation" > /dev/null
code "evaluate over the reserved window with --ledger, reservation unused" \
  "$B/invest-mine" evaluate --data "$D/market" --expr "$E" --ledger "$W/unused.jsonl" --out "$W/eval_ledger"
code "evaluate over the reserved window with --ledger, reservation used by a confirmation" \
  "$B/invest-mine" evaluate --data "$D/market" --expr "$E" --ledger "$L" --out "$W/eval_used"
code "evaluate over the reserved window without --ledger" \
  "$B/invest-mine" evaluate --data "$D/market" --expr "$E" --out "$W/eval_plain"
"$B/invest-mine" freeze --expr "$E" --horizon 1 --out "$W/f.json" > /dev/null
code "confirm without --ledger (a required option)" \
  "$B/invest-mine" confirm --data "$D/market" --factor "$W/f.json" --confirm-start 2022-01-03 --out "$W/c"
code "export over the reserved window (no --ledger option)" \
  "$B/invest-mine" export --data "$D/market" --factor "$W/f.json" --out "$W/sig_plain"
code "invest-eval run over the reserved window (no --ledger option)" \
  "$B/invest-eval" run --data "$D/market" --signals "$W/sig_plain" --no-scenarios --out "$W/run"
