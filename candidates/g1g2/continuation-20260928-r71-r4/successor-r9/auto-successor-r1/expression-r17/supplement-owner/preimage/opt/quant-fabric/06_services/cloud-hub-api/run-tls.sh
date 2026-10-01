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

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r13/review-r13/consumer_migration_scope.json --scope-sha256 d49f1c47a717689c47bb6552b5e6730d06e76c0f0b4ad0709a3dd3a6823960c1 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r13/review-r13/consumer_owner_scope.json --owner-scope-sha256 12ab2b611dcd8ed7da95d93ce4784b3b7ba4ab7f7c9bad09cb8e8ff85cdfc7c8 --entry /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/uvicorn -- main:app \
  --host 127.0.0.1 \
  --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header \
  --log-level info
