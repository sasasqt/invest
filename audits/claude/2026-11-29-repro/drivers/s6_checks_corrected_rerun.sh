#!/usr/bin/env bash
# Repo audit 2026-11-29: re-run the three checks that were corrected after their first logged run (C1 verdict label, C4 missing
# figure, C6 fixtures) so checks.log carries an rc line for the corrected scripts; outputs *.corrected.run<i>.txt, compared with
# the saved run files (which already came from the corrected scripts). Same invocations as s6_checks.sh. Run from $S/tmpchk.
set -u
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
C=$W/checks
PY=$S/main/.venv/bin/python
CFG=$S/main/strategy-evaluation/examples/quantile_long_short.json
cd $S/tmpchk
log(){ echo "$(date -u +%FT%TZ) $*" >> $C/checks.log; }
r2c(){ local name=$1; shift; for i in 1 2; do "$@" > $C/$name.corrected.run$i.txt 2>&1; log "$name corrected re-run$i rc=$?"; done; }
r1c(){ local name=$1; shift; "$@" > $C/$name.corrected.run1.txt 2>&1; log "$name corrected re-run1 rc=$?"; }
log "corrected re-runs start: the C4 rc=1 lines at 00:29:09Z predate its correction (missing figure); the C1 and C6 lines above came from scripts corrected before that run; 'c5 rc=0' is the corrected C5 lens's rc, logged by hand after its run (the 00:30:23Z rc=1 was its first version)"
r2c c1_op_zero_volume_impact_after_resume $PY -I $C/op_zero_volume_impact_after_resume.py
rm -rf $S/tmpchk/c4; r2c c4_ga_2026_11_28_1_nonfinite_json_control $PY -I $C/ga_2026_11_28_1_nonfinite_json_control.py $S/main $S/tmpchk/c4
rm -rf $S/tmpchk/c6; r1c c6_lens_component_boundary_values $PY -I $C/lens_component_boundary_values.py $S/bench/synth-M/data/market $S/bench/synth-M/signals $CFG $S/main/.venv/bin $S/tmpchk/c6
for base in c1_op_zero_volume_impact_after_resume c4_ga_2026_11_28_1_nonfinite_json_control c6_lens_component_boundary_values; do
  if cmp -s $C/$base.run1.txt $C/$base.corrected.run1.txt; then log "$base corrected re-run1 identical to the saved $base.run1.txt"; else log "$base corrected re-run1 differs from the saved $base.run1.txt: $(diff $C/$base.run1.txt $C/$base.corrected.run1.txt | grep -c '^[<>]') lines"; fi
done
log "corrected re-runs done"
