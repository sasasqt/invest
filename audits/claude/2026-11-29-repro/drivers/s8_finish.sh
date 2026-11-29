#!/usr/bin/env bash
# Step 8 finish (repo audit 2026-11-29): after the report OUT/2026-11-29.md exists (Opus draft read back and corrected by the run):
# copy report + recommendations to W, write state.json LAST, refresh the saved driver copies, then commit only audits/claude on
# branch claude/repo-audits and fetch/rebase/push (at most 4 retries, 2/4/8/16 s; never force; a rebase conflict aborts and stops).
set -euo pipefail
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
A=$S/audits; OUT=$A/audits/claude; R=$OUT/2026-11-29-repro
log(){ echo "$(date -u +%FT%TZ) $*" | tee -a $W/s8/s8_finish.log; }
log "finish start"
test -s $OUT/2026-11-29.md || { log "report missing"; exit 2; }
grep -q "^## Lessons" $OUT/2026-11-29.md || { log "report lacks the Lessons section"; exit 2; }
grep -q "<<" $OUT/2026-11-29.md && { log "report still has a <<slot>>"; exit 2; }
cp $OUT/2026-11-29.md $W/2026-11-29.md; cp $OUT/recommendations.md $W/recommendations.md
# state.json last
cp $OUT/state.json $W/s8/state.before.json
python3 -I $W/s8/update_state_2026-11-29.py $OUT/state.json $W/s8/split.json $W/s8/r2_outcome.json $W/s8/routes_counts.json | tee -a $W/s8/s8_finish.log
python3 -I -c "import json,sys; s=json.load(open('$OUT/state.json')); assert s['last_run_id']=='repo-audit-2026-11-29'; print('state.json valid; open places', len(s['open_places']))" | tee -a $W/s8/s8_finish.log
# refresh saved driver copies (scripts, inputs, briefs); logs stay in W
cp $W/s8/*.py $W/s8/*.sh $W/s8/*.json $R/drivers/; cp $W/s8/credit/*.txt $R/drivers/credit/
cp $S/helpers/report/BRIEF.md $R/drivers/report_brief.md; cp $S/helpers/report/FACTS.md $R/drivers/report_facts.md; cp $S/helpers/report/FORMAT.md $R/drivers/report_format.md
rm -f $R/drivers/s8_driver.log $R/drivers/s8_finish.log $R/drivers/state.before.json $R/drivers/coverage-map.before-credits.json
# commit: only audits/claude, none > 5 MB
cd $A
git add audits/claude
outside=$(git diff --cached --name-only | grep -v '^audits/claude/' || true); test -z "$outside" || { log "staged outside audits/claude: $outside"; exit 2; }
big=$(git diff --cached --name-only | while read -r f; do if [ -f "$f" ] && [ "$(stat -c %s "$f")" -gt 5242880 ]; then echo "$f"; fi; done); test -z "$big" || { log "file over 5 MB: $big"; exit 2; }
git diff --cached --name-only | grep -E 'data/market|data/benchmark|snapshot/|\.parquet$|\.sqlite$' && { log "market or vendor data staged"; exit 2; } || true
log "staged: $(git diff --cached --name-only | wc -l) paths"
git commit -q -F $W/s8/commit_msg.txt
log "committed $(git rev-parse --short HEAD)"
# fetch, rebase, push with retries
ok=0
for i in 0 1 2 3 4; do
  if [ $i -gt 0 ]; then d=$((2**i)); log "retry $i after ${d}s"; sleep $d; fi
  if git fetch origin claude/repo-audits && git rebase origin/claude/repo-audits && git push origin claude/repo-audits; then ok=1; break; fi
  git rebase --abort 2>/dev/null || true
done
test $ok = 1 || { log "push failed after 4 retries"; exit 3; }
sha=$(git rev-parse HEAD); remote=$(git ls-remote origin refs/heads/claude/repo-audits | cut -f1)
test "$sha" = "$remote" || { log "remote $remote != local $sha"; exit 3; }
log "pushed $sha (remote refs/heads/claude/repo-audits=$remote)"
echo "$sha" > $W/s8/pushed_sha.txt
