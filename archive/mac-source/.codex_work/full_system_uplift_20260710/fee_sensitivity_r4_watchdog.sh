#!/bin/bash
# LEDGER_READER_MODE: legacy_cold_disabled
# r4-only watchdog: silent while running, report on result
set -euo pipefail
TID="hub-fee-sensitivity-canary-retry-r4-20260707-0430"
RESULTS="/opt/quant-fabric/14_ledgers/results.jsonl"
if grep -q "$TID" "$RESULTS"; then
  STS=$(grep "$TID" "$RESULTS" | tail -1 | python3 -c "import sys,json; print(json.load(sys.stdin).get('status','?'))" 2>/dev/null || echo "?")
  echo "R4_DONE|status=$STS|$(date -u -Iseconds)"
fi
