#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
SOURCE=$BUNDLE/phase1c_incoming/v7_market_opportunity_engine.py
TARGET=$ROOT/10_scripts/v7_market_opportunity_engine.py
BACKUP=$BUNDLE/phase1c_preimage/v7_market_opportunity_engine.py
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python
BEFORE=94fc3fe5d6599ee278b9dce8578f42d95c58f2520542e00ba4c01d285f32d559
AFTER=871edb990a62f69f9526060ccdd0d6899a991443884935e6a315869f9f674c1a

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$BUNDLE/phase1b_applied.json"
test ! -f "$BUNDLE/phase1c_applied.json"
test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$BEFORE"
test "$(sha256sum "$SOURCE" | awk '{print $1}')" = "$AFTER"
mkdir -p "$(dirname "$BACKUP")"
cp -a "$TARGET" "$BACKUP"

rollback_on_error() {
  rc=$?
  trap - ERR
  cp -a "$BACKUP" "$TARGET"
  echo "PHASE1C_AUTO_ROLLBACK rc=$rc" >&2
  exit "$rc"
}
trap rollback_on_error ERR

tmp=$(dirname "$TARGET")/."$(basename "$TARGET")".v7r2c.$$
install -m "$(stat -c '%a' "$TARGET")" "$SOURCE" "$tmp"
sync "$tmp"
mv -f "$tmp" "$TARGET"
test "$(sha256sum "$TARGET" | awk '{print $1}')" = "$AFTER"
"$PY" -m py_compile "$TARGET"
"$PY" "$TARGET" --cached-market > "$BUNDLE/phase1c_market_smoke.json"

"$PY" - <<'PY'
import json
from datetime import datetime, timezone
from pathlib import Path

bundle = Path('/opt/quant-fabric/08_backups/v7_r2_research_supply_20260714')
state = json.loads((bundle / 'phase1c_market_smoke.json').read_text(encoding='utf-8'))
rows = state.get('opportunity_candidates') or []
assert {row.get('target_pair') for row in rows} == {
    'BTC/USDT:USDT', 'ETH/USDT:USDT'
}
assert all(row.get('timerange') == '20250515-20260707' for row in rows)
assert state['research_input_state']['cross_asset_ohlcv_1h']['ready'] is False
payload = {
    'event': 'v7_r2_phase1c_applied',
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'durable_contract_owner': 'strategy_family_candidate_state.active_candidate',
    'exact_window_pairs': sorted(row['target_pair'] for row in rows),
    'source_sha256': '871edb990a62f69f9526060ccdd0d6899a991443884935e6a315869f9f674c1a',
    'root_pointer_switched': False,
    'services_restarted': [],
    'trading_boundary_changed': False,
}
tmp = bundle / '.phase1c_applied.json.tmp'
tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
tmp.replace(bundle / 'phase1c_applied.json')
print(json.dumps(payload, sort_keys=True))
PY
trap - ERR
