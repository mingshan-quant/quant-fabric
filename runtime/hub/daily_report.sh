#!/bin/bash
# The existing OS cron remains the only producer. Seal/publish precedes maintenance.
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

# Preserve the already-active maintenance consumers, each outside the sealed totals.
# The legacy drilldown and legacy narrative producer are deliberately not invoked.
run_step() {
    local name=$1
    shift
    if ! "$@" >> "$LOGS/${name}.log" 2>> "$LOGS/${name}.err"; then
        printf '%s WARN %s failed\n' "$(date -Iseconds)" "$name" \
            >> "$LOGS/daily_report_v6.warning.log"
    fi
}
MAINT_PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11
run_step v6_model_cost_router "$MAINT_PY" "$ROOT/10_scripts/v6_model_cost_router.py"
run_step model_actual_usage_reconciler "$MAINT_PY" "$ROOT/10_scripts/model_actual_usage_reconciler.py" --days 7
run_step durable_worker_autonomy_monitor "$MAINT_PY" "$ROOT/10_scripts/durable_worker_autonomy_monitor.py"
run_step worker_capability_reconciler "$MAINT_PY" "$ROOT/10_scripts/worker_capability_reconciler.py"
run_step v7_root_bilingual_sync "$MAINT_PY" "$ROOT/10_scripts/v7_root_bilingual_sync.py" --check
run_step research_identity_v7 "$MAINT_PY" "$ROOT/10_scripts/research_identity_v7.py" --refresh
run_step v7_market_opportunity_engine "$MAINT_PY" "$ROOT/10_scripts/v7_market_opportunity_engine.py"
run_step hermes_qq_patch_guard "$MAINT_PY" "$ROOT/10_scripts/hermes_qq_patch_guard.py"
# tmp_db_copy_sweep v2: reattached 2026-09-25 after clean-shape legal-passage runs + protection suite (round_log R69D). Remove this line to revoke.
run_step tmp_db_copy_sweep /bin/bash "$ROOT/10_scripts/tmp_db_copy_sweep.sh"
run_step v6_evolution_shadow "$MAINT_PY" "$ROOT/10_scripts/v6_evolution_shadow.py"
exit "$GEN_RC"
