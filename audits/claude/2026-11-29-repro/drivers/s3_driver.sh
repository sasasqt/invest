#!/bin/bash
# Step 3 driver: reproduce every ci.yml job, at most 3 at a time, then the hash-seed repeat.
set -uo pipefail
S=/tmp/claude-0/-home-user/cf906ffb-2d48-5b03-ad1a-0fe97bf52294/scratchpad
W=/mnt/project-files/review/repo-audit/work/2026-11-29
T=$W/tests
mkdir -p "$T"
echo "$(date -u +%FT%TZ) s3 start (main $(git -C "$S/main" rev-parse HEAD))" >> "$T/driver.log"
git -C "$S/main" status --porcelain > "$T/git_status_before_s3.txt"
printf '%s\n' checks313 checks311 wheels indep-data-preparation indep-data-mining-framework indep-strategy-evaluation repeat \
  | xargs -P 3 -I{} bash "$S/s3_job.sh" {}
git -C "$S/main" status --porcelain > "$T/git_status_after_s3.txt"
echo "$(date -u +%FT%TZ) s3 ALL DONE; git status lines after: $(wc -l < "$T/git_status_after_s3.txt")" >> "$T/driver.log"
echo "done" > "$T/ALL.status"
