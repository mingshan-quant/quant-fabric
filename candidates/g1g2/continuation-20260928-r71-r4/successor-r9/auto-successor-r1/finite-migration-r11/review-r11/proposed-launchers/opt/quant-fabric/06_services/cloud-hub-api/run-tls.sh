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

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r11/review-r11/consumer_migration_scope.json --scope-sha256 96ae8ed4bd334ca83cbbcc459462d63cb64f291066c8e050b2f4ef7c72434821 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r11/review-r11/consumer_owner_scope.json --owner-scope-sha256 31617453d890393c54173a06a9a6e1a6163de68a7d7e1fb75a9861b1eb220fc3 --entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn -- main:app \
  --host 127.0.0.1 \
  --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header \
  --log-level info
