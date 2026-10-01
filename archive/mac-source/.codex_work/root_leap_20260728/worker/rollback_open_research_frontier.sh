#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY=CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z
BACKUP="$ROOT/08_backups/$DELIVERY"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
LOCK=/run/lock/quant-fabric-research-observer.lock
PACKAGE_LOCK=/run/lock/quant-fabric-worker-package.lock

scripts=(
  research_opportunity_compiler.py
  strategy_family_proposer.py
  strategy_research_frontend.py
  strategy_family_candidate_engine.py
  observer_candidate_bridge.py
  hypothesis_execution_gate.py
  evidence_index_bnb_min_backtest_absorber.py
  research_identity_v7.py
  daily_report_v6.py
  hub_cognitive_observer.py
)

exec 9>"$LOCK"
flock -x 9
exec 8>"$PACKAGE_LOCK"
flock -x 8

for name in "${scripts[@]}"; do
  install -m 0755 "$BACKUP/10_scripts/$name" "$ROOT/10_scripts/.$name.$$.tmp"
done
install -m 0644 \
  "$BACKUP/09_configs/schemas/research_mechanism_registry_v1.json" \
  "$ROOT/09_configs/schemas/.research_mechanism_registry_v1.json.$$.tmp"

for name in "${scripts[@]}"; do
  mv -f "$ROOT/10_scripts/.$name.$$.tmp" "$ROOT/10_scripts/$name"
done
mv -f \
  "$ROOT/09_configs/schemas/.research_mechanism_registry_v1.json.$$.tmp" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json"

"$PY" -m py_compile "${scripts[@]/#/$ROOT/10_scripts/}"
"$PY" -m json.tool \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json" >/dev/null

for name in "${scripts[@]}"; do
  cmp -s "$BACKUP/10_scripts/$name" "$ROOT/10_scripts/$name"
done
cmp -s \
  "$BACKUP/09_configs/schemas/research_mechanism_registry_v1.json" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json"

if [[ -d "$BACKUP/preimage/worker_package" ]]; then
  install -m 0644 \
    "$BACKUP/preimage/worker_package/local_worker_client.py" \
    "$ROOT/11_packages/local-worker-client_windows_v1/.local_worker_client.py.$$.tmp"
  install -m 0644 \
    "$BACKUP/preimage/worker_package/local-worker-client_windows_v1.zip" \
    "$ROOT/11_packages/.local-worker-client_windows_v1.zip.$$.tmp"
  install -m 0644 \
    "$BACKUP/preimage/worker_package/local-worker-client_windows_v1_manifest.json" \
    "$ROOT/11_packages/.local-worker-client_windows_v1_manifest.json.$$.tmp"
  mv -f \
    "$ROOT/11_packages/local-worker-client_windows_v1/.local_worker_client.py.$$.tmp" \
    "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
  mv -f \
    "$ROOT/11_packages/.local-worker-client_windows_v1.zip.$$.tmp" \
    "$ROOT/11_packages/local-worker-client_windows_v1.zip"
  mv -f \
    "$ROOT/11_packages/.local-worker-client_windows_v1_manifest.json.$$.tmp" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
  cmp -s \
    "$BACKUP/preimage/worker_package/local_worker_client.py" \
    "$ROOT/11_packages/local-worker-client_windows_v1/local_worker_client.py"
  cmp -s \
    "$BACKUP/preimage/worker_package/local-worker-client_windows_v1.zip" \
    "$ROOT/11_packages/local-worker-client_windows_v1.zip"
  cmp -s \
    "$BACKUP/preimage/worker_package/local-worker-client_windows_v1_manifest.json" \
    "$ROOT/11_packages/local-worker-client_windows_v1_manifest.json"
fi

echo "ROLLBACK=RESTORED_AND_VERIFIED"
