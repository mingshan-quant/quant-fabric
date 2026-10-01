#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/exit_signal_parameter_effectiveness_20260627T2300CST"
PACKAGES="$ROOT/11_packages"
SCRIPTS="$ROOT/10_scripts"

cp "$BACKUP/packages/local_worker_client_windows_v1.py.before" \
  "$PACKAGES/local-worker-client_windows_v1/local_worker_client.py"
cp "$BACKUP/packages/local_worker_client_v1_1.py.before" \
  "$PACKAGES/local-worker-client_v1_1/local_worker_client.py"
cp "$BACKUP/packages/local-worker-client_windows_v1.zip.before" \
  "$PACKAGES/local-worker-client_windows_v1.zip"
cp "$BACKUP/packages/local-worker-client_windows_v1_manifest.json.before" \
  "$PACKAGES/local-worker-client_windows_v1_manifest.json"
cp "$BACKUP/scripts/observer_candidate_bridge.py" \
  "$SCRIPTS/observer_candidate_bridge.py"
cp "$BACKUP/scripts/evidence_index_parameter_matrix_absorber.py" \
  "$SCRIPTS/evidence_index_parameter_matrix_absorber.py"
cp "$BACKUP/scripts/bnb_factory_state_v2.py" \
  "$SCRIPTS/bnb_factory_state_v2.py"
cp "$BACKUP/scripts/daily_control_plane.py" \
  "$SCRIPTS/daily_control_plane.py"

echo "Hub files restored. Run manifest_version_check.py to let workers self-update through the standard task chain."
