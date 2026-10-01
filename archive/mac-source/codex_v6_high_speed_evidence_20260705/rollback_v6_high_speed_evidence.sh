#!/usr/bin/env bash
set -Eeuo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v6_high_speed_evidence_b11_b13_20260705"
PRE="$BACKUP/preimage"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
REPLACED="$BACKUP/rolled_back_v112327_$STAMP"

mkdir -p "$REPLACED"
cp -a "$ROOT/10_scripts/observer_candidate_bridge.py" "$REPLACED/"
cp -a "$ROOT/10_scripts/self_operating_daemon.py" "$REPLACED/"
cp -a "$ROOT/10_scripts/v6_evolution_shadow.py" "$REPLACED/"
cp -a "$ROOT/10_scripts/hypothesis_execution_gate.py" "$REPLACED/" 2>/dev/null || true
cp -a "$ROOT/09_configs/schemas/freqtrade_fee_sensitivity_task_v1.schema.json" "$REPLACED/" 2>/dev/null || true
cp -a "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json" "$REPLACED/"
cp -a "$ROOT/11_packages/local-worker-client_windows_v1.zip" "$REPLACED/"

install -m 0755 "$PRE/observer_candidate_bridge.py" "$ROOT/10_scripts/observer_candidate_bridge.py"
install -m 0755 "$PRE/self_operating_daemon.py" "$ROOT/10_scripts/self_operating_daemon.py"
install -m 0755 "$PRE/v6_evolution_shadow.py" "$ROOT/10_scripts/v6_evolution_shadow.py"
for target in \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_v1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_v1_1/local_worker_client.py"
do
  install -m 0644 "$PRE/local_worker_client.py" "$target"
done
install -m 0600 "$PRE/worker_manifest.json" "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
install -m 0644 "$PRE/local-worker-client_windows_v1.zip" "$ROOT/11_packages/local-worker-client_windows_v1.zip"
rm -f "$ROOT/10_scripts/hypothesis_execution_gate.py"
rm -f "$ROOT/09_configs/schemas/freqtrade_fee_sensitivity_task_v1.schema.json"
rm -f "$ROOT/14_ledgers/strategy_artifact_registry.json"
rm -f "$ROOT/14_ledgers/baseline_lineage_registry.json"

systemctl restart quant-fabric-self-operating-daemon.service
systemctl is-active --quiet quant-fabric-self-operating-daemon.service
echo "rollback_complete restored=V1.1.23.26 replaced=$REPLACED"
