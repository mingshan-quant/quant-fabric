"""Final narrow canonical update metadata check; no HTTP/API calls or writes."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import time

ROOT = Path('/opt/quant-fabric')
assert socket.gethostname() == 'cloud-hub-01'
out = {'started_at': datetime.now(timezone.utc).isoformat(), 'read_only': True,
       'ssh_target': 'root@47.239.19.85', 'hostname': socket.gethostname()}
c = sqlite3.connect((ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=3)
c.execute('PRAGMA query_only=ON')
c.execute('BEGIN')
deadline = time.monotonic() + 8
c.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
out['canonical_max_commit'] = c.execute('SELECT MAX(commit_seq) FROM commits').fetchone()[0]
keys = ('task_id', 'status', 'created_at', 'claimed_at', 'completed_at', 'producer_attestation_status',
        'result_fence_status', 'params.target_worker_version', 'params.package_hash',
        'params.source_hash', 'params.manifest_identity_hash')
columns = ','.join("json_extract(payload_json,'$." + k + "')" for k in keys)
rows = c.execute('SELECT commit_seq,ordinal,payload_sha256,' + columns +
    " FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id') LIKE ?"
    ' ORDER BY commit_seq DESC,ordinal DESC LIMIT 24',
    (str(ROOT / '14_ledgers/tasks.jsonl'), 'worker-self-update-local-01-001-%')).fetchall()
latest = {}
for seq, ordinal, digest, *values in rows:
    row = dict(zip(keys, values))
    latest.setdefault(row['task_id'], dict(commit_seq=seq, ordinal=ordinal, payload_sha256=digest, **row))
out['latest_tasks'] = list(latest.values())[:3]
c.close()
nodepath = ROOT / '14_ledgers/latest_node_state.json'
assert nodepath.is_file() and not nodepath.is_symlink() and nodepath.stat().st_size < 1048576
raw = nodepath.read_bytes()
node = json.loads(raw).get('workers', {}).get('local-01', {})
out['node_projection_sha256'] = hashlib.sha256(raw).hexdigest()
out['node'] = {k: node.get(k) for k in ('node_id', 'timestamp', 'last_seen', 'credential_scope',
    'canonical_authoritative', 'worker_version', 'runtime_source_hash', 'package_hash',
    'manifest_identity_hash', 'current_task', 'current_claim_id')}
observed = datetime.now(timezone.utc)
out['authoritative_heartbeat_age_seconds'] = (observed - datetime.fromisoformat(node['timestamp'])).total_seconds()
out['main_sha256'] = hashlib.sha256((ROOT / '06_services/cloud-hub-api/main.py').read_bytes()).hexdigest()
out['finished_at'] = observed.isoformat()
print(json.dumps(out, indent=2, sort_keys=True))
