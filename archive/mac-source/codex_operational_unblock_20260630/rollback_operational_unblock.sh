#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=$ROOT/08_backups/operational_unblock_20260630

install -m 0755 "$BACKUP/hub_cognitive_observer.py.pre" \
  "$ROOT/10_scripts/hub_cognitive_observer.py"
install -m 0755 "$BACKUP/append_only_guard.py.pre" \
  "$ROOT/10_scripts/append_only_guard.py"
install -m 0755 "$BACKUP/ica_guard.sh.pre" \
  "$ROOT/10_scripts/ica_guard.sh"
install -m 0755 "$BACKUP/observer_candidate_bridge.py.pre" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"
install -m 0755 "$BACKUP/evidence_index_parameter_matrix_absorber.py.pre" \
  "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py"
install -m 0755 "$BACKUP/bnb_factory_state_v2.py.pre" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py"
install -m 0755 "$BACKUP/pool_health_clean.py.pre" \
  "$ROOT/09_configs/hermes/skills/devops/quant-fabric/scripts/pool_health_clean.py"

# daily_report.sh received a concurrent Hub-side update after the pre-image was
# captured. Restore it only when explicitly requested after a three-way review.
if [ "${ROLLBACK_DAILY_REPORT:-0}" = "1" ]; then
  install -m 0755 "$BACKUP/daily_report.sh.pre" \
    "$ROOT/10_scripts/daily_report.sh"
fi

PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
"$PY" -m py_compile \
  "$ROOT/10_scripts/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/append_only_guard.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/09_configs/hermes/skills/devops/quant-fabric/scripts/pool_health_clean.py"
bash -n "$ROOT/10_scripts/ica_guard.sh"
echo "Rollback code restored. Append-only evidence and lifecycle rows were retained."
