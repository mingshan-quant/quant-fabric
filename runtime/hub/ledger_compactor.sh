#!/bin/bash
# Safe ledger compactor wrapper. Default cron mode is audit-only.
set -u

ROOT=/opt/quant-fabric
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
SCRIPT=$ROOT/10_scripts/ledger_compactor_guard.py
LOG=$ROOT/05_logs/cron/ledger_compactor.log
MODE=${LEDGER_COMPACTOR_MODE:-check}

mkdir -p "$(dirname "$LOG")"
echo "=== SAFE LEDGER COMPACTOR $(date -Iseconds) mode=$MODE ===" >> "$LOG"

if [ "$MODE" = "restore-drill" ]; then
    "$PY" "$SCRIPT" --restore-drill >> "$LOG" 2>&1
elif [ "$MODE" = "quiet-check" ]; then
    "$PY" "$SCRIPT" --quiet-check >> "$LOG" 2>&1
elif [ "$MODE" = "apply" ]; then
    "$PY" "$SCRIPT" --apply >> "$LOG" 2>&1
else
    "$PY" "$SCRIPT" --check-only >> "$LOG" 2>&1
fi
