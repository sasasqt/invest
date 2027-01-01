#!/usr/bin/env bash
# (1) invest-eval never compares the signals' market with --data: signals exported on
#     synthetic-7 run on synthetic-8 (other id, other prices) with exit 0, no warning about the
#     market (the one warning is about a missing closing price), and the
#     factor's confirmation_passed beside the portfolio verdict; the eval manifest records the
#     signals' metadata but not their market id, so the record cannot show it either.
# (2) the documented synthetic workflow mines/confirms at horizon 1 (search default) and
#     evaluates with rebalance_every 5; nothing compares horizon_days with the holding period.
set -euo pipefail
# Changed on 2026-12-31 and 2027-01-01 (INV-PR61-002): both folders are resolved to absolute
# paths, the setup is checked, and the results go to paths that must not exist yet.
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
W=$R/work   # syn7, uni7, syn8, uni8, search7, sig7 made by the $OUT/work setup in the evidence index
B=$INVEST/.venv/bin
CFG=$INVEST/strategy-evaluation/examples/quantile_long_short.json
[[ -e "$W/sig7" && -e "$W/syn8" && -e "$W/uni8" && -e "$CFG" ]] || { echo "missing $W: run the \$OUT/work setup first" >&2; exit 1; }
X=$W/x_eval_on8
for made in "$X" "$X.stdout" "$X.stderr"; do
  [[ ! -e "$made" ]] || { echo "$made is not a new folder or file: nothing was run" >&2; exit 1; }
done
"$B/invest-eval" run --data "$W/syn8" --universe "$W/uni8" --signals "$W/sig7" --config "$CFG" --out "$X" > "$X.stdout" 2> "$X.stderr"; echo "exit=$?"
cat "$X.stdout"; echo "stderr bytes: $(wc -c < "$X.stderr")"
"$B/python" - "$W" <<'PY'
import json, sys
w = sys.argv[1]
sig = json.load(open(f"{w}/sig7/manifest.json"))
ev = json.load(open(f"{w}/x_eval_on8/manifest.json"))
print("signals provenance market_dataset_id:", sig["provenance"]["market_dataset_id"])
print("eval --data id:", ev["market_dataset"]["id"])
print("eval manifest keys under signals:", sorted(ev["signals"]), "-> market id of the signals recorded:",
      "market_dataset_id" in json.dumps(ev["signals"]))
print("eval warnings:", ev["warnings"])
print("expected: refusal or at least a warning that the signals were scored on synthetic-7, not synthetic-8")
v = json.load(open(f"{w}/x_eval_on8/verdict.json"))
cfg = json.load(open(f"{w}/x_eval_on8/config.json"))
print("(2) factor evidence horizon_days:", v["factor"]["horizon_days"], "| signals horizon_days:", sig["metadata"]["horizon_days"],
      "| backtest rebalance_every:", cfg["strategy"]["rebalance_every"], "| delay:", cfg["execution"]["delay"])
PY
grep -c -i "horizon" "$X/report.md" | sed 's/^/report.md lines mentioning horizon: /' || true
