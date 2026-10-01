"""Read-only SQLite inspection; never import the queue's write-capable get_status."""
import hashlib
import json
import pathlib
import re
import sqlite3
from datetime import datetime, timezone

root = pathlib.Path('/opt/quant-fabric')
base = root / '09_configs/hermes/cron'
ids = ['563b243b25f1', 'a0d694f41de7', 'd7c1113abe6a', '40c9f5ae2eaa', 'fa3182fe5911']
out = {'observed_at': datetime.now(timezone.utc).isoformat(), 'sqlite_mode': 'ro'}
with sqlite3.connect('file:' + str(base / 'deliveries.db') + '?mode=ro', uri=True) as conn:
    conn.row_factory = sqlite3.Row
    conn.execute('ATTACH DATABASE ? AS runs', ('file:' + str(base / 'executions.db') + '?mode=ro',))
    out['queue_counts'] = [dict(row) for row in conn.execute('SELECT status,COUNT(*) AS n FROM deliveries GROUP BY status')]
    query = ('SELECT d.execution_id,r.job_id,d.status,d.created_at,d.finished_at,d.error,'
             'length(d.content) AS remaining_payload_bytes,length(d.job_json) AS remaining_job_bytes '
             'FROM deliveries d JOIN runs.executions r ON r.id=d.execution_id '
             'WHERE r.job_id IN (' + ','.join('?' for _ in ids) + ') ORDER BY d.created_at DESC LIMIT 30')
    out['owner_queue_rows'] = []
    for row in conn.execute(query, ids):
        row = dict(row)
        error = row.pop('error') or ''
        row['error_present'] = bool(error)
        row['error_sha256'] = hashlib.sha256(error.encode()).hexdigest() if error else None
        row['error_family'] = ('TIMEOUT_OR_UNKNOWN' if re.search('timed out|unknown', error, re.I)
                               else 'FAILED_OTHER' if error else None)
        out['owner_queue_rows'].append(row)
out['sources'] = {}
for rel in ('06_services/hermes/hermes-agent/cron/delivery_queue.py',
            '06_services/hermes/hermes-agent/cron/jobs.py',
            '06_services/hermes/hermes-agent/cron/scheduler.py',
            '06_services/hermes/hermes-agent/cron/scheduler_delivery.py'):
    path = root / rel
    out['sources'][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
print(json.dumps(out, indent=2))
