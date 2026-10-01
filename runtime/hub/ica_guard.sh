#!/bin/bash
# Retired ICA guard compatibility probe.
# V8 keeps this read-only: task lifecycle changes require typed value/risk
# admission through the canonical kernel, never a static priority sweep.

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
    print(f'ICA_GUARD: READ_ONLY retired; {len(maint_pending)} low-priority tasks require typed value reconciliation')

if len(profit_pending) == 0:
    print('ICA_GUARD: ALERT — no赚钱 tasks pending.中枢 should trigger ICA generation.')
else:
    for pri, task in profit_pending:
        tid = task.get('task_id','')
        print(f'ICA_GUARD: OK — {tid[:50]} (pri={pri})')
" 2>&1 >> "$LOG/ica_guard.log"
