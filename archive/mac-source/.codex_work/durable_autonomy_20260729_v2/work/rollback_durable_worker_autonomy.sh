#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
SAFE="$BACKUP/safe_rollback"
API_STOPPED=0

restart_api_on_exit() {
    if [[ "$API_STOPPED" == 1 ]]; then
        systemctl start cloud-hub-api.service || true
    fi
}
trap restart_api_on_exit EXIT

test -f "$BACKUP/preimage/cloud-hub-api/main.py"
test -f "$BACKUP/preimage/crontab.before"
test -f "$BACKUP/preimage/hermes_scripts/manifest_version_check.py"
test -f "$BACKUP/sensitive_preimage_cleanup_audit_20260729.json"
test -f "$SAFE/rollback_local-worker-client_windows_v1_v112341_sanitized.zip"
test -f "$SAFE/rollback_local-worker-client_windows_v1_manifest_v112341_sanitized.json"
test ! -e "$BACKUP/preimage/local-worker-client_windows_v1.zip"
test ! -e "$BACKUP/preimage/worker_package/worker_config.local-01.json"
test ! -e "$BACKUP/preimage/worker_package/worker_config.local-02.json"

systemctl stop cloud-hub-api.service
API_STOPPED=1
install -m 0644 "$BACKUP/preimage/cloud-hub-api/main.py" "$ROOT/06_services/cloud-hub-api/main.py"
install -m 0755 "$BACKUP/preimage/scripts/safe_task_ingestion.py" "$ROOT/10_scripts/safe_task_ingestion.py"
install -m 0755 "$BACKUP/preimage/scripts/canonical_delivery_registry.py" "$ROOT/10_scripts/canonical_delivery_registry.py"
install -m 0755 "$BACKUP/preimage/daily_report/daily_report.sh" "$ROOT/10_scripts/daily_report.sh"
install -m 0755 "$BACKUP/preimage/daily_report/daily_report_v6.py" "$ROOT/10_scripts/daily_report_v6.py"
install -m 0755 "$BACKUP/preimage/hermes_scripts/manifest_version_check.py" "$ROOT/09_configs/hermes/scripts/manifest_version_check.py"

rm -rf "$ROOT/11_packages/local-worker-client_windows_v1"
install -d -m 0755 "$ROOT/11_packages/local-worker-client_windows_v1"
cp -a "$BACKUP/preimage/worker_package/." "$ROOT/11_packages/local-worker-client_windows_v1/"
rm -f "$ROOT/11_packages/local-worker-client_windows_v1"/worker_config.local-0{1,2}.json
install -m 0644 "$SAFE/rollback_local-worker-client_windows_v1_v112341_sanitized.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 "$SAFE/rollback_local-worker-client_windows_v1_manifest_v112341_sanitized.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
rm -f "$ROOT/10_scripts/engineering_value_gate.py"
rm -f "$ROOT/10_scripts/durable_worker_autonomy_monitor.py"
rm -f "$ROOT/10_scripts/restore_drill_durable_worker_autonomy.sh"
rm -f "$ROOT/10_scripts/schemas/worker_lease_continuity_canary_v1.schema.json"
rm -f "$ROOT/10_scripts/schemas/worker_supervisor_recovery_canary_v1.schema.json"
crontab "$BACKUP/preimage/crontab.before"
systemctl start cloud-hub-api.service
API_STOPPED=0
systemctl is-active --quiet cloud-hub-api.service
curl -fsS http://127.0.0.1:18080/health >/dev/null
printf 'Hub control plane rolled back to pre-image; worker desired package is sanitized V1.1.23.41. Rotated credentials were intentionally not rolled back.\n'
