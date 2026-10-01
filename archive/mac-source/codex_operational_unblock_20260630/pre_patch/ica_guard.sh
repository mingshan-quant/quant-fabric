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

profit_pending = []
maint_pending = []
all_lines = []
with open('$LEDGERS/tasks.jsonl') as f:
    for l in f:
        l = l.strip()
        if not l: continue
        all_lines.append(l)
        try:
            d = json.loads(l)
        except: continue
        if d.get('status') != 'pending': continue
        pri = d.get('priority', d.get('params',{}).get('priority', 0))
        if pri >= 90:
            profit_pending.append((pri, d.get('task_id',''), d.get('target_node','')))
        elif pri < 50:
            maint_pending.append((pri, d.get('task_id',''), d.get('target_node','')))

print(f'ICA_GUARD: profit={len(profit_pending)} maint={len(maint_pending)}')

if maint_pending:
    maint_ids = {tid for _, tid, _ in maint_pending}
    kept = []
    removed = 0
    for l in all_lines:
        try:
            d = json.loads(l)
        except:
            kept.append(l)
            continue
        if d.get('status') == 'pending' and d.get('task_id','') in maint_ids:
            removed += 1
            continue
        kept.append(l)
    with open('$LEDGERS/tasks.jsonl', 'w') as f:
        f.write(chr(10).join(kept) + chr(10))
    print(f'ICA_GUARD: cleaned {removed} maintenance tasks')

if len(profit_pending) == 0:
    print('ICA_GUARD: ALERT — no赚钱 tasks pending.中枢 should trigger ICA generation.')
else:
    for pri, tid, node in profit_pending:
        print(f'ICA_GUARD: OK — {tid[:50]} (pri={pri})')
" 2>&1 >> "$LOG/ica_guard.log"
