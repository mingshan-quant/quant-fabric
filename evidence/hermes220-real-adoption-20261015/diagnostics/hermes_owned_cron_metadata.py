"""Bounded, read-only current-WAL cron metadata; not a drain assertion."""
import hashlib
import json
import signal
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

signal.alarm(5)
path = Path('/opt/quant-fabric/09_configs/hermes/cron/executions.db')
before = path.stat()
start = time.monotonic()
db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=1)
try:
    db.execute('PRAGMA query_only=ON')
    db.set_progress_handler(lambda: int(time.monotonic() - start > 2), 500)
    rows = db.execute("SELECT id,job_id,status,pid,process_started_at,handoff_pending,claimed_at "
                      "FROM executions INDEXED BY idx_executions_status_claimed "
                      "WHERE status IN ('claimed','running') ORDER BY status,claimed_at DESC,id DESC LIMIT 65").fetchall()
    projected = [{'execution_sha256': hashlib.sha256(r[0].encode()).hexdigest(),
                  'job_sha256': hashlib.sha256(r[1].encode()).hexdigest(),
                  'status': r[2], 'pid': r[3], 'start_ticks': r[4],
                  'handoff_pending': r[5], 'claimed_at': r[6]} for r in rows[:64]]
finally:
    db.close()
after = path.stat()
assert (before.st_dev, before.st_ino) == (after.st_dev, after.st_ino)
print(json.dumps({'utc': datetime.now(timezone.utc).isoformat(),
                  'DB_identity': [before.st_dev, before.st_ino],
                  'WAL_aware': True, 'query_only': True,
                  'complete': len(rows) < 65, 'active': projected,
                  'elapsed_seconds': time.monotonic() - start,
                  'payload_or_secret_exported': False,
                  'whole_work_drained_not_asserted': True}))
