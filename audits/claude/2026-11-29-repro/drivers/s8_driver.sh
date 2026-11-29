#!/usr/bin/env bash
# Step 8 driver (repo audit 2026-11-29), in the live file's write order: 1 saved checks, 2 findings.md, 3 hunt rows (none:
# no new defect), 4 recommendations.md and handoffs.md (no new handoff), cross-check rows, overlap rows, 5 coverage credits
# and render, 6 mirror, validation.csv copy and report tables. The report (Opus helper draft, read back) and state.json
# follow separately (s8_finish.sh). Idempotence: each ledger step asserts it has not run (apply_ledger_updates refuses a
# duplicate new ID; overlap_rows refuses a second set of rows for the date).
set -euo pipefail
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
OUT=$S/audits/audits/claude
TOOLS=/mnt/project-files/review/repo-audit/tools
HUNT=/mnt/project-files/review/bug-hunt
log(){ echo "$(date -u +%FT%TZ) $*" | tee -a $W/s8/s8_driver.log; }
log "s8 start"
# 8.1 saved checks (no confirmed defect this run, so nothing goes to HUNT/2026-11-29-repro/)
R=$OUT/2026-11-29-repro; mkdir -p $R/drivers $R/drivers/credit
cp $W/checks/*.py $W/checks/*.sh $R/
cp $W/tests/s3_driver.sh $W/tests/s3_job.sh $W/tests/s3_validation.py $W/s4/s4_delta.py $R/drivers/
cp $S/s5_driver.sh $S/s6_lenses.sh $S/reruns.sh $S/s6_checks.sh $R/drivers/
cp $S/scripts/formats_case.sh $R/drivers/ 2>/dev/null || true
cp $W/s8/*.py $W/s8/*.sh $W/s8/*.json $R/drivers/ ; cp $W/s8/credit/*.txt $R/drivers/credit/
cp $W/review1.md $R/review1.md
cp $S/helpers/reviewer2/REPORT.md $R/reviewer2_report.md
cp $S/helpers/reviewer2/PROMPT.md $R/drivers/reviewer2_prompt.md
cp $S/helpers/report/BRIEF.md $R/drivers/report_brief.md; cp $S/helpers/report/FACTS.md $R/drivers/report_facts.md
rm -f $R/drivers/s8_driver.log
log "8.1 saved checks copied: $(ls $R | wc -l) entries, $(ls $R/drivers | wc -l) drivers"
# 8.2 findings.md
python3 -I $W/s8/apply_ledger_updates.py $OUT/findings.md $W/s8/updates_findings.json | tee -a $W/s8/s8_driver.log
# 8.3 hunt rows: none (no confirmed defect of repository code this run); open-bugs.md untouched
log "8.3 hunt rows: none added (RA-2026-11-29-1 is CI configuration, not a defect)"
# 8.4 recommendations.md (handoffs.md: no new row, no open row to refresh)
python3 -I $W/s8/apply_ledger_updates.py $OUT/recommendations.md $W/s8/updates_recommendations.json | tee -a $W/s8/s8_driver.log
test "$(grep -c '^| HO-' $OUT/handoffs.md)" = "0" && log "8.4 handoffs.md: no rows (no row met every gate condition)"
python3 -I $W/s8/cross_check_rows.py $OUT/cross-check.md | tee -a $W/s8/s8_driver.log
python3 -I $W/s8/overlap_rows.py $OUT $W | tee -a $W/s8/s8_driver.log
python3 -I $W/s8/routes_counts.py $OUT $W/s8/routes_counts.json | tee -a $W/s8/s8_driver.log
# 8.5 coverage credits and render
cp $OUT/coverage-map.json $W/s8/coverage-map.before-credits.json
bash $W/s8/credit_all_2026-11-29.sh $OUT $W $TOOLS > $W/s8/credit.log 2>&1; log "8.5 credits: $(grep -c '' $W/s8/credit.log) lines (credit.log)"
python3 -I $TOOLS/coverage_map.py render --map $OUT/coverage-map.json --date 2026-11-29 --out $OUT/coverage-map.md | tee -a $W/s8/s8_driver.log
python3 -I $W/s8/split_and_share_2026-11-29.py $S/main $OUT/state.json $OUT/coverage-map.json $W/s6/gpt_coverage.csv $W/s8/ls_files.txt $W "${CONF_EXPLOIT:-1}" "${CONF_EXPLORE:-0}" > $W/s8/split_and_share.out 2>&1; log "split: $(grep 'realized split' $W/s8/split_and_share.out)"; grep "tracked" $W/s8/split_and_share.out | tee -a $W/s8/s8_driver.log
# 8.6 mirror, validation.csv copy, report tables
GPTF=$W/s8/gpt_findings.md; git -C /home/user/invest show origin/gpt/repo-audits:audits/gpt/findings.md > $GPTF
PARENT=$(git -C $S/audits rev-parse --short HEAD)
python3 -I $W/s8/gen_mirror.py $OUT $W/s8/mirror_facts.json $GPTF $PARENT | tee -a $W/s8/s8_driver.log
cp $W/validation.csv $OUT/2026-11-29-validation.csv
python3 -I $W/s8/gen_report_tables_2026-11-29.py $OUT $W > $W/s8/report_tables.md; log "report tables: $(grep -c '' $W/s8/report_tables.md) lines"
cp $W/s8/*.json $W/s8/*.out $R/drivers/ 2>/dev/null || true
git -C $S/audits status --porcelain | sed 's/^/  /' | head -40 | tee -a $W/s8/s8_driver.log
log "s8 driver done (report and state.json follow)"
