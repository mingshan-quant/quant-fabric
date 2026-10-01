#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

: "${DASHBOARD_HOST:=127.0.0.1}"
: "${DASHBOARD_PORT:=8787}"

echo "Starting 分布式量化协作组动态驾驶舱 V1"
echo "URL: http://${DASHBOARD_HOST}:${DASHBOARD_PORT}/dashboard"
echo "Optional token: set DASHBOARD_TOKEN=..."

exec node server.js
