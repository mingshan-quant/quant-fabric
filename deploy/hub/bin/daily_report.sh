#!/bin/bash
# Generate the report; delivery uses the existing lane.
set -u
export TZ=Asia/Shanghai
ROOT=/opt/quant-fabric
export QF_RESEARCH_CONSUMER_DB="$ROOT/14_ledgers/research_consumer_v1/consumer.sqlite3"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
LOGS="$ROOT/05_logs/cron"
LOCK=/run/lock/quant-fabric-daily-report-v6.lock
mkdir -p "$LOGS"
exec 9>"$LOCK"
flock -n 9 || exit 0

GEN_RC=0
if ! timeout --kill-after=5s 240s "$PY" "$ROOT/10_scripts/daily_report_v6.py" \
    >> "$LOGS/daily_report_v6.log" 2>> "$LOGS/daily_report_v6.err"; then
    printf '%s report generation incomplete; original delivery lane will degrade\n' \
        "$(date -Iseconds)" >> "$LOGS/daily_report_v6.warning.log"
    GEN_RC=1
fi

exit "$GEN_RC"
