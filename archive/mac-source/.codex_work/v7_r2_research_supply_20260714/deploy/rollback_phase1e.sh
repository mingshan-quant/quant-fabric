#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/v7_r2_research_supply_20260714/phase1e_absorber_gate_semantics"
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
  "$BACKUP/preimage/evidence_index_bnb_min_backtest_absorber.py" \
  "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py"
atomic_restore \
  "$BACKUP/preimage/hub_cognitive_observer.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py"
"$PY" -m py_compile \
  "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py" \
  "$ROOT/10_scripts/hub_cognitive_observer.py"
echo "PHASE1E_CODE_ROLLED_BACK_APPEND_ONLY_EVIDENCE_RETAINED"
