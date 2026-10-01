#!/bin/bash
# V7 canonical daily report owner. Legacy v6 filenames remain stable internal interfaces.
set -u

ROOT=/opt/quant-fabric
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
REPORTS=$ROOT/04_reports
LOGS=$ROOT/05_logs/cron
DATE=$(TZ=Asia/Shanghai date +%Y%m%d)
MAIN="$REPORTS/daily_report_${DATE}.md"
DRILLDOWN="$REPORTS/daily_report_${DATE}_drilldown.md"
LOCK=/run/lock/quant-fabric-daily-report-v6.lock

mkdir -p "$REPORTS" "$LOGS"
exec 9>"$LOCK"
if ! flock -n 9; then
    printf '%s daily_report_v6 skipped: another generator owns the lock\n' "$(date -Iseconds)" \
        >> "$LOGS/daily_report_v6.lock.log"
    exit 0
fi

run_step() {
    local name=$1
    shift
    if ! "$@" >> "$LOGS/${name}.log" 2>> "$LOGS/${name}.err"; then
        printf '%s WARN %s failed\n' "$(date -Iseconds)" "$name" \
            >> "$LOGS/daily_report_v6.warning.log"
        return 1
    fi
}

run_step v6_model_cost_router "$PY" "$ROOT/10_scripts/v6_model_cost_router.py"
run_step model_actual_usage_reconciler "$PY" "$ROOT/10_scripts/model_actual_usage_reconciler.py" --days 7
run_step durable_worker_autonomy_monitor "$PY" "$ROOT/10_scripts/durable_worker_autonomy_monitor.py"
run_step worker_capability_reconciler "$PY" "$ROOT/10_scripts/worker_capability_reconciler.py"
run_step v7_root_bilingual_sync "$PY" "$ROOT/10_scripts/v7_root_bilingual_sync.py" --check
run_step research_identity_v7 "$PY" "$ROOT/10_scripts/research_identity_v7.py" --refresh
run_step v7_market_opportunity_engine "$PY" "$ROOT/10_scripts/v7_market_opportunity_engine.py"
run_step hermes_qq_patch_guard "$PY" "$ROOT/10_scripts/hermes_qq_patch_guard.py"

DAILY_REPORT_OUTPUT="$DRILLDOWN" \
    "$ROOT/10_scripts/daily_report_v5_drilldown.sh" \
    >> "$LOGS/daily_report_v5_drilldown.log" \
    2>> "$LOGS/daily_report_v5_drilldown.err"
DRILLDOWN_RC=$?
if [ "$DRILLDOWN_RC" -ne 0 ]; then
    printf '%s WARN daily_report_v5_drilldown failed rc=%s\n' \
        "$(date -Iseconds)" "$DRILLDOWN_RC" >> "$LOGS/daily_report_v6.warning.log"
fi

run_step v6_evolution_shadow "$PY" "$ROOT/10_scripts/v6_evolution_shadow.py"

if ! "$PY" "$ROOT/10_scripts/daily_report_v6.py" \
    --output "$MAIN" \
    --drilldown "$DRILLDOWN" \
    >> "$LOGS/daily_report_v6.log" \
    2>> "$LOGS/daily_report_v6.err"; then
    printf '%s ERROR daily_report_v6 main generation failed\n' "$(date -Iseconds)" \
        >> "$LOGS/daily_report_v6.warning.log"
    exit 1
fi

cat "$MAIN"
