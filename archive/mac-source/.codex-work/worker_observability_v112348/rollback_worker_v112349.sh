#!/usr/bin/env bash
set -euo pipefail
B="/opt/quant-fabric/08_backups/CODEX-WORKER-V112349-20260816T204915Z"
R="/opt/quant-fabric/08_backups/CODEX-SYSTEM-OBSERVABILITY-20260816T203530Z"
cp -p "$R/local-worker-client_windows_v1.zip" /opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip
cp -p "$R/local-worker-client_windows_v1_manifest.json" /opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json
cp -p "$R/local_worker_client.py" /opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py
cp -p "$R/worker_config.local-01.example.json" /opt/quant-fabric/11_packages/local-worker-client_windows_v1/worker_config.local-01.example.json
sha256sum -c "$R/SHA256SUMS.before"
