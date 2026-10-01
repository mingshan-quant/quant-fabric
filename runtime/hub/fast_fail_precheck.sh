#!/bin/bash
# fast_fail_precheck V2 -- Hub side, safe-reader/quarantine aware.
# Known malformed historical rows stay visible in sidecar but no longer fail-close
# the whole task assessment path.
set -u
PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
if [ ! -x "$PY" ]; then PY=python3; fi
export LEDGERS=/opt/quant-fabric/14_ledgers
export SCRIPTS=/opt/quant-fabric/10_scripts
export LOG=/opt/quant-fabric/05_logs/cron

echo "=== FAST_FAIL_PRECHECK $(date -Iseconds) ==="

"$PY" <<'PYFAST'
import json, os, sys, time
from pathlib import Path

sys.path.insert(0, os.environ.get('SCRIPTS', '/opt/quant-fabric/10_scripts'))
from jsonl_safe_reader import read_jsonl_tail, upsert_quarantine_entries

LEDGERS = Path(os.environ.get('LEDGERS', '/opt/quant-fabric/14_ledgers'))
NOW = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())

def append_jsonl(path, payload):
    with Path(path).open('a', encoding='utf-8') as f:
        f.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + '\n')

try:
    state=json.load(open(LEDGERS/'latest_node_state.json'))
except Exception as exc:
    print('PRECHECK BLOCK: latest_node_state parse failed: %s' % type(exc).__name__)
    raise SystemExit(2)
try:
    topology=json.load(open(LEDGERS.parent/'09_configs'/'quant_fabric_topology_v1.json'))
except Exception as exc:
    print('PRECHECK BLOCK: topology parse failed: %s' % type(exc).__name__)
    raise SystemExit(2)
active_nodes=set(topology.get('active_worker_nodes') or [])
workers = {}
for nid,d in (state.get('workers') or {}).items():
    workers[nid] = {
        'version': d.get('worker_version','?'),
        'caps': d.get('capabilities',[]),
        'supported': d.get('supported_task_types',[]),
        'cpu': d.get('cpu_percent',0),
        'disk': d.get('disk_free_gb',0),
        'status': d.get('status','?'),
    }

issues = []
tasks_path = LEDGERS/'tasks.jsonl'
reader = read_jsonl_tail(tasks_path, limit=None, max_bytes=128 * 1024 * 1024)
task_rows = reader.get('records', [])
errors = reader.get('errors', [])
quarantined = reader.get('quarantined', [])
if errors:
    q = upsert_quarantine_entries(tasks_path, errors, source='fast_fail_precheck_v2', classification='malformed_task_ledger')
    detail='tasks.jsonl malformed rows=%d quarantined_added=%d sidecar=%s; continuing with valid rows' % (
        len(errors), q.get('added_count', 0), q.get('index_path'))
    print('PRECHECK WARN: '+detail)
    append_jsonl(LEDGERS/'failure_patterns.jsonl', {
        'event':'failure_pattern_observed',
        'pattern_id':'fast_fail_precheck_jsonl_quarantine',
        'pattern_name':'malformed_task_ledger_quarantined',
        'severity':'WARN',
        'status':'observed',
        'timestamp':NOW,
        'detail':detail,
        'discovered_by':'fast_fail_precheck_v2',
        'quarantine_index_path':q.get('index_path'),
        'append_only_ledger_preserved':True,
    })
if quarantined:
    print('PRECHECK: known quarantined task rows skipped=%d' % len(quarantined))

for d in task_rows:
    if d.get('status') != 'pending': continue
    tid = d.get('task_id','?')
    node = d.get('target_node','?')
    if node not in active_nodes:
        continue
    tt = d.get('task_type','?')
    w = workers.get(node, {})
    if tt not in w.get('supported',[]) and tt not in w.get('caps',[]):
        issues.append('BLOCK %s: task_type=%s not in %s supported_task_types' % (tid, tt, node))
    if w.get('cpu', -1) < 0:
        issues.append('WARN %s: %s no recent heartbeat' % (tid, node))
    if w.get('disk', 100) < 5:
        issues.append('BLOCK %s: %s disk=%sGB -- critically low' % (tid, node, w['disk']))
    params = d.get('params',{})
    sc = params.get('strategy_file_content','')
    if sc and 'position_adjustment_enable' in str(sc):
        caps_str = str(w.get('caps',[]))
        if 'strategy_file_content_deploy' not in caps_str:
            ver = w.get('version','?')
            issues.append('BLOCK %s: PTP needs strategy_file_content_deploy on %s (has %s)' % (tid, node, ver))

if issues:
    print('PRECHECK: %d issues found' % len(issues))
    for i in issues:
        print('  %s' % i)
    for i in issues:
        sev = 'BLOCK' if 'BLOCK' in i else 'WARN'
        append_jsonl(LEDGERS/'failure_patterns.jsonl', {
            'event':'failure_pattern_observed',
            'pattern_id':'fast_fail_precheck',
            'pattern_name':'precheck_failure',
            'severity':sev,
            'status':'active' if sev == 'BLOCK' else 'observed',
            'timestamp':NOW,
            'detail':i,
            'discovered_by':'fast_fail_precheck_v2',
        })
else:
    print('PRECHECK: all pending tasks pass')
    profit_count = sum(
        1 for d in task_rows
        if d.get('status') == 'pending'
        and d.get('target_node') in active_nodes
        and int(d.get('priority') or 0) >= 90
    )
    if profit_count == 0:
        print('PRECHECK: ALERT -- no high-priority research tasks in pending queue')
PYFAST
