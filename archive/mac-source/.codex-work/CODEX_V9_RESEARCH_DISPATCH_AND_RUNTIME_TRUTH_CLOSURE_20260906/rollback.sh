#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
DELIVERY="$ROOT/04_reports/CODEX_V9_RESEARCH_DISPATCH_AND_RUNTIME_TRUTH_CLOSURE_20260906"
PREIMAGE="$DELIVERY/preimage"
LOCK=/run/lock/quant-fabric-research-observer.lock
PYTHON="$ROOT/06_services/cloud-hub-api/venv/bin/python"

if [[ "${ALLOW_QF_DISPATCH_ROLLBACK:-}" != "1" ]]; then
  printf '%s\n' 'Refusing live rollback without ALLOW_QF_DISPATCH_ROLLBACK=1' >&2
  exit 64
fi

exec 9>"$LOCK"
flock -n 9 || {
  printf '%s\n' 'Observer is active; rollback remains fail-closed.' >&2
  exit 75
}

stamp=$(date -u +%Y%m%dT%H%M%SZ)
runtime_backup="$DELIVERY/rollback_runtime/$stamp"
mkdir -p "$runtime_backup"

for name in \
  daily_report_v6.py \
  observer_candidate_bridge.py \
  research_opportunity_compiler.py \
  strategy_family_candidate_engine.py \
  strategy_family_proposer.py \
  strategy_research_frontend.py
do
  cp -a "$ROOT/10_scripts/$name" "$runtime_backup/$name"
  install -o root -g root -m 0755 "$PREIMAGE/$name" "$ROOT/10_scripts/$name"
  "$PYTHON" -m py_compile "$ROOT/10_scripts/$name"
done

if [[ -f "$ROOT/10_scripts/research_lifecycle_truth.py" ]]; then
  cp -a "$ROOT/10_scripts/research_lifecycle_truth.py" "$runtime_backup/research_lifecycle_truth.py"
  rm -f "$ROOT/10_scripts/research_lifecycle_truth.py"
fi

printf 'rollback_restored_preimage=%s runtime_backup=%s\n' "$PREIMAGE" "$runtime_backup"
