#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/fee_compactor_linkage_20260627T1855CST

for name in \
  observer_candidate_bridge.py \
  evidence_index_parameter_matrix_absorber.py \
  evidence_index_bnb_min_backtest_absorber.py \
  ledger_reader_audit.py \
  daily_control_plane.py \
  bnb_factory_state_v2.py \
  self_operating_daemon.py \
  ledger_compactor_guard.py \
  daily_report.sh \
  evidence_freshness_probe.py \
  bnb_capability_network_audit.py \
  task_lifecycle_closure_audit.py \
  hub_cognitive_observer.py \
  results_watchdog.py \
  third_eye_breathing_cycle.py \
  v5_runtime_status.py
do
  cp -a "$BACKUP/scripts/$name" "$ROOT/10_scripts/$name"
done

cp -a "$BACKUP/scripts/cloud_hub_api_main.py" "$ROOT/06_services/cloud-hub-api/main.py"
cp -a "$BACKUP/config/evidence_freshness_probe.py" "$ROOT/09_configs/hermes/scripts/evidence_freshness_probe.py"
cp -a "$BACKUP/config/results_watchdog.py" "$ROOT/09_configs/hermes/scripts/results_watchdog.py"
rm -f "$ROOT/09_configs/schemas/bnb_fee_efficiency_matrix_task_v1.schema.json"
systemctl restart cloud-hub-api.service
systemctl is-active cloud-hub-api.service
