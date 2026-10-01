"""Read only the registered development baseline, never protected OOS outcomes."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import sqlite3
import time

ROOT = Path('/opt/quant-fabric')
assert socket.gethostname() == 'cloud-hub-01'
TASK = 'root-ascent-20260909-v7-baseline-001'
c = sqlite3.connect((ROOT / '14_ledgers/v8_canonical_core.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=3)
c.execute('PRAGMA query_only=ON')
c.execute('BEGIN')
end = time.monotonic() + 8
c.set_progress_handler(lambda: int(time.monotonic() > end), 10000)
out = {'task_id':TASK, 'observed_at':datetime.now(timezone.utc).isoformat(), 'read_only':True, 'rows':{}}
sets = {
 'tasks.jsonl':('task_id','task_type','status','created_at','claimed_at','completed_at','producer_attestation_status','result_fence_status','lease_expires_at','summary','evidence_id'),
 'results.jsonl':('task_id','status','timestamp','summary','evidence_id','details.status_ok','details.exit_code','producer_attestation_status','result_fence_status'),
 'evidence_index.jsonl':('task_id','evidence_type','file_id','stored_as','content_sha256','timestamp','producer_attestation_status'),
}
for ledger, fields in sets.items():
    columns = ','.join("json_extract(payload_json,'$." + x + "')" for x in fields)
    rows = c.execute('SELECT commit_seq,ordinal,payload_sha256,' + columns +
        ' FROM outbox WHERE ledger_path=? AND json_extract(payload_json,\'$.task_id\')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 30',
        (str(ROOT / '14_ledgers' / ledger), TASK)).fetchall()
    out['rows'][ledger] = [dict(commit_seq=r[0], ordinal=r[1], payload_sha256=r[2], **dict(zip(fields,r[3:]))) for r in rows]
c.close()
node_raw = (ROOT / '14_ledgers/latest_node_state.json').read_bytes()
node = json.loads(node_raw).get('workers',{}).get('local-01',{})
out['node'] = {k:node.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','current_claim_id','canonical_authoritative','worker_reported_http_health')}
out['node_sha256'] = hashlib.sha256(node_raw).hexdigest()
print(json.dumps(out, ensure_ascii=False, indent=2))
