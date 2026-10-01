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

exec python3 main.py
