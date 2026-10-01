#!/bin/bash
# fast_fail_precheck V1 —中枢 side, runs before task generation
# Checks known failure patterns against proposed task before writing to tasks.jsonl

PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
LEDGERS=/opt/quant-fabric/14_ledgers
LOG=/opt/quant-fabric/05_logs/cron

echo "=== FAST_FAIL_PRECHECK $(date -Iseconds) ==="

$PY -c "
import json, time, sys

NOW = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())

# Load the current worker snapshot instead of rescanning heartbeats.jsonl.
try:
    state=json.load(open('$LEDGERS/latest_node_state.json'))
except Exception as exc:
    print('PRECHECK BLOCK: latest_node_state parse failed: %s' % type(exc).__name__)
    raise SystemExit(2)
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

# Check all pending tasks for known issues
issues = []
task_rows = []
parse_errors = 0
with open('$LEDGERS/tasks.jsonl') as f:
    for l in f:
        try:
            d = json.loads(l.strip())
            task_rows.append(d)
        except Exception:
            parse_errors += 1
            continue
if parse_errors:
    detail='tasks.jsonl malformed rows=%d; fail closed before task assessment' % parse_errors
    print('PRECHECK BLOCK: '+detail)
    fp={'event':'failure_pattern','pattern_id':'fast_fail_precheck_jsonl_parse','pattern':'malformed_task_ledger',
        'severity':'BLOCK','timestamp':NOW,'detail':detail,'discovered_by':'fast_fail_precheck'}
    with open('$LEDGERS/failure_patterns.jsonl','a') as f:
        f.write(json.dumps(fp,ensure_ascii=False)+chr(10))
    raise SystemExit(2)
for d in task_rows:
        if d.get('status') != 'pending': continue
        
        tid = d.get('task_id','?')
        node = d.get('target_node','?')
        tt = d.get('task_type','?')
        w = workers.get(node, {})
        
        # Check 1: handler support
        if tt not in w.get('supported',[]) and tt not in w.get('caps',[]):
            issues.append('BLOCK %s: task_type=%s not in %s supported_task_types' % (tid, tt, node))
        
        # Check 2: worker alive
        if w.get('cpu', -1) < 0:
            issues.append('WARN %s: %s no recent heartbeat' % (tid, node))
        
        # Check 3: disk space
        if w.get('disk', 100) < 5:
            issues.append('BLOCK %s: %s disk=%sGB -- critically low' % (tid, node, w['disk']))
        
        # Check 4: PTP variant needs V1.1.23.3+
        params = d.get('params',{})
        sc = params.get('strategy_file_content','')
        if sc and 'position_adjustment_enable' in str(sc):
            caps_str = str(w.get('caps',[]))
            if 'strategy_file_content_deploy' not in caps_str:
                ver = w.get('version','?')
                issues.append('BLOCK %s: PTP needs strategy_file_content_deploy on %s (has %s)' % (tid, node, ver))

# Report
if issues:
    print('PRECHECK: %d issues found' % len(issues))
    for i in issues:
        print('  %s' % i)
    
    # Write to failure_patterns
    for i in issues:
        sev = 'BLOCK' if 'BLOCK' in i else 'WARN'
        fp = {'event':'failure_pattern','pattern_id':'fast_fail_precheck','pattern':'precheck_failure',
              'severity':sev,'timestamp':NOW,
              'detail':i,'discovered_by':'fast_fail_precheck'}
        with open('$LEDGERS/failure_patterns.jsonl','a') as f:
            f.write(json.dumps(fp,ensure_ascii=False)+chr(10))
else:
    print('PRECHECK: all pending tasks pass')
    
    # Also check: are there赚钱 tasks?
    profit_count = 0
    for d in task_rows:
        if d.get('status')=='pending' and d.get('priority',0)>=90:
            profit_count += 1
    
    if profit_count == 0:
        print('PRECHECK: ALERT — no赚钱 tasks in pending queue')
"
