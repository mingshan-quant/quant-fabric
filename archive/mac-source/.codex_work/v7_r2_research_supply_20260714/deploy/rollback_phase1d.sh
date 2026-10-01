#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase1d_dependency_retry_semantics"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

atomic_restore() {
  local source=$1 target=$2
  local temporary
  temporary=$(mktemp "$(dirname "$target")/.${target##*/}.rollback.XXXXXX")
  install -m 0755 "$source" "$temporary"
  sync "$temporary"
  mv -f "$temporary" "$target"
}

sha256sum -c "$BACKUP/SHA256SUMS.preimage"
atomic_restore \
  "$BACKUP/preimage/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py"
atomic_restore \
  "$BACKUP/preimage/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"
"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"
echo "PHASE1D_ROLLED_BACK"
