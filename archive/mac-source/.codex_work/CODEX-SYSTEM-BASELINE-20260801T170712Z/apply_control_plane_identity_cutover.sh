#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX-SYSTEM-BASELINE-20260801T170712Z"
STAGING="$DELIVERY/staging"
ROLLBACK="$ROOT/08_backups/CODEX-SYSTEM-BASELINE-20260801T170712Z/rollback_control_plane_identity_cutover.sh"
LOG="$DELIVERY/apply_control_plane_identity_cutover.log"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
exec > >(tee -a "$LOG") 2>&1

rollback_on_error() {
  rc=$?
  trap - ERR
  echo "CONTROL_PLANE_APPLY_FAILED rc=$rc; starting bounded rollback"
  "$ROLLBACK" --apply || true
  exit "$rc"
}
trap rollback_on_error ERR

test -f "$DELIVERY/DRY_RUN_control_plane_identity_cutover.json"
"$ROLLBACK" --check
{
  wc -l "$ROOT/14_ledgers/tasks.jsonl"
  stat -c '%s %Y %i %n' "$ROOT/14_ledgers/tasks.jsonl"
  sha256sum "$ROOT/14_ledgers/tasks.jsonl"
} > "$DELIVERY/task_ledger_before_identity_cutover.txt"
PYTHONPATH="$STAGING:$ROOT/10_scripts" "$PY" -m py_compile "$STAGING"/*.py

install -m 0755 "$STAGING/worker_dispatch_gate.py" "$ROOT/10_scripts/worker_dispatch_gate.py"
install -m 0755 "$STAGING/self_operating_daemon.py" "$ROOT/10_scripts/self_operating_daemon.py"
install -m 0755 "$STAGING/observer_candidate_bridge.py" "$ROOT/10_scripts/observer_candidate_bridge.py"
install -m 0755 "$STAGING/safe_task_ingestion.py" "$ROOT/10_scripts/safe_task_ingestion.py"
install -m 0755 "$STAGING/worker_identity_selfupdate_immunity.py" "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py"
install -m 0755 "$STAGING/v7_market_opportunity_engine.py" "$ROOT/10_scripts/v7_market_opportunity_engine.py"
install -m 0755 "$STAGING/research_opportunity_compiler.py" "$ROOT/10_scripts/research_opportunity_compiler.py"
install -m 0755 "$STAGING/worker_security_cutover.py" "$ROOT/10_scripts/worker_security_cutover.py"
install -m 0755 "$STAGING/daily_report_v6.py" "$ROOT/10_scripts/daily_report_v6.py"
install -m 0644 "$STAGING/cloud_hub_api_main.py" "$ROOT/06_services/cloud-hub-api/main.py"

systemctl restart cloud-hub-api.service cloud-hub-api-tls.service
systemctl restart quant-fabric-self-operating-daemon.service
sleep 3
systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet cloud-hub-api-tls.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
curl --fail --silent --show-error http://127.0.0.1:18081/health
curl --fail --silent --show-error --insecure https://127.0.0.1:18443/health

cd "$ROOT/06_services/cloud-hub-api"
PYTHONPATH="$ROOT/10_scripts" "$PY" - <<'PY'
import json
import main

workers = main.rebuild_latest_node_state()
print('LATEST_NODE_STATE_REBUILT', json.dumps({
    node: {
        key: workers.get(node, {}).get(key)
        for key in (
            'worker_version', 'package_hash', 'runtime_source_hash',
            'runtime_instance_id', 'startup_owner', 'timestamp',
            'canonical_runtime_observed_at', 'latest_observation_timestamp',
            'identity_conflict',
        )
    }
    for node in ('local-01', 'local-02')
}, sort_keys=True))
print('LOCAL02_CLAIM_GATE', json.dumps(main.worker_identity_status('local-02'), sort_keys=True))
PY

PYTHONPATH="$ROOT/10_scripts" "$PY" "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py"
sleep 2
curl --fail --silent --show-error http://127.0.0.1:18081/health
curl --fail --silent --show-error --insecure https://127.0.0.1:18443/health
sha256sum \
  "$ROOT/06_services/cloud-hub-api/main.py" \
  "$ROOT/10_scripts/worker_dispatch_gate.py" \
  "$ROOT/10_scripts/self_operating_daemon.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/worker_identity_selfupdate_immunity.py" \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/worker_security_cutover.py" \
  "$ROOT/10_scripts/daily_report_v6.py"
{
  wc -l "$ROOT/14_ledgers/tasks.jsonl"
  stat -c '%s %Y %i %n' "$ROOT/14_ledgers/tasks.jsonl"
  sha256sum "$ROOT/14_ledgers/tasks.jsonl"
} > "$DELIVERY/task_ledger_after_identity_cutover.txt"

trap - ERR
echo "CONTROL_PLANE_IDENTITY_CUTOVER_PASS"
