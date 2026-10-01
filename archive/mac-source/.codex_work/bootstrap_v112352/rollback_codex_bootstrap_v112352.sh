#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
PKG="$ROOT/11_packages"
PACKAGE_BACKUP="$ROOT/08_backups/CODEX-BOOTSTRAP-V112352-ACTIVATE-20260817T130203Z"
CONTROL_BACKUP="$ROOT/08_backups/CODEX-BOOTSTRAP-V112352-HUB-CONTROL-20260817T131146Z"
API_MAIN_BACKUP="$ROOT/08_backups/CODEX-BOOTSTRAP-V112352-API-MAIN-20260817T132232Z"

test -d "$PACKAGE_BACKUP/local-worker-client_windows_v1"
test -f "$PACKAGE_BACKUP/local-worker-client_windows_v1.zip"
test -f "$PACKAGE_BACKUP/local-worker-client_windows_v1_manifest.json"
test -f "$CONTROL_BACKUP/safe_task_ingestion.py"
test -f "$CONTROL_BACKUP/self_operating_daemon.py"
test -f "$API_MAIN_BACKUP/main.py"

rm -rf "$PKG/local-worker-client_windows_v1"
cp -a "$PACKAGE_BACKUP/local-worker-client_windows_v1" "$PKG/local-worker-client_windows_v1"
cp -f "$PACKAGE_BACKUP/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1.zip"
cp -f "$PACKAGE_BACKUP/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1_manifest.json"
cp -f "$CONTROL_BACKUP/safe_task_ingestion.py" "$ROOT/10_scripts/safe_task_ingestion.py"
cp -f "$CONTROL_BACKUP/self_operating_daemon.py" "$ROOT/10_scripts/self_operating_daemon.py"
cp -f "$API_MAIN_BACKUP/main.py" "$ROOT/06_services/cloud-hub-api/main.py"
systemctl restart cloud-hub-api cloud-hub-api-tls quant-fabric-self-operating-daemon

sha256sum \
  "$PKG/local-worker-client_windows_v1.zip" \
  "$PKG/local-worker-client_windows_v1_manifest.json" \
  "$PKG/local-worker-client_windows_v1/local_worker_client.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/self_operating_daemon.py"
echo "ROLLBACK_LEDGER_POLICY=append_only_unchanged"
