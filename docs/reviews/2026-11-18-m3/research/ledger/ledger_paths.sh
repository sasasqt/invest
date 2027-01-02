#!/usr/bin/env bash
# Reserved-window and reuse paths through the CLIs on the synthetic market (2020-01-01..2022-11-15),
# with a new, temporary ledger. Prints each command's exit code and the key output.
set -u
# Changed on 2026-12-31 and 2027-01-01 (INV-PR61-002): both folders are resolved to absolute
# paths, the setup is checked, and the results go to a folder that must not exist yet.
# Since 2027-01-02 (INV-PR61-DOC-13) Python gets every path as an argument, never inside its code.
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P) || exit 1
B=$(CDPATH='' cd -- "$INVEST" && pwd -P)/.venv/bin || exit 1
D=$R/syn
W=$R/ledger/work
[[ -e "$D/market" && -e "$D/universe" && -e "$B/invest-mine" ]] || { echo "missing $D: run the \$OUT/syn setup first" >&2; exit 1; }
mkdir -p -- "$R/ledger" || exit 1
mkdir -- "$W" || { echo "$W is not a new folder: nothing was run" >&2; exit 1; }
L="$W/ledger.jsonl"
run() { echo "--- $*"; "$@" > "$W/last.out" 2>&1; echo "exit $?"; tail -3 "$W/last.out"; }
evidence() {
  "$B/python" - "$1" "$W/sig_$1/manifest.json" <<'PY'
import json, sys
e = json.load(open(sys.argv[2]))["metadata"]["factor_evidence"]
print(f"{sys.argv[1]} evidence:", e["confirmation_use"], e["status"], e["test_outcome"])
PY
}
run "$B/invest-mine" ledger reserve --ledger "$L" --start 2022-01-03 --note "test reservation"
run "$B/invest-mine" evaluate --data "$D/market" --expr "close / delay(close, 5) - 1" --ledger "$L" --out "$W/eval1"
run "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 --ledger "$L" --out "$W/s_overlap"
run "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 --confirm-start 2022-01-10 --ledger "$L" --out "$W/s_late"
run "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 --confirm-start 2022-01-03 --ledger "$L" --out "$W/s1"
run "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 --seed 1 --confirm-start 2022-01-03 --ledger "$L" --out "$W/s2"
run "$B/invest-mine" search --data "$D/market" --universe "$D/universe" --trials 10 --seed 1 --confirm-start 2022-01-03 --ledger "$L" --require-confirmatory --out "$W/s3"
run "$B/invest-mine" freeze --expr "ts_mean(returns, 10)" --horizon 1 --out "$W/f.json"
run "$B/invest-mine" confirm --data "$D/market" --universe "$D/universe" --factor "$W/f.json" --confirm-start 2022-01-03 --ledger "$L" --out "$W/c1"
run "$B/invest-mine" export --data "$D/market" --universe "$D/universe" --from-search "$W/s2" --out "$W/sig_s2"
evidence s2
run "$B/invest-mine" export --data "$D/market" --universe "$D/universe" --from-search "$W/s1" --out "$W/sig_s1"
evidence s1
echo "--- ledger entries:"
"$B/python" - "$L" <<'PY'
import json, sys
for l in open(sys.argv[1]):
    e = json.loads(l); print(e["kind"], e.get("window") or (e.get("development"), e.get("confirmation")), e.get("confirmation_use"), e.get("n_proposals"))
PY
