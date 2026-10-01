#!/bin/bash
# Proper API launcher with .env sourced
cd /opt/quant-fabric/06_services/cloud-hub-api
set -a
source .env 2>/dev/null
set +a
export WORKER_NODE_IDS="local-01,local-02"
export WORKER_DERIVED_NODE_TOKEN_ACCEPT=1
export WORKER_SHARED_TOKEN_ACCEPT=1

exec venv/bin/python3.11 venv/bin/uvicorn main:app \
  --host 0.0.0.0 --port 18443 \
  --ssl-keyfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.key \
  --ssl-certfile /opt/quant-fabric/09_configs/cloud-hub-api/tls/server.pem \
  --no-server-header --log-level info
