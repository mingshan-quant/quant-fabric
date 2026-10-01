#!/bin/bash
# V6 model control: actual usage first, routing/value recommendation second.
set -u

ROOT=/opt/quant-fabric
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
LOG=$ROOT/05_logs/cron
LOCK=/run/lock/quant-fabric-model-routing-v6.lock

mkdir -p "$LOG"
exec 9>"$LOCK"
if ! flock -n 9; then
    echo "model_routing_v6_hourly skipped: lock held"
    exit 0
fi

RC=0
"$PY" "$ROOT/10_scripts/model_actual_usage_reconciler.py" --days 7 \
    >> "$LOG/model_actual_usage_reconciler.log" \
    2>> "$LOG/model_actual_usage_reconciler.err" || RC=1
"$PY" "$ROOT/10_scripts/model_routing_value_audit.py" \
    >> "$LOG/model_routing_value_audit.log" \
    2>> "$LOG/model_routing_value_audit.err" || RC=1

if [ "$RC" -ne 0 ]; then
    echo "model_routing_v6_hourly failed; inspect stderr logs"
    exit "$RC"
fi

echo "model_routing_v6_hourly ok: actual_usage + routing_audit"
