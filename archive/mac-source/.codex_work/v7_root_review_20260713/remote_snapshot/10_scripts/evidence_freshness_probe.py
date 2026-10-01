#!/root/.local/share/uv/python/cpython-3.11-linux-x86_64-gnu/bin/python3.11
"""Evidence freshness probe — no_agent cron replacement for evidence-freshness-hourly.
Reads evidence_index.jsonl, computes freshness per worker, writes freshness_alert.json.
Silent output unless DEGRADED or DEAD (WARN/CRITICAL).
Replaces the LLM-driven cron that had Broken pipe due to write_file in cron_mode:deny."""
# LEDGER_READER_MODE: bounded_tail
import json, os
from datetime import datetime, timezone

evidence_index = '/opt/quant-fabric/14_ledgers/evidence_index.jsonl'
alert_path = '/opt/quant-fabric/04_reports/freshness_alert.json'

now = datetime.now(timezone.utc)

# Read a bounded byte tail. readlines()[-500:] still loaded the complete ledger.
try:
    max_bytes = 8 * 1024 * 1024
    size = os.path.getsize(evidence_index)
    start = max(0, size - max_bytes)
    with open(evidence_index, 'rb') as f:
        f.seek(start)
        if start:
            f.readline()
        lines = [
            raw.decode('utf-8', 'replace')
            for raw in f.read().splitlines()[-500:]
        ]
except FileNotFoundError:
    print("ERROR: evidence_index.jsonl not found")
    exit(1)

l01_latest = None
l02_latest = None

for line in lines:
    try:
        rec = json.loads(line.strip())
    except json.JSONDecodeError:
        continue
    node = rec.get('node_id', '')
    ts_str = rec.get('timestamp', '')
    if not ts_str:
        continue
    try:
        ts = datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
    except ValueError:
        continue
    if node == 'local-01' and (l01_latest is None or ts > l01_latest[0]):
        l01_latest = (ts, rec.get('filename', ''), rec.get('stored_as', ''))
    if node == 'local-02' and (l02_latest is None or ts > l02_latest[0]):
        l02_latest = (ts, rec.get('filename', ''), rec.get('stored_as', ''))

def status_from_age(age_hours):
    if age_hours < 3: return 'FRESH'
    if age_hours < 6: return 'STALE'
    if age_hours < 24: return 'DEGRADED'
    return 'DEAD'

checks = {}
worst = 'FRESH'

for node, latest in [('local-01', l01_latest), ('local-02', l02_latest)]:
    if latest is None:
        checks[node] = {'age_hours': None, 'status': 'UNKNOWN'}
        worst = 'DEGRADED'
    else:
        ts, fname, stored = latest
        age_hours = (now - ts).total_seconds() / 3600
        status = status_from_age(age_hours)
        checks[node] = {
            'latest_file': fname,
            'evidence_created_at': ts.isoformat(),
            'age_hours': round(age_hours, 2),
            'status': status
        }
        if status in ('DEGRADED', 'DEAD'):
            worst = status
        elif status == 'STALE' and worst == 'FRESH':
            worst = 'STALE'

alert = {
    'alert_type': 'freshness',
    'timestamp': now.isoformat(),
    'status': worst,
    'checks': checks,
    'assessment': f'Evidence freshness: {worst}. L01 age={checks.get("local-01",{}).get("age_hours")}h L02 age={checks.get("local-02",{}).get("age_hours")}h'
}

with open(alert_path, 'w') as f:
    json.dump(alert, f, indent=2)

if worst in ('DEGRADED', 'DEAD'):
    print(f"CRITICAL: evidence freshness {worst}")
    print(json.dumps(alert, indent=2))
elif worst == 'STALE':
    print("WARN: evidence freshness STALE")
else:
    # SILENT for FRESH
    pass
