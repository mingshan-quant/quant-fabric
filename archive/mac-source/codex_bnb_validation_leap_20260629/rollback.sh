#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/bnb_validation_topology_leap_20260629"
SCRIPTS="$ROOT/10_scripts"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

for name in \
  observer_candidate_bridge.py \
  evidence_index_parameter_matrix_absorber.py \
  bnb_factory_state_v2.py \
  daily_control_plane.py
do
  install -m 0755 "$BACKUP/$name" "$SCRIPTS/$name"
done

"$PY" -m py_compile \
  "$SCRIPTS/observer_candidate_bridge.py" \
  "$SCRIPTS/evidence_index_parameter_matrix_absorber.py" \
  "$SCRIPTS/bnb_factory_state_v2.py" \
  "$SCRIPTS/daily_control_plane.py"

echo "Code rollback complete. Append-only semantic repair records remain auditable."
