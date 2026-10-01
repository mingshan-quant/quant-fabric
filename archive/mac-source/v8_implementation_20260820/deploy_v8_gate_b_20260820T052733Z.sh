#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
STAGE="$BASE/staging"
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
CHANGED=0
FAILURE_STAGE=preflight

wait_http() {
  local url=$1
  local output=$2
  local insecure=${3:-0}
  local attempt
  for attempt in $(seq 1 30); do
    if [[ "$insecure" == 1 ]]; then
      if curl --fail --silent --show-error --insecure \
        --connect-timeout 2 --max-time 5 "$url" > "$output.tmp"; then
        mv "$output.tmp" "$output"
        return 0
      fi
    elif curl --fail --silent --show-error \
      --connect-timeout 2 --max-time 5 "$url" > "$output.tmp"; then
      mv "$output.tmp" "$output"
      return 0
    fi
    sleep 1
  done
  rm -f "$output.tmp"
  return 1
}

rollback_on_error() {
  code=$?
  printf 'V8_GATE_B_FAILURE_STAGE=%s\n' "$FAILURE_STAGE" \
    > "$BASE/deploy_failure_gate_b.txt"
  if [[ "$CHANGED" == 1 ]]; then
    "$BASE/rollback.sh" || true
  fi
  printf 'V8_GATE_B_DEPLOY_FAILED=%s\n' "$code" >&2
  exit "$code"
}
trap rollback_on_error ERR

sha256sum -c "$BASE/PREIMAGE_SHA256SUMS"

active_tasks=$(PYTHONPATH="$STAGE/10_scripts:/opt/quant-fabric/10_scripts" "$PY" -c \
  'from pathlib import Path; from autonomy_sleep_wake import current_tasks; print(current_tasks(Path("/opt/quant-fabric"))["active_count"])')
if [[ "$active_tasks" != 0 ]]; then
  printf 'ACTIVE_TASK_PRECONDITION_FAILED=%s\n' "$active_tasks" >&2
  exit 20
fi

systemctl stop quant-fabric-autonomy-sleep-wake.timer
systemctl stop quant-fabric-self-operating-daemon.service
systemctl stop cloud-hub-api-tls.service
systemctl stop cloud-hub-api.service
systemctl stop crond.service
CHANGED=1
FAILURE_STAGE=install

install -m 0644 "$STAGE/cloud-hub-api/main.py" \
  /opt/quant-fabric/06_services/cloud-hub-api/main.py
for name in \
  active_root_contract.py \
  autonomy_sleep_wake.py \
  canonical_delivery_registry.py \
  engineering_value_gate.py \
  hub_canonical_accept.py \
  hub_cognitive_observer.py \
  observer_candidate_bridge.py \
  safe_task_ingestion.py \
  self_operating_daemon.py \
  v8_canonical_kernel.py \
  worker_dispatch_gate.py; do
  install -m 0755 "$STAGE/10_scripts/$name" "/opt/quant-fabric/10_scripts/$name"
done
install -m 0755 "$STAGE/10_scripts/ica_guard.sh" \
  /opt/quant-fabric/10_scripts/ica_guard.sh

grep -v '/opt/quant-fabric/10_scripts/ica_guard.sh' "$BASE/preimage/root.crontab" \
  > "$BASE/root.crontab.v8"
crontab "$BASE/root.crontab.v8"

FAILURE_STAGE=compile_and_test
"$PY" -m py_compile \
  /opt/quant-fabric/06_services/cloud-hub-api/main.py \
  /opt/quant-fabric/10_scripts/active_root_contract.py \
  /opt/quant-fabric/10_scripts/autonomy_sleep_wake.py \
  /opt/quant-fabric/10_scripts/canonical_delivery_registry.py \
  /opt/quant-fabric/10_scripts/engineering_value_gate.py \
  /opt/quant-fabric/10_scripts/hub_canonical_accept.py \
  /opt/quant-fabric/10_scripts/hub_cognitive_observer.py \
  /opt/quant-fabric/10_scripts/observer_candidate_bridge.py \
  /opt/quant-fabric/10_scripts/safe_task_ingestion.py \
  /opt/quant-fabric/10_scripts/self_operating_daemon.py \
  /opt/quant-fabric/10_scripts/v8_canonical_kernel.py \
  /opt/quant-fabric/10_scripts/worker_dispatch_gate.py

cd "$STAGE"
"$PY" -m unittest -v tests/test_v8_canonical_kernel.py
"$PY" /opt/quant-fabric/10_scripts/v8_canonical_kernel.py init \
  > "$BASE/v8_kernel_init.json"

FAILURE_STAGE=service_start
systemctl start cloud-hub-api.service
systemctl start cloud-hub-api-tls.service
systemctl start quant-fabric-self-operating-daemon.service
systemctl start quant-fabric-autonomy-sleep-wake.timer
systemctl start crond.service
systemctl start quant-fabric-autonomy-sleep-wake.service

FAILURE_STAGE=readiness
wait_http http://127.0.0.1:18081/health "$BASE/api_health_gate_b.json"
wait_http https://127.0.0.1:18080/health "$BASE/api_tls_health_gate_b.json" 1
systemctl is-active cloud-hub-api.service cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service crond.service \
  > "$BASE/services_gate_b.txt"
"$PY" /opt/quant-fabric/10_scripts/v8_canonical_kernel.py status \
  > "$BASE/v8_kernel_status_gate_b.json"
FAILURE_STAGE=postimage_manifest
sha256sum \
  /opt/quant-fabric/06_services/cloud-hub-api/main.py \
  /opt/quant-fabric/10_scripts/*.py \
  /opt/quant-fabric/10_scripts/ica_guard.sh \
  > "$BASE/POST_GATE_B_SHA256SUMS"
trap - ERR
printf 'V8_GATE_B_DEPLOY=PASS\n'
