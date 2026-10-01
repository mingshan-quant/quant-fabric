#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Results watchdog — checks recent results without matching recent tasks."""
# LEDGER_READER_MODE: bounded_tail
import json, os
from datetime import datetime, timedelta, timezone

ROOT = '/opt/quant-fabric'
LEDGER = f'{ROOT}/14_ledgers'
now = datetime.now(timezone.utc)
cutoff = now - timedelta(days=7)

def tail_lines(path, max_bytes):
    size = os.path.getsize(path)
    start = max(0, size - max_bytes)
    with open(path, 'rb') as handle:
        handle.seek(start)
        if start:
            handle.readline()
        return handle.read().splitlines()

def record_time(record):
    value = (
        record.get('timestamp')
        or record.get('completed_at')
        or record.get('created_at')
        or record.get('submitted_at')
    )
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(timezone.utc)
    except Exception:
        return None

try:
    # Load task IDs from last 7 days
    task_ids = set()
    if os.path.exists(f'{LEDGER}/tasks.jsonl'):
        for line in tail_lines(f'{LEDGER}/tasks.jsonl', 32 * 1024 * 1024):
            try:
                d = json.loads(line)
                tid = d.get('task_id','')
                stamp = record_time(d)
                if tid and stamp and stamp >= cutoff:
                    task_ids.add(tid)
            except: pass
    
    # Check results for orphans
    orphan_count = 0
    if os.path.exists(f'{LEDGER}/results.jsonl'):
        for line in tail_lines(f'{LEDGER}/results.jsonl', 64 * 1024 * 1024):
            try:
                d = json.loads(line)
                tid = d.get('task_id','')
                stamp = record_time(d)
                if tid and stamp and stamp >= cutoff and tid not in task_ids:
                    orphan_count += 1
            except: pass
    
    if orphan_count > 10:
        print(f"RESULTS_WATCHDOG: {orphan_count} orphan results detected")
    # Silent when healthy
    
except Exception as e:
    print(f"RESULTS_WATCHDOG_ERROR: {e}")
    exit(1)
