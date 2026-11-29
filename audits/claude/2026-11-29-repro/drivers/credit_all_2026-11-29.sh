#!/bin/bash
# Credits each list in $W/s8/credit/<lens>.<status>.txt to the coverage map (rule 31: saved driver), repo audit 2026-11-29.
set -euo pipefail
OUT="$1"; W="$2"; TOOLS="$3"
declare -A REASON=(
 [config]="s2 config checks: uv lock --check, pyproject consistency, CI pins/permissions/triggers (lens C8: setup-uv unpinned in ci.yml)"
 [ci-parity]="s2/s3 local jobs vs GitHub CI run 45452913021 on c6c7191 (drift none); extra check C7 (editable invest-data in the component venvs)"
 [tests-run]="s3 full suite on 3.11 and 3.13 with branch coverage, wheels and independent installs, hash-seed repeat"
 [test-quality]="s6 slice read in full (check_closed_sets.py, mining conftest/test_cli/test_coverage_mining/test_diagnostics, evaluation conftest, two data-preparation coverage tests) and the AST count of bare pytest.raises"
 [deep-read]="s6 exploitation regions behind the open places, the GPT findings and #59 (diff read in full) plus the random draw output_collection.py and the whole-file reads of the slice's configs and scripts"
 [saved-results]="s4 replay of the committed run record at c6f2961 and at main c6c7191 (compare_record.py; delta against 2026-11-22)"
 [workflow]="s2/s4/s5 workflow scripts run and read (historical_workflow.sh replays, synthetic_workflow.sh benchmark cases, the example config)"
 [benchmark]="s5 benchmark cases synth-S/M/L/XL, formats csv/sqlite/parquet, real-replay (fingerprint 53ec6ac9cb4d)"
 [bug-hunt-deep-pass]="bug hunt reports 2026-11-23 (data-mining-framework), 11-24 (strategy-evaluation), 11-25 (scripts, root tests, docs) name these as deep-passed (read-only); 11-26 and 11-27 did not run"
 [docs-audit]="docs audit 2026-11-28 report: named docs read (partially_reviewed), every other Markdown file covered by its link check (checked_automatically) (read-only)"
 [cross-check]="s7 mirror-on-main comparison: docs/audits/claude on main equals the 2026-11-08 mirror"
)
for f in "$W"/s8/credit/*.txt; do
  b=$(basename "$f" .txt); lens=${b%%.*}; status=${b#*.}
  python3 -I "$TOOLS/coverage_map.py" credit --map "$OUT/coverage-map.json" --date 2026-11-29 \
    --run-id repo-audit-2026-11-29 --status "$status" --lens "$lens" --reason "${REASON[$lens]}" --from-file "$f"
done
