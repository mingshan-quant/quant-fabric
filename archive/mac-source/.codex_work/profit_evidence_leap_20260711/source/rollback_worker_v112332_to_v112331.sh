#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/codex_profit_evidence_factory_leap_20260711_20260710T163515Z
PRE=$BACKUP/preimage_v112331
PKG=$ROOT/11_packages
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11

test -f "$PRE/local-worker-client_windows_v1.zip"
test -f "$PRE/local-worker-client_windows_v1_manifest.json"
test -d "$PRE/local-worker-client_windows_v1"

rm -rf "$PKG/.local-worker-client_windows_v1.rollback"
cp -a "$PRE/local-worker-client_windows_v1" "$PKG/.local-worker-client_windows_v1.rollback"
rm -rf "$PKG/local-worker-client_windows_v1"
mv "$PKG/.local-worker-client_windows_v1.rollback" "$PKG/local-worker-client_windows_v1"
install -m 0644 "$PRE/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1.zip.new"
mv -f "$PKG/local-worker-client_windows_v1.zip.new" "$PKG/local-worker-client_windows_v1.zip"
install -m 0644 "$PRE/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1_manifest.json.new"
mv -f "$PKG/local-worker-client_windows_v1_manifest.json.new" "$PKG/local-worker-client_windows_v1_manifest.json"

$PY -m py_compile "$PKG/local-worker-client_windows_v1/local_worker_client.py"
unzip -tq "$PKG/local-worker-client_windows_v1.zip" >/dev/null
echo "Worker package rollback restored V1.1.23.31; Hub manifest-version-check must dispatch the standard worker self-update."
