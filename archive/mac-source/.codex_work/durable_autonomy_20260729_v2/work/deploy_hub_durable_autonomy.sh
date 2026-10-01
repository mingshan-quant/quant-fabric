#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
TRANSFER=/tmp/codex-durable-autonomy-test/work
BACKUP="$ROOT/08_backups/CODEX-DURABLE-WORKER-AUTONOMY-20260729"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
API="$ROOT/06_services/cloud-hub-api/main.py"
SAFE="$ROOT/10_scripts/safe_task_ingestion.py"
REGISTRY="$ROOT/10_scripts/canonical_delivery_registry.py"
VALUE_GATE="$ROOT/10_scripts/engineering_value_gate.py"
SCHEMA="$ROOT/10_scripts/schemas/worker_lease_continuity_canary_v1.schema.json"

test "$(sha256sum "$API" | awk '{print $1}')" = 3a7689c5d49245231fb3ae8bff7a00c0aa4cdfe1a5c0ef2ce20ade7d5d24beb0
test "$(sha256sum "$SAFE" | awk '{print $1}')" = e31321e779385c82bc0a9d540f711444b497450dcbea6e4a17834086f6033604
test "$(sha256sum "$REGISTRY" | awk '{print $1}')" = 94978fc5b0ba09fce5efb05e34a3ef7cd9082ebbefed2e33afdac40a32efc1a3
test "$(sha256sum "$TRANSFER/cloud_hub_main.py" | awk '{print $1}')" = 122bcb3867658ffff929187e042a81ada5a9ee9fe4c6d4bf8c3e447ffefadfc5
test "$(sha256sum "$TRANSFER/safe_task_ingestion.py" | awk '{print $1}')" = dc9123a0feb2927a70d739d2b7da51cc28ffb938a215ac24ce41cbfeab103982
test "$(sha256sum "$TRANSFER/canonical_delivery_registry.py" | awk '{print $1}')" = 20fc5d44959673a0376829b9bc9126f2e780616f3f098d7bbfcfec7ed31f7c8e
test "$(sha256sum "$TRANSFER/engineering_value_gate.py" | awk '{print $1}')" = 6c68065126d3dbf3d431d7e9a019013d3b3ab8f964cdce8c5608d84c725e8100
test "$(sha256sum "$TRANSFER/worker_lease_continuity_canary_v1.schema.json" | awk '{print $1}')" = 679362548ff57685aada9ca5bc4a8f8d76dbfc9c9d72a202232cf4e72deb8bd8

"$PY" -m py_compile \
  "$TRANSFER/cloud_hub_main.py" \
  "$TRANSFER/safe_task_ingestion.py" \
  "$TRANSFER/canonical_delivery_registry.py" \
  "$TRANSFER/engineering_value_gate.py"

install -d -m 0755 "$(dirname "$SCHEMA")"
systemctl stop cloud-hub-api.service
install -m 0644 "$TRANSFER/cloud_hub_main.py" "$API"
install -m 0755 "$TRANSFER/safe_task_ingestion.py" "$SAFE"
install -m 0755 "$TRANSFER/canonical_delivery_registry.py" "$REGISTRY"
install -m 0755 "$TRANSFER/engineering_value_gate.py" "$VALUE_GATE"
install -m 0644 "$TRANSFER/worker_lease_continuity_canary_v1.schema.json" "$SCHEMA"
systemctl start cloud-hub-api.service

for _ in $(seq 1 30); do
  if systemctl is-active --quiet cloud-hub-api.service && curl -fsS http://127.0.0.1:18080/health >/dev/null; then
    printf 'DEPLOYED hub durable autonomy api=%s safe=%s registry=%s value_gate=%s schema=%s\n' \
      "$(sha256sum "$API" | awk '{print $1}')" \
      "$(sha256sum "$SAFE" | awk '{print $1}')" \
      "$(sha256sum "$REGISTRY" | awk '{print $1}')" \
      "$(sha256sum "$VALUE_GATE" | awk '{print $1}')" \
      "$(sha256sum "$SCHEMA" | awk '{print $1}')"
    exit 0
  fi
  sleep 1
done

install -m 0644 "$BACKUP/preimage/cloud-hub-api/main.py" "$API"
systemctl restart cloud-hub-api.service
echo 'new API failed health; API pre-image restored' >&2
exit 50
