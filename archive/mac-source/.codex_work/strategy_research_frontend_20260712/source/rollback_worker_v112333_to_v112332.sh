#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_strategy_research_frontend_20260712_20260711T231323Z/preimage/11_packages"

rm -rf "$ROOT/11_packages/local-worker-client_windows_v1"
cp -a "$BACKUP/local-worker-client_windows_v1" "$ROOT/11_packages/"
cp -a "$BACKUP/local-worker-client_windows_v1.zip" "$ROOT/11_packages/"
cp -a "$BACKUP/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/"

echo "worker_package_rollback_complete: V1.1.23.32 restored; workers update only through the standard manifest/self-update chain"
