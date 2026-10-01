#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
BACKUP=$BUNDLE/preimage
MAP=$BUNDLE/PHASE1_FILE_MAP.txt
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$BUNDLE/phase1_applied.json"

while IFS='|' read -r rel before_sha after_sha; do
  test -f "$BACKUP/$rel"
  saved=$(/usr/bin/sha256sum "$BACKUP/$rel" | awk '{print $1}')
  test "$saved" = "$before_sha"
done < "$MAP"

while IFS='|' read -r rel before_sha after_sha; do
  target=$ROOT/$rel
  tmp=$(dirname "$target")/."$(basename "$target")".v7r2rollback.$$
  cp -a "$BACKUP/$rel" "$tmp"
  sync "$tmp"
  mv -f "$tmp" "$target"
  actual=$(/usr/bin/sha256sum "$target" | awk '{print $1}')
  test "$actual" = "$before_sha"
done < "$MAP"

"$PY" -m py_compile \
  "$ROOT/10_scripts/strategy_family_proposer.py" \
  "$ROOT/10_scripts/strategy_research_frontend.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/hypothesis_execution_gate.py" \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py" \
  "$ROOT/10_scripts/safe_task_ingestion.py" \
  "$ROOT/10_scripts/bnb_factory_state_v2.py" \
  "$ROOT/10_scripts/daily_report_v6.py"
unzip -tq "$ROOT/11_packages/local-worker-client_windows_v1.zip"
printf '%s\n' 'ROLLBACK_PHASE1_PASS'
