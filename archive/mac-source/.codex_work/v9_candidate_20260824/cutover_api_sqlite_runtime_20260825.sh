#!/usr/bin/env bash
set -euo pipefail

API=/opt/quant-fabric/06_services/cloud-hub-api
BACKUP=/opt/quant-fabric/08_backups/CODEX-V9-VALUE-GATE-20260824T144719Z/sqlite_runtime_preimage
LIVE="$API/venv"
CANDIDATE="$API/venv.sqlitefixed.candidate"
OLD="$BACKUP/api_venv_sqlite3504"
FAILED="$BACKUP/api_venv_sqlitefixed_failed"
RESULT=/opt/quant-fabric/04_reports/v9_api_sqlite_runtime_cutover_20260825.json
SERVICES=(
  quant-fabric-self-operating-daemon.service
  cloud-hub-worker-transport-mux.service
  cloud-hub-api-tls.service
  cloud-hub-api.service
)

test -d "$LIVE"
test -d "$CANDIDATE"
test ! -e "$OLD"
test ! -e "$FAILED"

restore_old() {
  local rc=$?
  trap - ERR
  set +e
  systemctl stop "${SERVICES[@]}"
  if [[ -d "$OLD" ]]; then
    [[ ! -e "$FAILED" ]] && [[ -d "$LIVE" ]] && mv "$LIVE" "$FAILED"
    [[ ! -e "$LIVE" ]] && mv "$OLD" "$LIVE"
  fi
  systemctl start cloud-hub-api.service
  systemctl start cloud-hub-api-tls.service
  systemctl start cloud-hub-worker-transport-mux.service
  systemctl start quant-fabric-self-operating-daemon.service
  exit "$rc"
}
trap restore_old ERR

started_at=$(date -u +%Y-%m-%dT%H:%M:%S.%NZ)
systemctl stop "${SERVICES[@]}"

for service in "${SERVICES[@]}"; do
  test "$(systemctl is-active "$service" || true)" = inactive
done

mkdir -p "$BACKUP/canonical_stopped_preimage"
cp -a /opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3* \
  "$BACKUP/canonical_stopped_preimage/"
cp -a /opt/quant-fabric/14_ledgers/latest_node_state.json \
  "$BACKUP/canonical_stopped_preimage/"

mv "$LIVE" "$OLD"
mv "$CANDIDATE" "$LIVE"

systemctl start cloud-hub-api.service
systemctl start cloud-hub-api-tls.service
systemctl start cloud-hub-worker-transport-mux.service
systemctl start quant-fabric-self-operating-daemon.service

for _ in $(seq 1 30); do
  if curl -fsS --max-time 2 http://127.0.0.1:18081/health >/tmp/v9-api-http-health.json \
    && curl -kfsS --max-time 2 https://127.0.0.1:18443/health >/tmp/v9-api-tls-health.json; then
    break
  fi
  sleep 1
done
test -s /tmp/v9-api-http-health.json
test -s /tmp/v9-api-tls-health.json

for service in "${SERVICES[@]}"; do
  test "$(systemctl is-active "$service")" = active
done

"$LIVE/bin/python" - <<'PY' >"$RESULT"
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/opt/quant-fabric")
sys.path.insert(0, str(ROOT / "10_scripts"))
from active_root_contract import load_active_root
from v8_canonical_kernel import status

deadline = time.time() + 60
node = {}
while time.time() < deadline:
    node = json.loads((ROOT / "14_ledgers/latest_node_state.json").read_text())
    worker = (node.get("workers") or {}).get("local-01") or {}
    observed = worker.get("latest_observation_timestamp") or worker.get("timestamp")
    if observed and worker.get("canonical_authoritative") is True:
        break
    time.sleep(2)
else:
    raise SystemExit("local-01 canonical heartbeat did not recover")

kernel = status(ROOT)
if kernel.get("integrity") != "ok" or kernel.get("counts", {}).get("pending_outbox") != 0:
    raise SystemExit("canonical kernel failed post-cutover integrity")
active = load_active_root(ROOT)
if active.get("version") != "V9":
    raise SystemExit("active root drifted during runtime cutover")

payload = {
    "schema_version": "v9_api_sqlite_runtime_cutover_v1",
    "completed_at": datetime.now(timezone.utc).isoformat(),
    "python_version": sys.version,
    "sqlite_version": sqlite3.sqlite_version,
    "sqlite_fixed": sqlite3.sqlite_version_info >= (3, 51, 3),
    "active_root": {
        "version": active.get("version"),
        "revision": active.get("revision"),
        "sha256": active.get("sha256"),
    },
    "canonical_kernel": kernel,
    "local_01": {
        key: worker.get(key)
        for key in (
            "worker_version",
            "runtime_instance_id",
            "runtime_pid",
            "startup_owner",
            "canonical_authoritative",
            "current_task",
            "latest_observation_timestamp",
        )
    },
    "http_health": json.loads(Path("/tmp/v9-api-http-health.json").read_text()),
    "tls_health": json.loads(Path("/tmp/v9-api-tls-health.json").read_text()),
    "trading_gates_changed": False,
}
print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
PY

test "$("$LIVE/bin/python" -c 'import sqlite3; print(int(sqlite3.sqlite_version_info >= (3, 51, 3)))')" = 1
chmod 0640 "$RESULT"
rm -f /tmp/v9-api-http-health.json /tmp/v9-api-tls-health.json
trap - ERR
cat "$RESULT"
