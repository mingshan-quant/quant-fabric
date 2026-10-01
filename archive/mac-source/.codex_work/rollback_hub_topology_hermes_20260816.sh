#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
TOPOLOGY_BACKUP="$ROOT/08_backups/CODEX-HUB-TOPOLOGY-20260816T062043Z"
HERMES_BACKUP="$ROOT/08_backups/CODEX-HUB-HERMES-UPGRADE-20260816T061700Z"
OLD_HERMES="$ROOT/06_services/hermes/hermes-agent-v0.19.1-20260801T170712Z"
CONTROL_BACKUP="$ROOT/08_backups/CODEX-HUB-DUAL-20260816T065500Z/control_plane_retirement_20260816"

test -d "$TOPOLOGY_BACKUP/preimage"
test -d "$OLD_HERMES"
test -d "$CONTROL_BACKUP/preimage"

for f in autonomy_sleep_wake.py worker_dispatch_gate.py durable_worker_autonomy_monitor.py self_operating_daemon.py daily_report_v6.py daily_control_plane.py observer_candidate_bridge.py safe_task_ingestion.py; do
  install -m 0755 "$TOPOLOGY_BACKUP/preimage/$f" "$ROOT/10_scripts/.$f.rollback-new"
  mv -f "$ROOT/10_scripts/.$f.rollback-new" "$ROOT/10_scripts/$f"
done

for f in worker_security_cutover.py durable_worker_autonomy_orchestrator.py daily_report_v5_drilldown.sh; do
  install -m 0755 "$CONTROL_BACKUP/preimage/$f" "$ROOT/10_scripts/.$f.rollback-new"
  mv -f "$ROOT/10_scripts/.$f.rollback-new" "$ROOT/10_scripts/$f"
done

if [ -f "$CONTROL_BACKUP/retired_cron/quant-fabric-root-global-leap-finalizer.active" ]; then
  install -m 0644 "$CONTROL_BACKUP/retired_cron/quant-fabric-root-global-leap-finalizer.active" \
    /etc/cron.d/quant-fabric-root-global-leap-finalizer
fi
systemctl reload crond

rm -f "$ROOT/10_scripts/topology_policy.py" "$ROOT/09_configs/quant_fabric_topology_v1.json"
install -m 0755 "$HERMES_BACKUP/preimage/hermes_qq_patch_guard.py.before" "$ROOT/10_scripts/hermes_qq_patch_guard.py"
ln -sfn "$OLD_HERMES" "$ROOT/06_services/hermes/hermes-agent"

systemctl daemon-reload
systemctl restart hermes-gateway-cloud-hub.service
systemctl restart hermes-dashboard-cloud-hub.service
systemctl restart quant-fabric-self-operating-daemon.service
systemctl is-active hermes-gateway-cloud-hub.service
systemctl is-active hermes-dashboard-cloud-hub.service
systemctl is-active quant-fabric-self-operating-daemon.service
curl -ksSf --max-time 5 https://127.0.0.1:18443/health >/dev/null
echo ROLLBACK_PASS
