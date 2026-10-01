#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
DRILL=$(mktemp -d /tmp/qf-durable-autonomy-restore.XXXXXX)
trap 'rm -rf "$DRILL"' EXIT

SENSITIVE_PREIMAGE=(
    "$BACKUP/preimage/local-worker-client_windows_v1.zip"
    "$BACKUP/preimage/worker_package/worker_config.local-01.json"
    "$BACKUP/preimage/worker_package/worker_config.local-02.json"
)
FILTERED_SUMS="$DRILL/SHA256SUMS.before.nonsecret"
grep -v -F \
    -e "${SENSITIVE_PREIMAGE[0]}" \
    -e "${SENSITIVE_PREIMAGE[1]}" \
    -e "${SENSITIVE_PREIMAGE[2]}" \
    "$BACKUP/SHA256SUMS.before" > "$FILTERED_SUMS"
(cd / && sha256sum -c "$FILTERED_SUMS" >/dev/null)
(cd / && sha256sum -c "$BACKUP/SHA256SUMS.supplemental_before" >/dev/null)
(cd / && sha256sum -c "$BACKUP/SHA256SUMS.supersede_before" >/dev/null)
test -f "$BACKUP/sensitive_preimage_cleanup_audit_20260729.json"
for path in "${SENSITIVE_PREIMAGE[@]}"; do
    test ! -e "$path"
done

install -d "$DRILL/06_services/cloud-hub-api" "$DRILL/10_scripts" "$DRILL/09_configs/hermes/scripts" "$DRILL/11_packages/local-worker-client_windows_v1"
install -m 0644 "$BACKUP/preimage/cloud-hub-api/main.py" "$DRILL/06_services/cloud-hub-api/main.py"
install -m 0755 "$BACKUP/preimage/scripts/safe_task_ingestion.py" "$DRILL/10_scripts/safe_task_ingestion.py"
install -m 0755 "$BACKUP/preimage/scripts/canonical_delivery_registry.py" "$DRILL/10_scripts/canonical_delivery_registry.py"
install -m 0755 "$BACKUP/preimage/daily_report/daily_report.sh" "$DRILL/10_scripts/daily_report.sh"
install -m 0755 "$BACKUP/preimage/daily_report/daily_report_v6.py" "$DRILL/10_scripts/daily_report_v6.py"
install -m 0755 "$BACKUP/preimage/hermes_scripts/manifest_version_check.py" "$DRILL/09_configs/hermes/scripts/manifest_version_check.py"
cp -a "$BACKUP/preimage/worker_package/." "$DRILL/11_packages/local-worker-client_windows_v1/"
find "$DRILL/11_packages/local-worker-client_windows_v1" -type f -name 'worker_config.local-0[12].json' -delete
install -m 0644 "$BACKUP/safe_rollback/rollback_local-worker-client_windows_v1_v112341_sanitized.zip" "$DRILL/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 "$BACKUP/safe_rollback/rollback_local-worker-client_windows_v1_manifest_v112341_sanitized.json" "$DRILL/11_packages/local-worker-client_windows_v1_manifest.json"

/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -m py_compile \
    "$DRILL/06_services/cloud-hub-api/main.py" \
    "$DRILL/10_scripts/safe_task_ingestion.py" \
    "$DRILL/10_scripts/canonical_delivery_registry.py" \
    "$DRILL/10_scripts/daily_report_v6.py" \
    "$DRILL/09_configs/hermes/scripts/manifest_version_check.py" \
    "$DRILL/11_packages/local-worker-client_windows_v1/local_worker_client.py"
bash -n "$DRILL/10_scripts/daily_report.sh" "$BACKUP/rollback_durable_worker_autonomy.sh"
grep -Fq '/opt/quant-fabric/10_scripts/durable_worker_autonomy_monitor.py' "$BACKUP/preimage/crontab.before" && exit 31 || true
unzip -t "$DRILL/11_packages/local-worker-client_windows_v1.zip" >/dev/null
if unzip -p "$DRILL/11_packages/local-worker-client_windows_v1.zip" | grep -q '"worker_api_token"[[:space:]]*:[[:space:]]*"qf_'; then
    exit 32
fi

python3 - "$DRILL" "$BACKUP" <<'PY'
import hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

drill, backup = map(Path, sys.argv[1:])
files = [path for path in drill.rglob('*') if path.is_file()]
payload = {
    'schema_version': 'durable_worker_autonomy_restore_drill_v2',
    'event': 'restore_drill',
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'status': 'PASS',
    'isolated_restore_root': str(drill),
    'restored_file_count': len(files),
    'preimage_nonsecret_sha256_pass': True,
    'supplemental_preimage_sha256_pass': True,
    'supersede_preimage_sha256_pass': True,
    'sensitive_preimage_removed': True,
    'credential_restore_forbidden': True,
    'sensitive_cleanup_audit': str(backup / 'sensitive_preimage_cleanup_audit_20260729.json'),
    'python_compile_pass': True,
    'shell_syntax_pass': True,
    'sanitized_worker_rollback_pass': True,
    'crontab_restore_removes_monitor': True,
    'production_mutated_by_drill': False,
    'rollback_path': str(backup / 'rollback_durable_worker_autonomy.sh'),
}
out = Path('/opt/quant-fabric/04_reports/durable_worker_autonomy_restore_drill_20260729.json')
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(payload, ensure_ascii=False))
PY
