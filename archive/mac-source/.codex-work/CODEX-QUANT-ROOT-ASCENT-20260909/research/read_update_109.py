"""Bounded read-only update/heartbeat proof; no credentials or command execution."""
from datetime import datetime, timezone
import json
from pathlib import Path
import signal
import socket
import sqlite3

R = Path('/opt/quant-fabric')
signal.alarm(20)
assert socket.gethostname() == 'cloud-hub-01'
c = sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
c.execute('PRAGMA query_only=ON')
c.execute('BEGIN')
out = {'observed_at': datetime.now(timezone.utc).isoformat(), 'writes': 0, 'tasks': {}}
for suffix in ('088', '089', '090'):
    tid = 'worker-self-update-local-01-001-' + suffix
    out['tasks'][tid] = {}
    for ledger in ('tasks.jsonl', 'results.jsonl', 'evidence_index.jsonl'):
        rows = c.execute("SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 5", (str(R/'14_ledgers'/ledger), tid)).fetchall()
        selected = []
        for commit, raw in rows:
            p = json.loads(raw)
            item = {k:p.get(k) for k in ('task_id','status','timestamp','created_at','claimed_at','completed_at','claim_id','file_id','stored_as','content_sha256','evidence_type')}
            item['commit_seq'] = commit
            if ledger == 'results.jsonl':
                d = p.get('details') or {}
                item['details'] = {k:d.get(k) for k in ('status_ok','exit_code','error','error_code','reason','worker_update','update_result','structured_result','download_diagnostics','transport_diagnostics') if k in d}
                item['detail_keys'] = list(d)
            selected.append(item)
        out['tasks'][tid][ledger] = selected
c.close()
n = json.loads((R/'14_ledgers/latest_node_state.json').read_text()).get('workers',{}).get('local-01',{})
out['worker'] = {k:n.get(k) for k in ('timestamp','worker_version','worker_generation','runtime_instance_id','runtime_source_hash','package_hash','manifest_identity_hash','current_task','current_claim_id')}
out['worker']['compact_capability'] = 'research_artifact_compact_workspace_v1' in n.get('capabilities',[])
print(json.dumps(out, indent=2))
