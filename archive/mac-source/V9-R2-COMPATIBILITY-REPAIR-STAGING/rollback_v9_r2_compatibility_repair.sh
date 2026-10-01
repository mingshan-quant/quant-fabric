#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/CODEX-V9-R2-COMPATIBILITY-REPAIR-20260825T013700Z"

restore() {
  local relative=$1
  cp -p "$BACKUP/preimage/$relative" "$ROOT/$relative"
}

restore 10_scripts/autonomy_sleep_wake.py
restore 10_scripts/canonical_delivery_registry.py
restore 10_scripts/daily_report_v6.py
restore 10_scripts/durable_worker_autonomy_monitor.py
restore 10_scripts/forward_gate_preparer.py
restore 10_scripts/hub_canonical_accept.py
restore 10_scripts/safe_task_ingestion.py
restore 10_scripts/self_operating_daemon.py
restore 10_scripts/worker_dispatch_gate.py
restore 10_scripts/worker_sleep_sentinel.sh
restore 06_services/cloud-hub-api/main.py
restore 09_configs/hermes/skills/devops/quant-fabric/references/forward-gate-auto-preparer.md
cp -p "$BACKUP/canonical_delivery_acceptance_v3.schema.json.preimage" \
  "$ROOT/09_configs/schemas/canonical_delivery_acceptance_v3.schema.json"
rm -f "$ROOT/09_configs/v9_r2_compatibility_contract.json"

if [ -d "$BACKUP/retired_active_artifacts" ]; then
  find "$BACKUP/retired_active_artifacts" -maxdepth 1 -type f -exec cp -p {} "$ROOT/10_scripts/" \;
fi

"$ROOT/06_services/cloud-hub-api/venv/bin/python" -m py_compile \
  "$ROOT/10_scripts/durable_worker_autonomy_monitor.py" \
  "$ROOT/10_scripts/autonomy_sleep_wake.py" \
  "$ROOT/10_scripts/worker_dispatch_gate.py" \
  "$ROOT/10_scripts/hub_canonical_accept.py" \
  "$ROOT/10_scripts/canonical_delivery_registry.py" \
  "$ROOT/06_services/cloud-hub-api/main.py"
systemctl restart cloud-hub-api.service
systemctl restart quant-fabric-self-operating-daemon.service
systemctl start quant-fabric-autonomy-sleep-wake.service
echo "V9-R2 rollback restored pre-image; reports remain append-only historical evidence."
