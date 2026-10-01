#!/bin/bash
# cloud-hub-api 启动脚本
set -e

cd /opt/quant-fabric/06_services/cloud-hub-api
source venv/bin/activate
export $(grep -v '^#' /opt/quant-fabric/09_configs/cloud-hub-api/.env | xargs)

exec python3 main.py
