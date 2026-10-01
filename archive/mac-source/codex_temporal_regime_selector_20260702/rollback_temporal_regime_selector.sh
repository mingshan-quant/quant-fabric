#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_temporal_regime_selector_20260702"

sha256sum -c "$BACKUP/SHA256SUMS.pre_apply"

install -m 0755 \
  "$BACKUP/bnb_factory_state_v2.py.pre_apply" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py"
install -m 0755 \
  "$BACKUP/evidence_index_parameter_matrix_absorber.py.pre_apply" \
  "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py"
install -m 0755 \
  "$BACKUP/observer_candidate_bridge.py.pre_apply" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"

python3 -m py_compile \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/evidence_index_parameter_matrix_absorber.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"

if [[ "${RESTORE_SCHEDULER:-0}" == "1" ]]; then
  install -m 0644 \
    "$BACKUP/strategy_scheduler.json.pre_apply" \
    "$ROOT/14_ledgers/strategy_scheduler.json"
fi

echo "Hub scripts restored. Append-only evidence was intentionally retained."
