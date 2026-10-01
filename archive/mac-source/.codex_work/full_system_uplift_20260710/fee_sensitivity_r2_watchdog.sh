#!/bin/bash
# LEDGER_READER_MODE: legacy_cold_disabled
# Watchdog: track r2/r3 fee-sensitivity canary end-to-end
# Silent when task still running; reports only on result/failure/timeout
set -euo pipefail
TASKS="/opt/quant-fabric/14_ledgers/tasks.jsonl"
RESULTS="/opt/quant-fabric/14_ledgers/results.jsonl"
NOW=$(date -u +%s)
REPORTED=""

for TID in "hub-fee-sensitivity-canary-retry-r2-20260707-0400" "hub-fee-sensitivity-canary-retry-r3-20260707-0405"; do
  # Check if result already exists in results.jsonl
  if grep -q "$TID" "$RESULTS"; then
    RESULT_LINE=$(grep "$TID" "$RESULTS" | tail -1)
    STATUS=$(echo "$RESULT_LINE" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null || echo "parse_error")
    REPORTED="${REPORTED}${TID}|RESULT=${STATUS} "
    continue
  fi
  
  # Check task status in tasks.jsonl
  TASK_TAIL=$(grep "$TID" "$TASKS" | tail -1)
  TASK_STATUS=$(echo "$TASK_TAIL" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null || echo "unknown")
  
  if [ "$TASK_STATUS" = "failed" ]; then
    REPORTED="${REPORTED}${TID}|STATUS=failed(no_result_yet) "
    continue
  fi
  
  if [ "$TASK_STATUS" = "running" ] || [ "$TASK_STATUS" = "claimed" ]; then
    # Still running - don't report yet
    continue
  fi
done

if [ -n "$REPORTED" ]; then
  echo "CANARY_WATCHDOG|$(date -u -Iseconds)|$REPORTED"
fi
