#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY=CODEX-OPEN-RESEARCH-FRONTIER-20260728T152706Z
BACKUP="$ROOT/08_backups/$DELIVERY"
STAGING="$BACKUP/staging"
PY="$ROOT/06_services/cloud-hub-api/venv/bin/python"
LOCK=/run/lock/quant-fabric-research-observer.lock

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
)

for name in "${scripts[@]}"; do
  cmp -s "$BACKUP/10_scripts/$name" "$ROOT/10_scripts/$name" || {
    echo "ABORT_PREIMAGE_DRIFT:$name" >&2
    exit 20
  }
done
cmp -s \
  "$BACKUP/09_configs/schemas/research_mechanism_registry_v1.json" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json" || {
  echo "ABORT_PREIMAGE_DRIFT:research_mechanism_registry_v1.json" >&2
  exit 21
}

"$PY" -m py_compile "${scripts[@]/#/$STAGING/}"
"$PY" -m json.tool "$STAGING/research_mechanism_registry_v1.json" >/dev/null

exec 9>"$LOCK"
flock -x 9

for name in "${scripts[@]}"; do
  install -m 0755 "$STAGING/$name" "$ROOT/10_scripts/.$name.$$.tmp"
done
install -m 0644 \
  "$STAGING/research_mechanism_registry_v1.json" \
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

sha256sum \
  "${scripts[@]/#/$ROOT/10_scripts/}" \
  "$ROOT/09_configs/schemas/research_mechanism_registry_v1.json" \
  >"$BACKUP/SHA256SUMS.after"

echo "DEPLOYMENT=APPLIED"
echo "DELIVERY=$DELIVERY"

