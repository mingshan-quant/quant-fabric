#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
BACKUP=$BUNDLE/phase1b_preimage
DERIVED_BACKUP=$BUNDLE/phase1b_derived_preimage
MAP=$BUNDLE/PHASE1B_FILE_MAP.txt
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$BUNDLE/phase1b_applied.json"

while IFS='|' read -r rel before_sha after_sha; do
  test -f "$BACKUP/$rel"
  saved=$(/usr/bin/sha256sum "$BACKUP/$rel" | awk '{print $1}')
  test "$saved" = "$before_sha"
  current=$(/usr/bin/sha256sum "$ROOT/$rel" | awk '{print $1}')
  test "$current" = "$after_sha"
done < "$MAP"

while IFS='|' read -r rel before_sha after_sha; do
  target=$ROOT/$rel
  tmp=$(dirname "$target")/."$(basename "$target")".v7r2brollback.$$
  cp -a "$BACKUP/$rel" "$tmp"
  sync "$tmp"
  mv -f "$tmp" "$target"
  actual=$(/usr/bin/sha256sum "$target" | awk '{print $1}')
  test "$actual" = "$before_sha"
done < "$MAP"

if [ -d "$DERIVED_BACKUP" ]; then
  for rel in \
    14_ledgers/multi_asset_factory_state_v7.json \
    14_ledgers/asset_role_lease_v7.json; do
    if [ -f "$DERIVED_BACKUP/$rel" ]; then
      cp -a "$DERIVED_BACKUP/$rel" "$ROOT/$rel"
    elif [ -f "$DERIVED_BACKUP/$rel.absent" ]; then
      rm -f "$ROOT/$rel"
    fi
  done
fi

"$PY" -m py_compile \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"
printf '%s\n' 'ROLLBACK_PHASE1B_PASS'
