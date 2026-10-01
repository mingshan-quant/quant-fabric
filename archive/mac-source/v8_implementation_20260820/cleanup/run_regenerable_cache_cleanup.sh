#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_regenerable_cache_cleanup_20260820T064300Z
ROOT=/opt/quant-fabric
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
EXPECTED_ROOT=aeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1

test "$(sha256sum "$BASE/DRY_RUN.json" | awk '{print $1}')" = "$(cat "$BASE/DRY_RUN.sha256")"
test "$(sha256sum "$ROOT/00_root_seed/distributed_quant_self_operating_root_v8.txt" | awk '{print $1}')" = "$EXPECTED_ROOT"
test -z "$(pgrep -af '(^|/)(pip|uv|npm|dnf)( |$)' || true)"

du -sb /root/.cache/pip /root/.cache/uv /root/.npm /var/cache/dnf \
  > "$BASE/cache_bytes_before.txt"
df -B1 "$ROOT" > "$BASE/df_before.txt"
find "$ROOT/08_backups/v8_root_implementation_20260820T052733Z/staging" \
  -type f -name '._*' -printf '%s %p\n' > "$BASE/appledouble_before.txt"

rm -rf /root/.cache/pip /root/.cache/uv /root/.npm /var/cache/dnf
install -d -m 0700 /root/.cache/pip /root/.cache/uv /root/.npm
install -d -m 0755 /var/cache/dnf
find "$ROOT/08_backups/v8_root_implementation_20260820T052733Z/staging" \
  -type f -name '._*' -delete

du -sb /root/.cache/pip /root/.cache/uv /root/.npm /var/cache/dnf \
  > "$BASE/cache_bytes_after.txt"
df -B1 "$ROOT" > "$BASE/df_after.txt"
find "$ROOT/08_backups/v8_root_implementation_20260820T052733Z/staging" \
  -type f -name '._*' -printf '%s %p\n' > "$BASE/appledouble_after.txt"

PYTHONPATH="$ROOT/10_scripts" "$PY" - "$BASE" <<'PY'
import json,sqlite3,subprocess,sys
from pathlib import Path
from active_root_contract import load_active_root
base=Path(sys.argv[1]); root=Path('/opt/quant-fabric')
def du(path):
 return sum(int(line.split()[0]) for line in path.read_text().splitlines() if line.strip())
before=du(base/'cache_bytes_before.txt')+sum(int(line.split()[0]) for line in (base/'appledouble_before.txt').read_text().splitlines() if line.strip())
after=du(base/'cache_bytes_after.txt')+sum(int(line.split()[0]) for line in (base/'appledouble_after.txt').read_text().splitlines() if line.strip())
conn=sqlite3.connect(root/'14_ledgers/v8_canonical_core.sqlite3')
kernel={'integrity':conn.execute('pragma integrity_check').fetchone()[0],'pending_outbox':conn.execute('select count(*) from outbox where projected_at is null').fetchone()[0]}
conn.close()
state=json.load(open(root/'14_ledgers/canonical_delivery_registry_state.json',encoding='utf-8'))
level=json.load(open(root/'14_ledgers/level_gate_v2.json',encoding='utf-8'))
services=subprocess.check_output(['systemctl','is-active','cloud-hub-api.service','cloud-hub-api-tls.service','quant-fabric-self-operating-daemon.service','hermes-gateway-cloud-hub.service','crond.service'],text=True).splitlines()
report={
 'schema_version':'v8-regenerable-cache-cleanup-result-v1',
 'active_root':load_active_root(root),
 'bytes_before':before,'bytes_after':after,'bytes_reclaimed':before-after,
 'appledouble_remaining':len((base/'appledouble_after.txt').read_text().splitlines()),
 'kernel':kernel,'services':services,
 'registry':{k:state.get(k) for k in ('delivery_count','canonical_accepted_count','new_unreviewed_count','changed_this_refresh')},
 'hard_gates':{k:level.get(k) for k in ('current_level','verified_positive','forward_candidate','live_small_readiness')},
}
assert report['active_root']['sha256']=='aeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1'
assert kernel=={'integrity':'ok','pending_outbox':0}
assert all(value=='active' for value in services)
assert report['appledouble_remaining']==0
assert level['current_level']=='L6' and level['verified_positive']==0 and level['forward_candidate']==0 and level['live_small_readiness']=='NOT_READY'
(base/'cleanup_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
PY

sha256sum "$BASE/DRY_RUN.json" "$BASE/cleanup_result.json" \
  > "$BASE/CLEANUP_SHA256SUMS"
printf 'V8_REGENERABLE_CACHE_CLEANUP=PASS\n'
