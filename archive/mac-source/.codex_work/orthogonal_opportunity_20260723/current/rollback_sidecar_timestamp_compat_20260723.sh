#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_sidecar_timestamp_compat_20260723T053808Z/preimage"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

restore() {
  local relative="$1"
  local mode="${2:-0644}"
  install -D -m "$mode" "$BACKUP/$relative" "$ROOT/${relative#opt/quant-fabric/}"
}

restore opt/quant-fabric/10_scripts/strategy_research_frontend.py 0755
restore opt/quant-fabric/11_packages/strategy_family_candidates/BNBOpenInterestImpulseDeleveragingContinuationV1.py
restore opt/quant-fabric/11_packages/strategy_family_candidates/bnb_open_interest_impulse_deleveraging_continuation_v1.contract.json

"$PY" -m py_compile "$ROOT/10_scripts/strategy_research_frontend.py"
"$PY" "$ROOT/10_scripts/strategy_family_candidate_engine.py" >/dev/null

echo "ROLLBACK_SIDECAR_TIMESTAMP_COMPAT_CODE_RESTORED"
echo "Append-only repair receipts remain as historical facts."
