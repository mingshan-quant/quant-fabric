#!/usr/bin/env bash
set -euo pipefail
B="/opt/quant-fabric/08_backups/CODEX-CLAIM-GATE-20260816T204439Z"
cp -p "$B/main.py" /opt/quant-fabric/06_services/cloud-hub-api/main.py
cp -p "$B/worker_dispatch_gate.py" /opt/quant-fabric/10_scripts/worker_dispatch_gate.py
sha256sum -c "$B/SHA256SUMS.before"
systemctl restart cloud-hub-api.service
systemctl restart cloud-hub-api-tls.service
systemctl restart cloud-hub-worker-transport-mux.service
