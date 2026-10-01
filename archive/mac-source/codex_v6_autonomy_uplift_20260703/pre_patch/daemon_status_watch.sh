#!/bin/bash
# daemon-status-watch: checks daemon status file age, alerts if >30min stale
STATUS_FILE=/opt/quant-fabric/04_reports/self_operating_daemon_status.json
ALERT_FILE=/opt/quant-fabric/14_ledgers/self_audit_alerts.jsonl

if [ -f "$STATUS_FILE" ]; then
    AGE_SEC=$(($(date +%s) - $(stat -c %Y "$STATUS_FILE")))
    if [ $AGE_SEC -gt 1800 ]; then
        AGE_MIN=$((AGE_SEC / 60))
        TS=$(date -Iseconds)
        echo "{\"event\": \"self_audit_alert\", \"alert_type\": \"daemon_status_stale\", \"timestamp\": \"$TS\", \"age_minutes\": $AGE_MIN, \"severity\": \"warning\"}" >> "$ALERT_FILE"
    fi
fi
