#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/08_backups/codex_microstructure_continuity_v112338_20260723T052038Z"
BACKUP="$DELIVERY/preimage"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

restore() {
  local relative="$1"
  local mode="${2:-0644}"
  install -D -m "$mode" "$BACKUP/$relative" "$ROOT/${relative#opt/quant-fabric/}"
}

restore opt/quant-fabric/10_scripts/strategy_research_frontend.py 0755
restore opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py 0755
restore opt/quant-fabric/10_scripts/observer_candidate_bridge.py 0755
restore opt/quant-fabric/10_scripts/safe_task_ingestion.py 0755
restore opt/quant-fabric/09_configs/schemas/research_mechanism_registry_v1.json
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json
restore opt/quant-fabric/11_packages/strategy_family_candidates/bnb_open_interest_impulse_deleveraging_continuation_v1.contract.json
restore opt/quant-fabric/11_packages/strategy_family_candidates/strategy_family_recipe_catalog.json

"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"

echo "ROLLBACK_MICROSTRUCTURE_CONTINUITY_V112338_CODE_RESTORED"
echo "Workers must consume the restored V1.1.23.37 manifest through the standard self-update chain."
