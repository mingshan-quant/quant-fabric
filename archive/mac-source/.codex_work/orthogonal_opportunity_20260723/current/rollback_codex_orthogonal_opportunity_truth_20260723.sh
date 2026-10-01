#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_orthogonal_opportunity_truth_20260723T041437Z/preimage"
PREDEPLOYMENT="$ROOT/08_backups/codex_orthogonal_opportunity_truth_20260723T041437Z/predeployment_latest"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"

restore() {
  local relative="$1"
  local mode="${2:-0644}"
  install -D -m "$mode" "$BACKUP/$relative" "$ROOT/${relative#opt/quant-fabric/}"
}

restore opt/quant-fabric/10_scripts/research_opportunity_compiler.py 0755
restore opt/quant-fabric/10_scripts/strategy_family_proposer.py 0755
restore opt/quant-fabric/10_scripts/strategy_research_frontend.py 0755
restore opt/quant-fabric/10_scripts/strategy_family_candidate_engine.py 0755
restore opt/quant-fabric/10_scripts/observer_candidate_bridge.py 0755
restore opt/quant-fabric/10_scripts/safe_task_ingestion.py 0755
restore opt/quant-fabric/10_scripts/evidence_index_bnb_min_backtest_absorber.py 0755
restore opt/quant-fabric/10_scripts/canonical_research_evidence.py 0755
restore opt/quant-fabric/10_scripts/canonical_delivery_registry.py 0755
restore opt/quant-fabric/10_scripts/daily_report_v6.py 0755
restore opt/quant-fabric/10_scripts/update_delivery_observer_job.py 0755
restore opt/quant-fabric/09_configs/schemas/research_mechanism_registry_v1.json
restore opt/quant-fabric/09_configs/hermes/skills/devops/quant-fabric-self-operating/SKILL.md
install -D -m 0644 \
  "$PREDEPLOYMENT/opt/quant-fabric/09_configs/hermes/cron/jobs.json" \
  "$ROOT/09_configs/hermes/cron/jobs.json"
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1/local_worker_client.py
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1.zip
restore opt/quant-fabric/11_packages/local-worker-client_windows_v1_manifest.json

rm -f \
  "$ROOT/09_configs/schemas/canonical_delivery_acceptance_v2.schema.json" \
  "$ROOT/09_configs/schemas/freqtrade_microstructure_sidecar_task_v1.schema.json"

"$PY" -m py_compile \
  "$ROOT/10_scripts/research_opportunity_compiler.py" \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py" \
  "$ROOT/10_scripts/canonical_research_evidence.py" \
  "$ROOT/10_scripts/canonical_delivery_registry.py" \
  "$ROOT/10_scripts/daily_report_v6.py"

echo "ROLLBACK_CODE_RESTORED"
echo "Workers require the standard manifest self-update chain to return to V1.1.23.36."
