#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
PRE="$ROOT/08_backups/CODEX-V8-V70-DEEPSEEK-COMPRESSED-SESSION-USAGE-20260821T175000Z/worker_v69_preimage"
PKG="$ROOT/11_packages"

test -f "$PRE/local-worker-client_windows_v1.zip"
test -f "$PRE/local-worker-client_windows_v1_manifest.json"

install -m 0644 "$PRE/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1.zip.rollback.tmp"
mv -f "$PKG/local-worker-client_windows_v1.zip.rollback.tmp" "$PKG/local-worker-client_windows_v1.zip"
install -m 0644 "$PRE/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1_manifest.json.rollback.tmp"
mv -f "$PKG/local-worker-client_windows_v1_manifest.json.rollback.tmp" "$PKG/local-worker-client_windows_v1_manifest.json"

if [ -d "$PRE/package_dir" ]; then
  stage="$PKG/local-worker-client_windows_v1.rollback-dir.$$.tmp"
  cp -a "$PRE/package_dir" "$stage"
  mv -f "$stage" "$PKG/local-worker-client_windows_v1"
fi

sha256sum "$PKG/local-worker-client_windows_v1.zip" "$PKG/local-worker-client_windows_v1_manifest.json" "$PKG/local-worker-client_windows_v1/local_worker_client.py"
