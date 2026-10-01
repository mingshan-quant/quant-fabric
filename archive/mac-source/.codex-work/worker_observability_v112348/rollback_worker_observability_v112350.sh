#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=/opt/quant-fabric/08_backups/CODEX-SYSTEM-OBSERVABILITY-V112350-20260816T214918Z/preimage
STAGE="$ROOT/11_packages/local-worker-client_windows_v1"

test -f "$BACKUP/local-worker-client_windows_v1.zip"
test -f "$BACKUP/local-worker-client_windows_v1_manifest.json"
test -f "$BACKUP/local_worker_client.py"

install -m 0644 "$BACKUP/local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 0644 "$BACKUP/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
install -m 0644 "$BACKUP/local_worker_client.py" "$STAGE/local_worker_client.py"

sha256sum "$ROOT/11_packages/local-worker-client_windows_v1.zip" \
  "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json" \
  "$STAGE/local_worker_client.py"
echo "rollback restored V1.1.23.49 package/source/manifest; local-01 pointer bridge must be explicitly rolled back if already activated"
