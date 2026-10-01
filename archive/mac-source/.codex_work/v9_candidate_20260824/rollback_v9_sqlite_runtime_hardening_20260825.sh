#!/usr/bin/env bash
set -euo pipefail

API=/opt/quant-fabric/06_services/cloud-hub-api
HERMES=/opt/quant-fabric/06_services/hermes/hermes-agent-v0.20.5-20260822T045623Z
BACKUP=/opt/quant-fabric/08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z/sqlite_runtime_preimage
STAMP=$(date -u +%Y%m%dT%H%M%SZ)

test -d "$BACKUP/api_venv_sqlite3504"
test -d "$BACKUP/hermes_v0205_venv"

systemctl stop quant-fabric-self-operating-daemon.service
systemctl stop cloud-hub-worker-transport-mux.service
systemctl stop cloud-hub-api-tls.service
systemctl stop cloud-hub-api.service
systemctl stop hermes-gateway-cloud-hub.service

mv "$API/venv" "$API/venv.sqlitefixed.rollback-$STAMP"
cp -a "$BACKUP/api_venv_sqlite3504" "$API/venv"
mv "$HERMES/venv" "$HERMES/venv.sqlitefixed.rollback-$STAMP"
cp -a "$BACKUP/hermes_v0205_venv" "$HERMES/venv"

systemctl start cloud-hub-api.service
systemctl start cloud-hub-api-tls.service
systemctl start cloud-hub-worker-transport-mux.service
systemctl start quant-fabric-self-operating-daemon.service
systemctl start hermes-gateway-cloud-hub.service

curl -fsS --max-time 10 http://127.0.0.1:18081/health >/dev/null
curl -kfsS --max-time 10 https://127.0.0.1:18443/health >/dev/null

cat <<EOF
{"status":"RUNTIME_ROLLBACK_COMPLETE","timestamp":"$STAMP","database_restored":false,"reason":"Database history is intentionally preserved; use the separately hashed stopped-state backup only for a proven database-corruption recovery."}
EOF
