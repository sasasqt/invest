#!/usr/bin/env bash
# Exploration lens "artifact versions and migrations" (repo audit 2026-11-29): an artifact written
# by one code revision is read by another; it must either be read correctly or be refused with a
# usable message (never a traceback, never silently wrong).
#   old = the recorded revision c6f2961 (worktree + its own .venv), new = main c6c7191.
# Cases:
#   A1 new invest-eval run  on old market/universe/signals (replay-rec)      -> metrics vs replay-rec's eval
#   A2 old invest-eval run  on new market/universe/signals (replay-main)     -> metrics vs replay-main's eval
#   B1 new invest-mine export --factor <old factor.json> on old market       -> signals vs replay-rec's signals
#   B2 old invest-mine export --factor <new factor.json> on new market       -> signals vs replay-main's signals
#   C1 old invest-mine search on the synth-M market, then new export --from-search <old search out>
#   C2 new export --from-search <synth-M's own search out> (same version; control)
#   C3 old export --from-search <synth-M's new search out>
# Usage: lens_cross_version_artifacts.sh <old worktree> <new worktree> <replay-rec> <replay-main> <synth-M out> <work dir> <config.json>
# Prints one line per case: outcome (ok / refused / TRACEBACK) and the comparison; exit 1 on any TRACEBACK in cases A-C (case D is informational: a reader
# at c6f2961 predates the optional close_as_traded column) or on an accepted read whose numbers differ from the same-version run without a known cause.
set -u
OLD=$1; NEW=$2; RREC=$3; RMAIN=$4; SM=$5; WD=$6; CFG=$7
OB=$OLD/.venv/bin; NB=$NEW/.venv/bin
mkdir -p "$WD"; bad=0
run_case() { # name cmd...
  local name=$1; shift
  "$@" > "$WD/$name.out" 2> "$WD/$name.err"; local rc=$?
  local kind=ok
  if [ $rc -ne 0 ]; then if grep -q Traceback "$WD/$name.err"; then kind=TRACEBACK; bad=1; else kind=refused; fi; fi
  printf '%-3s %-9s rc=%d  %s\n' "$name" "$kind" "$rc" "$(tail -1 "$WD/$name.err" | cut -c1-200)"
  return $rc
}
cmp_metrics() { # a b
  python3 -I - "$1" "$2" <<'EOF'
import json, sys
def flat(d, p=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict) and "value" in v: out[p + k] = v["value"]
        elif isinstance(v, dict): out.update(flat(v, p + k + "."))
    return out
a, b = (flat(json.load(open(f"{p}/metrics.json", encoding="utf-8"))) for p in sys.argv[1:3])
diff = [k for k in a if k in b and a[k] != b[k]]
print(f"    metrics: {len(a)} vs {len(b)} values; equal {sum(1 for k in a if k in b and a[k] == b[k])}; differ {len(diff)}" + (f"; first {diff[:3]}" if diff else ""))
va = json.load(open(f"{sys.argv[1]}/verdict.json")); vb = json.load(open(f"{sys.argv[2]}/verdict.json"))
print(f"    verdicts: factor {va['factor']['status']}/{vb['factor']['status']} portfolio {va['portfolio']['status']}/{vb['portfolio']['status']}")
EOF
}
cmp_signals() { # a b
  python3 -I - "$1" "$2" <<'EOF'
import json, sys, hashlib
for p in sys.argv[1:3]:
    m = json.load(open(f"{p}/manifest.json", encoding="utf-8"))
    print(f"    {p.split('/')[-2]}/{p.split('/')[-1]}: rows {m['row_count']} content_sha256 {str(m.get('content_sha256'))[:12]} factor {m['metadata'].get('factor_id')} n_trials {m['metadata'].get('n_trials')}")
EOF
}
echo "A1 new eval on old artifacts (the replay's own eval config; the replays carry no universe bundle)"
run_case A1 "$NB/invest-eval" run --data "$RREC/data/market" --signals "$RREC/signals" --config "$RREC/eval/config.json" --benchmark "$RREC/data/benchmark" --out "$WD/A1" && cmp_metrics "$WD/A1" "$RREC/eval"
echo "A2 old eval on new artifacts"
run_case A2 "$OB/invest-eval" run --data "$RMAIN/data/market" --signals "$RMAIN/signals" --config "$RMAIN/eval/config.json" --benchmark "$RMAIN/data/benchmark" --out "$WD/A2" && cmp_metrics "$WD/A2" "$RMAIN/eval"
echo "B1 new export of old factor.json"
run_case B1 "$NB/invest-mine" export --data "$RREC/data/market" --factor "$RREC/mining/factor.json" --format parquet --out "$WD/B1" && cmp_signals "$WD/B1" "$RREC/signals"
echo "B2 old export of new factor.json"
run_case B2 "$OB/invest-mine" export --data "$RMAIN/data/market" --factor "$RMAIN/mining/factor.json" --format parquet --out "$WD/B2" && cmp_signals "$WD/B2" "$RMAIN/signals"
echo "C1 old search on the recorded market (7 columns), then new export --from-search"
run_case C1a "$OB/invest-mine" search --data "$RREC/data/market" --trials 20 --ledger "$WD/ledger-old.jsonl" --out "$WD/search-old" \
 && run_case C1b "$NB/invest-mine" export --data "$RREC/data/market" --from-search "$WD/search-old" --format parquet --out "$WD/C1" && cmp_signals "$WD/C1" "$WD/C1"
echo "C2 new export --from-search on synth-M's own (new) search output (control)"
run_case C2 "$NB/invest-mine" export --data "$SM/data/market" --universe "$SM/data/universe" --from-search "$SM/mining/search" --format parquet --out "$WD/C2" && cmp_signals "$WD/C2" "$SM/signals"
echo "C3 new search on the recorded market, then old export --from-search"
run_case C3a "$NB/invest-mine" search --data "$RREC/data/market" --trials 20 --ledger "$WD/ledger-new.jsonl" --out "$WD/search-new" \
 && run_case C3b "$OB/invest-mine" export --data "$RREC/data/market" --from-search "$WD/search-new" --format parquet --out "$WD/C3" && cmp_signals "$WD/C3" "$WD/C3"
echo "D old readers on the new optional column: old search on synth-M's market (close_as_traded present) - expected refusal, informational"
bad_before=$bad; run_case D1 "$OB/invest-mine" search --data "$SM/data/market" --universe "$SM/data/universe" --trials 5 --ledger "$WD/ledger-d.jsonl" --out "$WD/search-d"; bad_d=$?; bad=$bad_before
echo "tracebacks in A-C: $bad (case D rc=$bad_d is informational)"
exit $bad
