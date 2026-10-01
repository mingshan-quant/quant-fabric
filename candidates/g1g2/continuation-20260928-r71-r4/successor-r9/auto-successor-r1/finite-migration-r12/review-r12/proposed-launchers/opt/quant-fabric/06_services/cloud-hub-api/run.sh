#!/bin/bash
# cloud-hub-api 启动脚本
set -e

cd /opt/quant-fabric/06_services/cloud-hub-api
source venv/bin/activate
set -a
source /opt/quant-fabric/09_configs/cloud-hub-api/.env
if [[ -r /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env ]]; then
    source /opt/quant-fabric/09_configs/cloud-hub-api/worker_transport_security.env
fi
set +a
export CLOUD_HUB_API_HOST=127.0.0.1
export CLOUD_HUB_API_PORT=18081
export WORKER_HTTPS_BASE_URL=https://47.239.19.85:18080

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/review-r12/consumer_migration_scope.json --scope-sha256 f74d887586744855146f825731f5bcc933b04c61efeec7b7717fdcf559ea6f74 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r12/review-r12/consumer_owner_scope.json --owner-scope-sha256 dd7ae38453dd2ad40b5439308037eed7d1216ddb080d6572f33bd2b8d87e5651 --entry /opt/quant-fabric/06_services/cloud-hub-api/main.py
