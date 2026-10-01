#!/bin/bash
# ICA Guard — runs every 2 hours
# Cleans maintenance tasks (pri<50) when赚钱 tasks (pri>=90) exist
# If no赚钱 tasks, logs an alert for中枢 to generate

PY=/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
LEDGERS=/opt/quant-fabric/14_ledgers
LOG=/opt/quant-fabric/05_logs/cron
mkdir -p "$LOG"

$PY -c "
import json, time
NOW = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())

latest = {}
with open('$LEDGERS/tasks.jsonl') as f:
    for l in f:
        l = l.strip()
        if not l: continue
        try:
            d = json.loads(l)
        except: continue
        task_id = d.get('task_id')
        if task_id:
            latest[task_id] = d

profit_pending = []
maint_pending = []
for d in latest.values():
    if d.get('status') != 'pending': continue
    params = d.get('params',{}) if isinstance(d.get('params'), dict) else {}
    pri = d.get('priority', params.get('priority', 0))
    protected = bool(
        d.get('protected') or params.get('protected')
        or d.get('hot_lane') or params.get('hot_lane')
        or d.get('protected_lease_until') or params.get('protected_lease_until')
    )
    if pri >= 90:
        profit_pending.append((pri, d))
    elif pri < 50 and not protected:
        maint_pending.append((pri, d))

print(f'ICA_GUARD: profit={len(profit_pending)} maint={len(maint_pending)}')

if maint_pending:
    import fcntl, os
    lock_path = '$LEDGERS/tasks.jsonl.lock'
    with open(lock_path, 'a+') as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        with open('$LEDGERS/tasks.jsonl', 'a') as task_file:
            for pri, task in maint_pending:
                task_file.write(json.dumps({
                    'event': 'task_lifecycle',
                    'task_id': task.get('task_id'),
                    'task_type': task.get('task_type'),
                    'target_node': task.get('target_node'),
                    'status': 'archived',
                    'previous_status': 'pending',
                    'timestamp': NOW,
                    'archived_by': 'ica_guard_latest_state_append_only_v2',
                    'archive_reason': 'low_priority_maintenance_deferred',
                    'priority': pri,
                }, ensure_ascii=False) + chr(10))
            task_file.flush()
            os.fsync(task_file.fileno())
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    print(f'ICA_GUARD: append-only archived {len(maint_pending)} maintenance tasks')

if len(profit_pending) == 0:
    print('ICA_GUARD: ALERT — no赚钱 tasks pending.中枢 should trigger ICA generation.')
else:
    for pri, task in profit_pending:
        tid = task.get('task_id','')
        print(f'ICA_GUARD: OK — {tid[:50]} (pri={pri})')
" 2>&1 >> "$LOG/ica_guard.log"
