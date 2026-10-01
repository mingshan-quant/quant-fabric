#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
INCOMING=$BUNDLE/phase1b_incoming
BACKUP=$BUNDLE/phase1b_preimage
DERIVED_BACKUP=$BUNDLE/phase1b_derived_preimage
MAP=$BUNDLE/PHASE1B_FILE_MAP.txt
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$BUNDLE/phase1_applied.json"
test -f "$MAP"
test ! -f "$BUNDLE/phase1b_applied.json"

mkdir -p "$BACKUP"
rollback_on_error() {
  rc=$?
  trap - ERR
  if [ "${SOURCE_BACKUP_READY:-0}" = 1 ]; then
    while IFS='|' read -r rel before_sha after_sha; do
      test -f "$BACKUP/$rel" || continue
      target=$ROOT/$rel
      tmp=$(dirname "$target")/."$(basename "$target")".v7r2berror.$$
      cp -a "$BACKUP/$rel" "$tmp"
      mv -f "$tmp" "$target"
    done < "$MAP"
  fi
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
  echo "PHASE1B_AUTO_ROLLBACK rc=$rc" >&2
  exit "$rc"
}
trap rollback_on_error ERR

while IFS='|' read -r rel before_sha after_sha; do
  test -n "$rel"
  current=$(/usr/bin/sha256sum "$ROOT/$rel" | awk '{print $1}')
  test "$current" = "$before_sha" || {
    echo "PREIMAGE_DRIFT $rel expected=$before_sha actual=$current" >&2
    exit 21
  }
  incoming=$(/usr/bin/sha256sum "$INCOMING/$rel" | awk '{print $1}')
  test "$incoming" = "$after_sha" || {
    echo "INCOMING_HASH_MISMATCH $rel expected=$after_sha actual=$incoming" >&2
    exit 22
  }
  mkdir -p "$BACKUP/$(dirname "$rel")"
  cp -a "$ROOT/$rel" "$BACKUP/$rel"
done < "$MAP"
SOURCE_BACKUP_READY=1

while IFS='|' read -r rel before_sha after_sha; do
  target=$ROOT/$rel
  tmp=$(dirname "$target")/."$(basename "$target")".v7r2b.$$
  mode=$(stat -c '%a' "$target")
  install -m "$mode" "$INCOMING/$rel" "$tmp"
  sync "$tmp"
  mv -f "$tmp" "$target"
  actual=$(/usr/bin/sha256sum "$target" | awk '{print $1}')
  test "$actual" = "$after_sha" || {
    echo "POST_INSTALL_HASH_MISMATCH $rel expected=$after_sha actual=$actual" >&2
    exit 23
  }
done < "$MAP"

"$PY" -m py_compile \
  "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  "$ROOT/10_scripts/observer_candidate_bridge.py"

mkdir -p "$DERIVED_BACKUP"
for rel in \
  14_ledgers/multi_asset_factory_state_v7.json \
  14_ledgers/asset_role_lease_v7.json; do
  mkdir -p "$DERIVED_BACKUP/$(dirname "$rel")"
  if [ -f "$ROOT/$rel" ]; then
    cp -a "$ROOT/$rel" "$DERIVED_BACKUP/$rel"
  else
    : > "$DERIVED_BACKUP/$rel.absent"
  fi
done

"$PY" "$ROOT/10_scripts/v7_market_opportunity_engine.py" \
  --cached-market > "$BUNDLE/phase1b_market_smoke.json"
"$PY" "$ROOT/10_scripts/strategy_family_candidate_engine.py" \
  --dry-run > "$BUNDLE/phase1b_candidate_smoke.json"
"$PY" "$ROOT/10_scripts/observer_candidate_bridge.py" \
  --dry-run > "$BUNDLE/phase1b_observer_smoke.json"

"$PY" - <<'PY'
import json
from datetime import datetime, timezone
from pathlib import Path

root = Path('/opt/quant-fabric')
bundle = root / '08_backups/v7_r2_research_supply_20260714'
market = json.loads((bundle / 'phase1b_market_smoke.json').read_text(encoding='utf-8'))
candidate = json.loads((bundle / 'phase1b_candidate_smoke.json').read_text(encoding='utf-8'))
observer = json.loads((bundle / 'phase1b_observer_smoke.json').read_text(encoding='utf-8'))
opportunities = market.get('opportunity_candidates') or []
assert {row.get('target_pair') for row in opportunities} == {
    'BTC/USDT:USDT', 'ETH/USDT:USDT'
}
assert all(row.get('historical_ranges') == {
    '1h': {'start_date': '2025-05-15', 'end_date': '2026-07-07'}
} for row in opportunities)
assert all(row.get('timerange') == '20250515-20260707' for row in opportunities)
active = candidate.get('active_candidate') or {}
assert active.get('stage') == 'DISCOVERY_INFORMATIVE_DATA_BACKFILL_WAIT'
assert active.get('dependency_owner') == 'v7_market_opportunity_engine'
assert observer.get('status') == 'dry_run_planned'
planned = observer.get('planned_tasks') or []
coverage_tasks = [
    row for row in planned if row.get('source_metric') == 'v7_asset_data_coverage'
]
assert {((row.get('params') or {}).get('pair')) for row in coverage_tasks} == {
    'BTC/USDT:USDT', 'ETH/USDT:USDT'
}
assert all((row.get('params') or {}).get('check_only') is False for row in coverage_tasks)
assert all((row.get('params') or {}).get('research_only') is True for row in coverage_tasks)
payload = {
    'event': 'v7_r2_phase1b_applied',
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'exact_window_pairs': sorted(row['target_pair'] for row in opportunities),
    'exact_timerange': '20250515-20260707',
    'candidate_stage': active.get('stage'),
    'observer_smoke_status': observer.get('status'),
    'root_pointer_switched': False,
    'services_restarted': [],
    'trading_boundary_changed': False,
}
tmp = bundle / '.phase1b_applied.json.tmp'
tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
tmp.replace(bundle / 'phase1b_applied.json')
print(json.dumps(payload, sort_keys=True))
PY
trap - ERR
