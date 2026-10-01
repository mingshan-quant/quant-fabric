#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/bnb_exploration_radar_20260629"
SCRIPTS="$BACKUP/sample_expansion_prepatch"
PACKAGES="$BACKUP/packages_v112324"

for name in \
  observer_candidate_bridge.py \
  evidence_index_parameter_matrix_absorber.py \
  bnb_factory_state_v2.py \
  daily_control_plane.py \
  worker_capability_reconciler.py; do
  install -m 755 "$SCRIPTS/$name" "$ROOT/10_scripts/$name"
done
install -m 644 \
  "$SCRIPTS/bnb_exploration_radar_task_v1.schema.json" \
  "$ROOT/09_configs/schemas/bnb_exploration_radar_task_v1.schema.json"
install -m 755 \
  "$SCRIPTS/manifest_version_check.py" \
  "$ROOT/09_configs/hermes/scripts/manifest_version_check.py"
install -m 755 \
  "$SCRIPTS/ranking_post_gate_guard.py" \
  "$ROOT/10_scripts/ranking_post_gate_guard.py"

install -m 644 \
  "$PACKAGES/local-worker-client_windows_v1.zip" \
  "$ROOT/11_packages/local-worker-client_windows_v1.zip"
install -m 644 \
  "$PACKAGES/local-worker-client_windows_v1_manifest.json" \
  "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
install -m 644 \
  "$PACKAGES/windows/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
install -m 644 \
  "$PACKAGES/v1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_v1/local_worker_client.py"
install -m 644 \
  "$PACKAGES/v1_1/local_worker_client.py" \
  "$ROOT/11_packages/local-worker-client_v1_1/local_worker_client.py"

PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
"$PY" -m py_compile \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/daily_control_plane.py" \
  "$ROOT/10_scripts/worker_capability_reconciler.py"
"$ROOT/09_configs/hermes/scripts/manifest_version_check.py"
echo "Restored Hub V24 artifacts. Workers will self-update through the Hub task chain."
