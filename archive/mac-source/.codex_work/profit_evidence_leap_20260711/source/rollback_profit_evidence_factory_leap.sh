#!/bin/bash
set -euo pipefail

ROOT=/opt/quant-fabric
BACKUP=/opt/quant-fabric/08_backups/codex_profit_evidence_factory_leap_20260711_20260710T163515Z
PY=/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11

for name in \
  safe_task_ingestion.py \
  observer_candidate_bridge.py \
  hypothesis_execution_gate.py \
  evidence_index_bnb_min_backtest_absorber.py \
  bnb_factory_state_v2.py \
  v6_evolution_shadow.py \
  daily_report_v6.py; do
  install -m 0755 "$BACKUP/preimage/10_scripts/$name" "$ROOT/10_scripts/$name.rollback"
  mv -f "$ROOT/10_scripts/$name.rollback" "$ROOT/10_scripts/$name"
done
install -m 0755 \
  "$BACKUP/preimage/09_configs/hermes/scripts/bnb_factory_state_refresh.sh" \
  "$ROOT/09_configs/hermes/scripts/bnb_factory_state_refresh.sh.rollback"
mv -f "$ROOT/09_configs/hermes/scripts/bnb_factory_state_refresh.sh.rollback" \
  "$ROOT/09_configs/hermes/scripts/bnb_factory_state_refresh.sh"

rm -f "$ROOT/10_scripts/strategy_family_candidate_engine.py"
rm -f "$ROOT/11_packages/strategy_family_candidates/BNBVolatilitySqueezeBreakoutV1.py"
rm -f "$ROOT/11_packages/strategy_family_candidates/bnb_volatility_squeeze_breakout_v1.contract.json"
rmdir "$ROOT/11_packages/strategy_family_candidates" 2>/dev/null || true
rm -f "$ROOT/14_ledgers/strategy_family_candidate_state.json"

if [ -f "$BACKUP/preimage/11_packages/local-worker-client_windows_v1.zip" ]; then
  install -m 0644 "$BACKUP/preimage/11_packages/local-worker-client_windows_v1.zip" \
    "$ROOT/11_packages/local-worker-client_windows_v1.zip.rollback"
  mv -f "$ROOT/11_packages/local-worker-client_windows_v1.zip.rollback" \
    "$ROOT/11_packages/local-worker-client_windows_v1.zip"
  install -m 0644 "$BACKUP/preimage/11_packages/local-worker-client_windows_v1_manifest.json" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json.rollback"
  mv -f "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json.rollback" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
  install -m 0644 \
    "$BACKUP/preimage/11_packages/local-worker-client_windows_v1/local_worker_client.py" \
    "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py.rollback"
  mv -f "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py.rollback" \
    "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
  tmp=$(mktemp -d)
  unzip -q "$BACKUP/preimage/11_packages/local-worker-client_windows_v1.zip" -d "$tmp"
  rm -rf "$ROOT/11_packages/local-worker-client_windows_v1/strategies_to_deploy"
  if [ -d "$tmp/strategies_to_deploy" ]; then
    cp -a "$tmp/strategies_to_deploy" \
      "$ROOT/11_packages/local-worker-client_windows_v1/strategies_to_deploy"
  fi
  rm -rf "$tmp"
fi

for name in strategy_artifact_registry.json baseline_lineage_registry.json bnb_factory_state.json v6_evolution_shadow_state.json strategy_scheduler.json; do
  if [ -f "$BACKUP/preimage/14_ledgers/$name" ]; then
    install -m 0644 "$BACKUP/preimage/14_ledgers/$name" "$ROOT/14_ledgers/$name.rollback"
    mv -f "$ROOT/14_ledgers/$name.rollback" "$ROOT/14_ledgers/$name"
  fi
done

find "$ROOT/10_scripts" "$ROOT/11_packages/local-worker-client_windows_v1" \
  -type d -name __pycache__ -prune -exec rm -rf {} +
$PY -m py_compile \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/hypothesis_execution_gate.py" \
  "$ROOT/10_scripts/evidence_index_bnb_min_backtest_absorber.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/v6_evolution_shadow.py" \
  "$ROOT/10_scripts/daily_report_v6.py" \
  "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
bash -n "$ROOT/09_configs/hermes/scripts/bnb_factory_state_refresh.sh"

echo "Rollback restored Hub scripts and worker V1.1.23.30 package."
echo "Append-only task/result/evidence rows were intentionally retained as audit history."
