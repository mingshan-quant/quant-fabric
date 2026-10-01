#!/usr/bin/env bash
set -euo pipefail

STAGE=/tmp/qf-v7-20260713T111232Z
BACKUP=/opt/quant-fabric/08_backups/v7_root_transformation_20260713T111232Z
ROLLBACK="$BACKUP/rollback_v7_to_v6.sh"
HERMES=/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/hermes
export HERMES_HOME=/opt/quant-fabric/09_configs/hermes

rollback_on_error() {
  rc=$?
  trap - ERR
  "$ROLLBACK" "$BACKUP" || true
  exit "$rc"
}
trap rollback_on_error ERR

python3 - <<'PY'
import json
from pathlib import Path

latest = {}
for line in Path('/opt/quant-fabric/14_ledgers/tasks.jsonl').open(errors='ignore'):
    try:
        row = json.loads(line)
    except json.JSONDecodeError:
        continue
    if row.get('task_id'):
        latest[row['task_id']] = row
active = [row for row in latest.values() if str(row.get('status', '')).lower() in {'pending', 'claimed', 'running'}]
if active:
    raise SystemExit(f'active tasks block V7 engineering apply: {len(active)}')
PY

systemctl stop cloud-hub-api.service quant-fabric-self-operating-daemon.service

for name in \
  bnb_factory_state_v2.py \
  daily_report_v6.py \
  evidence_index_bnb_min_backtest_absorber.py \
  hermes_qq_patch_guard.py \
  hub_cognitive_observer.py \
  model_actual_usage_reconciler.py \
  observer_candidate_bridge.py \
  safe_task_ingestion.py \
  self_operating_daemon.py \
  v6_model_cost_router.py \
  v7_market_opportunity_engine.py; do
  install -m 0755 "$STAGE/scripts/$name" "/opt/quant-fabric/10_scripts/$name.new"
  mv -f "/opt/quant-fabric/10_scripts/$name.new" "/opt/quant-fabric/10_scripts/$name"
done

install -m 0755 "$STAGE/scripts/daily_report.sh" /opt/quant-fabric/10_scripts/daily_report.sh.new
mv -f /opt/quant-fabric/10_scripts/daily_report.sh.new /opt/quant-fabric/10_scripts/daily_report.sh
install -m 0644 "$STAGE/services/cloud-hub-api_main.py" /opt/quant-fabric/06_services/cloud-hub-api/main.py.new
mv -f /opt/quant-fabric/06_services/cloud-hub-api/main.py.new /opt/quant-fabric/06_services/cloud-hub-api/main.py
install -m 0644 "$STAGE/root/distributed_quant_self_operating_root_v7.txt" /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt.new
mv -f /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt.new /opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v7.txt

mkdir -p \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d
install -m 0644 "$STAGE/systemd/quant-fabric-worker-immunity-monitor.service.d-v7-hardening.conf" \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.service.d/v7-hardening.conf
install -m 0644 "$STAGE/systemd/quant-fabric-worker-immunity-monitor.timer.d-v7-schedule.conf" \
  /etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf

"$HERMES" cron pause 349b8150a0c1
"$HERMES" cron pause 8b9e9eaeca3d

systemctl daemon-reload
systemctl reset-failed quant-fabric-worker-immunity-monitor.service || true
systemctl enable --now quant-fabric-worker-immunity-monitor.timer
systemctl restart cloud-hub-api.service quant-fabric-self-operating-daemon.service

systemctl is-active --quiet cloud-hub-api.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
for _ in $(seq 1 30); do
  if curl --fail --silent http://127.0.0.1:18080/health >/dev/null; then
    break
  fi
  sleep 1
done
curl --fail --silent --show-error http://127.0.0.1:18080/health >/dev/null

trap - ERR
echo "V7_ENGINEERING_APPLIED_ROOT_POINTER_UNCHANGED"
