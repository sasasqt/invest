#!/usr/bin/env bash
# Runs scripts/historical_workflow.sh of $INVEST on the saved Yahoo snapshot in $SNAPSHOT, into
# the new folder $OUT/hist, with a copy of the ledger.
# The workflow downloads from Yahoo when $SNAPSHOT/snapshot.json is missing. So this script
# stops first unless that file is the manifest of 2026-10-07, byte for byte, which the
# repository keeps in runs/yahoo-test/2026-10-07/. It lists the SHA-256 of every response, and
# the workflow checks each response it reads against it.
# Written on 2027-01-01 for the ChatGPT review of #61 (INV-PR61-004).
set -euo pipefail
: "${OUT:?set OUT to a scratch folder}" "${INVEST:?set INVEST to an invest checkout at eb64ad8}"
: "${SNAPSHOT:?set SNAPSHOT to the folder of the saved snapshot, the one with snapshot.json}"
R=$(CDPATH='' cd -- "$OUT" && pwd -P)
INVEST=$(CDPATH='' cd -- "$INVEST" && pwd -P)
SNAPSHOT=$(CDPATH='' cd -- "$SNAPSHOT" && pwd -P)
SAVED=$INVEST/runs/yahoo-test/2026-10-07/snapshot/snapshot.json
cmp -- "$SAVED" "$SNAPSHOT/snapshot.json" || { echo "$SNAPSHOT is not the saved snapshot of 2026-10-07: nothing was run" >&2; exit 1; }
H=$R/hist
mkdir -- "$H" || { echo "$H is not a new folder: nothing was run" >&2; exit 1; }
cp -- "$INVEST/ledgers/yahoo-test.jsonl" "$H/ledger-copy.jsonl"   # never the tracked ledger
# The caller's own workflow settings must not change the replay.
unset START END BENCHMARK CONFIG RECORD SYMBOLS_FILE
cd -- "$INVEST"
PATH=$INVEST/.venv/bin:$PATH SNAPSHOT=$SNAPSHOT LEDGER=$H/ledger-copy.jsonl \
  bash scripts/historical_workflow.sh "$H"
