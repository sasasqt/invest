#!/usr/bin/env bash
# Repo audit 2026-11-29, step 6: run this run's saved checks C1-C8 (twice where deterministic and cheap),
# outputs to $W/checks/<name>.run<i>.txt, exit codes to $W/checks/checks.log. Run from $S/tmpchk (never from a
# data folder). Saved as a driver under OUT/2026-11-29-repro/drivers/ in step 8 (rule 31 e).
set -u
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
C=$W/checks
PY=$S/main/.venv/bin/python
CFG=$S/main/strategy-evaluation/examples/quantile_long_short.json
mkdir -p $S/tmpchk; cd $S/tmpchk
log(){ echo "$(date -u +%FT%TZ) $*" >> $C/checks.log; }
r2(){ local name=$1; shift; for i in 1 2; do "$@" > $C/$name.run$i.txt 2>&1; log "$name run$i rc=$?"; done; }
r1(){ local name=$1; shift; "$@" > $C/$name.run1.txt 2>&1; log "$name run1 rc=$?"; }
log "start"
# C8 configuration: setup-uv steps without version:
r2 c8_lens_ci_tool_versions_pinned python3 -I $C/lens_ci_tool_versions_pinned.py $S/main/.github/workflows/ci.yml $S/main/.github/workflows/audit-runtime.yml
# C3 open place: chronological_split embargo properties (600 seeded cases)
r2 c3_op_chronological_split_embargo $PY -I $C/op_chronological_split_embargo.py
# C1 open place: impact after a zero-volume stretch (liquidity coefficient read back from trade rows)
r2 c1_op_zero_volume_impact_after_resume $PY -I $C/op_zero_volume_impact_after_resume.py
# C2 open place: NaN-volume fill session (bundle route + Python API)
rm -rf $S/tmpchk/c2; r2 c2_op_nan_volume_fill_session $PY -I $C/op_nan_volume_fill_session.py $S/tmpchk/c2
# C4 GPT cross-check GA-2026-11-28-1 control
rm -rf $S/tmpchk/c4; r2 c4_ga_2026_11_28_1_nonfinite_json_control $PY -I $C/ga_2026_11_28_1_nonfinite_json_control.py $S/main $S/tmpchk/c4
# C6 lens: closed-set and type boundary values through invest-eval run (16 cases on synth-M)
rm -rf $S/tmpchk/c6; r1 c6_lens_component_boundary_values $PY -I $C/lens_component_boundary_values.py $S/bench/synth-M/data/market $S/bench/synth-M/signals $CFG $S/main/.venv/bin $S/tmpchk/c6
# C5 lens: artifacts across code revisions (c6f2961 <-> c6c7191)
rm -rf $S/s6/xver; r1 c5_lens_cross_version_artifacts bash $C/lens_cross_version_artifacts.sh $S/rec $S/main $S/replay-rec $S/replay-main $S/bench/synth-M $S/s6/xver $CFG
# C7 step-3 extra: component venv installs invest-data editable (as ci.yml independent-install does)
r1 c7_editable_mining bash $C/ra_component_venv_installs_contract_package_editable.sh $S/main data-mining-framework $S/tmpchk/venv-c7-mining /usr/bin/python3.11
r1 c7_editable_eval bash $C/ra_component_venv_installs_contract_package_editable.sh $S/main strategy-evaluation $S/tmpchk/venv-c7-eval /usr/bin/python3.11
r1 c7_editable_dataprep bash $C/ra_component_venv_installs_contract_package_editable.sh $S/main data-pipeline/data-preparation $S/tmpchk/venv-c7-dataprep /usr/bin/python3.11
# worktree hygiene
git -C $S/main status --porcelain > $C/git_status_main_after_checks.txt 2>&1; log "git status main lines=$(wc -l < $C/git_status_main_after_checks.txt)"
git -C $S/rec status --porcelain > $C/git_status_rec_after_checks.txt 2>&1; log "git status rec lines=$(wc -l < $C/git_status_rec_after_checks.txt)"
log "done"
echo done > $C/checks.status
