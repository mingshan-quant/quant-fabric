#!/bin/bash
set -euo pipefail

cd /opt/quant-fabric/06_services/cloud-hub-api
set -a
source /opt/quant-fabric/09_configs/cloud-hub-api/.env
if [[ -r /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env ]]; then
    source /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env
fi
set +a
export WORKER_HTTPS_BASE_URL=https://47.239.19.85:18080

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/api-inventory-b24b1729a4c3ad818827202929281d5c75bb2be26ea76d2d4e23f1742f969858/consumer_migration_scope.json --scope-sha256 1a58e02bf783d9c25f6c0b3eb381c3a9ca4b528d198f5428b68904a762dcc616 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/api-inventory-b24b1729a4c3ad818827202929281d5c75bb2be26ea76d2d4e23f1742f969858/consumer_owner_scope.json --owner-scope-sha256 0d55e582c737abc55b127936bac7c9a711d6f88f1720bde64b0dde3bd614331c --entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn -- main:app \
  --host 127.0.0.1 \
  --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header \
  --log-level info
