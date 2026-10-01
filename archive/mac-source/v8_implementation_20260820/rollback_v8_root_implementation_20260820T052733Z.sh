#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
PRE="$BASE/preimage"
QUAR="$BASE/rollback_quarantine_$(date -u +%Y%m%dT%H%M%SZ)"

systemctl stop quant-fabric-self-operating-daemon.service
systemctl stop cloud-hub-api-tls.service
systemctl stop cloud-hub-api.service

install -d -m 700 "$QUAR"
for path in \
  /opt/quant-fabric/10_scripts/v8_canonical_kernel.py \
  /opt/quant-fabric/10_scripts/active_root_contract.py \
  /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v8.txt \
  /opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3 \
  /opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3-wal \
  /opt/quant-fabric/14_ledgers/v8_canonical_core.sqlite3-shm \
  /opt/quant-fabric/14_ledgers/v8_canonical_core.project.lock; do
  if [[ -e "$path" ]]; then
    mv "$path" "$QUAR/$(basename "$path")"
  fi
done

cp -a "$PRE/opt/quant-fabric/06_services/cloud-hub-api/main.py" \
  /opt/quant-fabric/06_services/cloud-hub-api/main.py
for name in \
  worker_dispatch_gate.py \
  autonomy_sleep_wake.py \
  self_operating_daemon.py \
  safe_task_ingestion.py \
  hub_cognitive_observer.py \
  observer_candidate_bridge.py \
  engineering_value_gate.py \
  canonical_delivery_registry.py \
  hub_canonical_accept.py \
  ica_guard.sh; do
  cp -a "$PRE/opt/quant-fabric/10_scripts/$name" "/opt/quant-fabric/10_scripts/$name"
done
cp -a "$PRE/opt/quant-fabric/00_root_seed/current_root_package.json" \
  /opt/quant-fabric/00_root_seed/current_root_package.json
cp -a "$PRE/opt/quant-fabric/00_root_seed/current_root_package.txt" \
  /opt/quant-fabric/00_root_seed/current_root_package.txt
crontab "$PRE/root.crontab"

systemctl start cloud-hub-api.service
systemctl start cloud-hub-api-tls.service
systemctl start quant-fabric-self-operating-daemon.service
systemctl start quant-fabric-autonomy-sleep-wake.timer
systemctl start crond.service
systemctl start quant-fabric-autonomy-sleep-wake.service || true

for attempt in $(seq 1 30); do
  if curl --fail --silent --show-error --connect-timeout 2 --max-time 5 \
    http://127.0.0.1:18081/health > "$BASE/rollback_api_health.json.tmp"; then
    mv "$BASE/rollback_api_health.json.tmp" "$BASE/rollback_api_health.json"
    break
  fi
  sleep 1
done
test -s "$BASE/rollback_api_health.json"
systemctl is-active cloud-hub-api.service cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service \
  quant-fabric-autonomy-sleep-wake.timer crond.service \
  > "$BASE/rollback_services.txt"

sha256sum \
  /opt/quant-fabric/06_services/cloud-hub-api/main.py \
  /opt/quant-fabric/10_scripts/worker_dispatch_gate.py \
  /opt/quant-fabric/00_root_seed/current_root_package.json \
  > "$BASE/ROLLBACK_RESTORED_SHA256SUMS"
printf 'ROLLBACK_COMPLETE=%s\n' "$BASE"
printf 'NEW_V8_ARTIFACTS_QUARANTINED=%s\n' "$QUAR"
