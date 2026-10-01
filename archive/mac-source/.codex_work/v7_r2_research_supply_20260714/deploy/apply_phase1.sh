#!/usr/bin/env bash
set -euo pipefail

ROOT=/opt/quant-fabric
BUNDLE=$ROOT/08_backups/v7_r2_research_supply_20260714
INCOMING=$BUNDLE/incoming
BACKUP=$BUNDLE/preimage
MAP=$BUNDLE/PHASE1_FILE_MAP.txt
LOCK=/run/lock/quant-fabric-v7-r2-deploy.lock
PY=$ROOT/06_services/cloud-hub-api/venv/bin/python

exec 9>"$LOCK"
flock -n 9 || { echo "DEPLOY_LOCK_BUSY" >&2; exit 20; }
test -f "$MAP"
test ! -f "$BUNDLE/phase1_applied.json"

mkdir -p "$BACKUP"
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

while IFS='|' read -r rel before_sha after_sha; do
  target=$ROOT/$rel
  tmp=$(dirname "$target")/."$(basename "$target")".v7r2.$$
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
"$PY" - <<'PY'
import hashlib
import json
from pathlib import Path
root = Path('/opt/quant-fabric')
zip_path = root / '11_packages/local-worker-client_windows_v1.zip'
manifest_path = root / '11_packages/local-worker-client_windows_v1_manifest.json'
manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
actual = hashlib.sha256(zip_path.read_bytes()).hexdigest()
assert manifest['current_worker_version'] == 'V1.1.23.34'
assert manifest['package_hash'] == actual
assert 'informative_pair_data_bridge_v1123_34' in manifest['capabilities']
PY

"$PY" - <<'PY'
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
root = Path('/opt/quant-fabric')
bundle = root / '08_backups/v7_r2_research_supply_20260714'
rows = []
for raw in (bundle / 'PHASE1_FILE_MAP.txt').read_text().splitlines():
    rel, before_sha, after_sha = raw.split('|')
    rows.append({'path': str(root / rel), 'before_sha256': before_sha, 'after_sha256': after_sha})
payload = {
    'event': 'v7_r2_phase1_applied',
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'files': rows,
    'root_pointer_switched': False,
    'services_restarted': [],
    'worker_target_version': 'V1.1.23.34',
    'trading_boundary_changed': False,
}
tmp = bundle / '.phase1_applied.json.tmp'
tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n', encoding='utf-8')
tmp.replace(bundle / 'phase1_applied.json')
print(json.dumps(payload, sort_keys=True))
PY
