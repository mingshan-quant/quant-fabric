#!/usr/bin/env bash
set -euo pipefail

BASE=/opt/quant-fabric/08_backups/v8_root_implementation_20260820T052733Z
STAGE="$BASE/staging/00_root_seed"
ROOT_SEED=/opt/quant-fabric/00_root_seed
NEW_ROOT="$ROOT_SEED/distributed_quant_self_operating_root_v8.txt"
POINTER="$ROOT_SEED/current_root_package.json"
TEXT_POINTER="$ROOT_SEED/current_root_package.txt"
PY=/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
EXPECTED_POINTER=1a61d0c628221a80e8cca1b59cd672adcd40f6074ea4f0ceaffe0bf8bf947f1d
EXPECTED_ROOT=af5e176d9ee2dad5b3890c13b30c6ef1ab063683310a7fd6672438c3e532ab5b
NEW_ROOT_SHA=aeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1
CHANGED=0

restore() {
  local code=$?
  if [[ "$CHANGED" == 1 ]]; then
    install -m 0644 "$BASE/preimage/opt/quant-fabric/00_root_seed/current_root_package.json" "$POINTER.tmp.rollback"
    install -m 0644 "$BASE/preimage/opt/quant-fabric/00_root_seed/current_root_package.txt" "$TEXT_POINTER.tmp.rollback"
    "$PY" - "$POINTER.tmp.rollback" "$TEXT_POINTER.tmp.rollback" <<'PY'
import os,sys
for raw in sys.argv[1:]:
    path=os.open(raw,os.O_RDONLY); os.fsync(path); os.close(path)
PY
    mv -f "$POINTER.tmp.rollback" "$POINTER"
    mv -f "$TEXT_POINTER.tmp.rollback" "$TEXT_POINTER"
    if [[ -e "$NEW_ROOT" ]]; then
      install -d -m 700 "$BASE/root_activation_quarantine"
      mv "$NEW_ROOT" "$BASE/root_activation_quarantine/distributed_quant_self_operating_root_v8.failed.$(date -u +%Y%m%dT%H%M%SZ).txt"
    fi
    systemctl start quant-fabric-autonomy-sleep-wake.service || true
  fi
  printf 'V8_ROOT_ACTIVATION_FAILED=%s\n' "$code" >&2
  exit "$code"
}
trap restore ERR

test "$(sha256sum "$POINTER" | awk '{print $1}')" = "$EXPECTED_POINTER"
test "$(sha256sum "$ROOT_SEED/distributed_quant_self_operating_root_v7.txt" | awk '{print $1}')" = "$EXPECTED_ROOT"
test "$(sha256sum "$STAGE/distributed_quant_self_operating_root_v8.txt" | awk '{print $1}')" = "$NEW_ROOT_SHA"
test ! -e "$NEW_ROOT"

active_tasks=$(PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" -c \
  'from pathlib import Path; from autonomy_sleep_wake import current_tasks; print(current_tasks(Path("/opt/quant-fabric"))["active_count"])')
test "$active_tasks" = 0
"$PY" /opt/quant-fabric/10_scripts/v8_canonical_kernel.py status > "$BASE/v8_kernel_pre_activation.json"
"$PY" - "$BASE/v8_kernel_pre_activation.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1],encoding='utf-8'))
assert r['integrity']=='ok',r
assert r['counts']['pending_outbox']==0,r
PY
"$PY" - <<'PY'
import json
r=json.load(open('/opt/quant-fabric/14_ledgers/level_gate_v2.json',encoding='utf-8'))
assert r['current_level']=='L6',r
assert r['verified_positive']==0,r
assert r['forward_candidate']==0,r
assert r['live_small_readiness']=='NOT_READY',r
PY
systemctl is-active cloud-hub-api.service cloud-hub-api-tls.service \
  quant-fabric-self-operating-daemon.service crond.service \
  > "$BASE/services_pre_root_activation.txt"

install -m 0644 "$STAGE/distributed_quant_self_operating_root_v8.txt" "$NEW_ROOT"
CHANGED=1
test "$(sha256sum "$NEW_ROOT" | awk '{print $1}')" = "$NEW_ROOT_SHA"
sha256sum "$NEW_ROOT" > "$BASE/root_file_write_event.SHA256"

install -m 0644 "$STAGE/current_root_package_v8.json" "$POINTER.tmp.v8"
"$PY" - "$POINTER.tmp.v8" <<'PY'
import json,os,sys
p=sys.argv[1]
value=json.load(open(p,encoding='utf-8'))
assert value['version']=='V8.0'
fd=os.open(p,os.O_RDONLY); os.fsync(fd); os.close(fd)
PY
mv -f "$POINTER.tmp.v8" "$POINTER"

"$PY" - "$TEXT_POINTER.tmp.v8" <<'PY'
import os,sys
p=sys.argv[1]
body='''V8.0\n分布式量化协作组V8.0双生产节点根级落盘版\n/opt/quant-fabric/00_root_seed/distributed_quant_self_operating_root_v8.txt\naeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1\nGENERATED_NON_CANONICAL_COMPATIBILITY_VIEW\n'''
fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644)
with os.fdopen(fd,'w',encoding='utf-8') as f:
    f.write(body); f.flush(); os.fsync(f.fileno())
PY
mv -f "$TEXT_POINTER.tmp.v8" "$TEXT_POINTER"

systemctl start quant-fabric-autonomy-sleep-wake.service
PYTHONPATH=/opt/quant-fabric/10_scripts "$PY" - <<'PY' \
  > /opt/quant-fabric/04_reports/v8_root_activation_smoke_20260820.json
import json,sqlite3
from pathlib import Path
from datetime import datetime,timezone
from active_root_contract import load_active_root
from autonomy_sleep_wake import current_tasks
from daily_report_v6 import root_report_generation
from self_operating_daemon import root_package_manifest,active_root_supports_task_owner_contract
from v7_market_opportunity_engine import current_root_identity,is_supported_root_active
from worker_dispatch_gate import evaluate_worker_dispatch

root=Path('/opt/quant-fabric')
active=load_active_root(root)
tasks=current_tasks(root)
level=json.load(open(root/'14_ledgers/level_gate_v2.json',encoding='utf-8'))
sleep=json.load(open(root/'14_ledgers/autonomy_sleep_wake_state.json',encoding='utf-8'))
safe=evaluate_worker_dispatch('local-01',task_risk_class='OBSERVABILITY_READ_ONLY')
live=evaluate_worker_dispatch('local-01',task_risk_class='LIVE_TRADING')
conn=sqlite3.connect(root/'14_ledgers/v8_canonical_core.sqlite3')
kernel={
  'integrity':conn.execute('pragma integrity_check').fetchone()[0],
  'commands':conn.execute('select count(*) from commands').fetchone()[0],
  'commits':conn.execute('select count(*) from commits').fetchone()[0],
  'outbox':conn.execute('select count(*) from outbox').fetchone()[0],
  'pending_outbox':conn.execute('select count(*) from outbox where projected_at is null').fetchone()[0],
}
conn.close()
checks={
  'strict_active_root':active['version']=='V8.0' and active['sha256']=='aeda74ec8cc2cef4cedc5a8b7ff1dc317504de559875ff1a82614ce9d14402d1',
  'daemon_root_consumer':root_package_manifest()['version']=='V8.0' and active_root_supports_task_owner_contract(),
  'market_opportunity_consumer':is_supported_root_active() and current_root_identity()['version']=='V8.0',
  'daily_report_consumer':root_report_generation('V8.0')=='V8',
  'active_tasks_zero':tasks['active_count']==0,
  'kernel_integrity':kernel['integrity']=='ok' and kernel['pending_outbox']==0,
  'safe_dispatch':safe['decision']=='ALLOW',
  'live_fail_closed':live['decision']=='DEFER_EXTERNAL_BLOCKER',
  'trading_gates_unchanged':level['current_level']=='L6' and level['verified_positive']==0 and level['forward_candidate']==0 and level['live_small_readiness']=='NOT_READY',
  'low_cost_wait':sleep.get('mode')=='LOW_COST_WAIT',
}
report={
  'schema_version':'v8-root-activation-smoke-v1',
  'generated_at':datetime.now(timezone.utc).isoformat(),
  'active_root':{k:active[k] for k in ('path','sha256','version','revision','pointer_sha256')},
  'consumers':{'daemon':root_package_manifest(),'market_opportunity':current_root_identity(),'daily_report_generation':root_report_generation('V8.0')},
  'kernel':kernel,'task_state':{'active_count':tasks['active_count']},
  'risk_gate':{'safe':safe,'live':live},
  'trading_gate':{k:level[k] for k in ('current_level','verified_positive','forward_candidate','live_small_readiness')},
  'operating_state':{'mode':sleep.get('mode'),'reason':sleep.get('reason')},
  'checks':checks,
  'status':'PASS' if all(checks.values()) else 'FAIL',
}
print(json.dumps(report,ensure_ascii=False,indent=2))
if report['status']!='PASS':raise SystemExit(1)
PY

sha256sum "$POINTER" "$TEXT_POINTER" "$NEW_ROOT" \
  /opt/quant-fabric/04_reports/v8_root_activation_smoke_20260820.json \
  > "$BASE/ROOT_ACTIVATION_SHA256SUMS"
trap - ERR
printf 'V8_ROOT_ACTIVATION=PASS\n'
