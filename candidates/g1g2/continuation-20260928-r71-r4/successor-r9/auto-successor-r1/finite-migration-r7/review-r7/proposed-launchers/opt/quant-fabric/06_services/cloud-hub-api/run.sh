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

exec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B /opt/quant-fabric/10_scripts/research_consumer_bootstrap.py --root /opt/quant-fabric --scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r7/review-r7/consumer_migration_scope.json --scope-sha256 f1aca24a06d7fe4b2a8136bf584f38f73763fd2d73048c5bce0e32bba84bf921 --owner-scope /opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/finite-migration-r7/review-r7/consumer_owner_scope.json --owner-scope-sha256 407f4fcbfe0adebe29fef08216afa84c3070cf810db9d20abe19cd25708e2685 --entry /opt/quant-fabric/06_services/cloud-hub-api/main.py
