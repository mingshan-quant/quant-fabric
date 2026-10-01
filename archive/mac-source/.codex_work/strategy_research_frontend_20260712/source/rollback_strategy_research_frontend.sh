#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP="$ROOT/08_backups/codex_strategy_research_frontend_20260712_20260711T231323Z/preimage"

cp -a "$BACKUP/10_scripts/strategy_family_candidate_engine.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/10_scripts/observer_candidate_bridge.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/10_scripts/hypothesis_execution_gate.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/10_scripts/safe_task_ingestion.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/10_scripts/bnb_factory_state_v2.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/10_scripts/daily_report_v6.py" "$ROOT/10_scripts/"
cp -a "$BACKUP/09_configs/hermes/scripts/bnb_factory_state_refresh.sh" "$ROOT/09_configs/hermes/scripts/"
cp -a "$BACKUP/09_configs/hermes/scripts/manifest_version_check.py" "$ROOT/09_configs/hermes/scripts/"

rm -f "$ROOT/10_scripts/strategy_research_frontend.py"
rm -rf "$ROOT/11_packages/strategy_family_candidates"
cp -a "$BACKUP/11_packages/strategy_family_candidates" "$ROOT/11_packages/"
rm -rf "$ROOT/11_packages/local-worker-client_windows_v1"
cp -a "$BACKUP/11_packages/local-worker-client_windows_v1" "$ROOT/11_packages/"
cp -a "$BACKUP/11_packages/local-worker-client_windows_v1.zip" "$ROOT/11_packages/"
cp -a "$BACKUP/11_packages/local-worker-client_windows_v1_manifest.json" "$ROOT/11_packages/"

rm -f "$ROOT/14_ledgers/strategy_research_frontend_state.json"
rm -f "$ROOT/04_reports/strategy_research_frontend_latest.json"

/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11 -m py_compile \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/hypothesis_execution_gate.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/daily_report_v6.py"

echo "rollback_complete: strategy research frontend removed and worker restored to V1.1.23.32"
