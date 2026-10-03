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

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/deployment/review/consumer_migration_scope.json --scope-sha256 ef292da24d19e2d0189f2522a67529493fc4373fb74062fbec471623a971ffa7 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/pending-consumer-r8/deployment/review/consumer_owner_scope.json --owner-scope-sha256 d808d11bd1f1c68dca788a9b4624669701c7dcddcad8bb58ec936e96f355a5cb --entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn -- main:app \
  --host 127.0.0.1 \
  --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header \
  --log-level info
