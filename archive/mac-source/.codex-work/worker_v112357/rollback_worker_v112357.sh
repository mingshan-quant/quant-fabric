#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
PRE="$ROOT/08_backups/CODEX-OFFICIAL-CLEANUP-20260818T143217Z/worker_v112357_preimage"
PKG="$ROOT/11_packages"

test -f "$PRE/local-worker-client_windows_v1.zip"
test -f "$PRE/local-worker-client_windows_v1_manifest.json"
test -f "$PRE/package_dir/local_worker_client.py"
install -m 0644 "$PRE/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1.zip.rollback.tmp"
mv -f "$PKG/local-worker-client_windows_v1.zip.rollback.tmp" "$PKG/local-worker-client_windows_v1.zip"
install -m 0644 "$PRE/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1_manifest.json.rollback.tmp"
mv -f "$PKG/local-worker-client_windows_v1_manifest.json.rollback.tmp" "$PKG/local-worker-client_windows_v1_manifest.json"
install -m 0644 "$PRE/package_dir/local_worker_client.py" "$PKG/local-worker-client_windows_v1/local_worker_client.py.rollback.tmp"
mv -f "$PKG/local-worker-client_windows_v1/local_worker_client.py.rollback.tmp" "$PKG/local-worker-client_windows_v1/local_worker_client.py"
sha256sum "$PKG/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1/local_worker_client.py"
