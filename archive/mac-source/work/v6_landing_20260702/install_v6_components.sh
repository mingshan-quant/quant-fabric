#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/v6_root_landing_20260702
STAGING=$BACKUP/staging
SCRIPTS=$ROOT/10_scripts
HERMES_SCRIPTS=$ROOT/09_configs/hermes/scripts

install -m 0755 "$STAGING/self_operating_daemon.py" "$SCRIPTS/self_operating_daemon.py"
install -m 0755 "$STAGING/daily_evolution_organ.py" "$SCRIPTS/daily_evolution_organ.py"
install -m 0755 "$STAGING/v6_evolution_shadow.py" "$SCRIPTS/v6_evolution_shadow.py"
install -m 0755 "$STAGING/v6_model_cost_router.py" "$SCRIPTS/v6_model_cost_router.py"
install -m 0755 "$STAGING/model_actual_usage_reconciler.py" "$SCRIPTS/model_actual_usage_reconciler.py"
install -m 0755 "$STAGING/daily_report_v6.py" "$SCRIPTS/daily_report_v6.py"
install -m 0755 "$STAGING/daily_report_v5.sh" "$SCRIPTS/daily_report_v5_drilldown.sh"
install -m 0755 "$STAGING/daily_report.sh" "$SCRIPTS/daily_report.sh"
install -m 0755 "$STAGING/v6_root_transaction.py" "$SCRIPTS/v6_root_transaction.py"
install -m 0755 "$STAGING/daily_report_deliver_existing.sh" "$HERMES_SCRIPTS/daily_report_deliver_existing.sh"
install -m 0755 "$STAGING/rollback_v6_to_v5.sh" "$BACKUP/rollback_v6_to_v5.sh"

/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 -m py_compile \
    "$SCRIPTS/self_operating_daemon.py" \
    "$SCRIPTS/daily_evolution_organ.py" \
    "$SCRIPTS/v6_evolution_shadow.py" \
    "$SCRIPTS/v6_model_cost_router.py" \
    "$SCRIPTS/model_actual_usage_reconciler.py" \
    "$SCRIPTS/daily_report_v6.py" \
    "$SCRIPTS/v6_root_transaction.py"

bash -n \
    "$SCRIPTS/daily_report.sh" \
    "$SCRIPTS/daily_report_v5_drilldown.sh" \
    "$HERMES_SCRIPTS/daily_report_deliver_existing.sh" \
    "$BACKUP/rollback_v6_to_v5.sh"

find "$STAGING" -maxdepth 1 -type f -print0 \
    | sort -z \
    | xargs -0 sha256sum > "$BACKUP/SHA256SUMS.staging"

echo "V6 components installed and syntax-checked; pointer unchanged."
