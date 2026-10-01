"""Read bounded native recovery and admitted-development evidence without mutation."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import socket
import sqlite3

R = Path('/opt/quant-fabric')
assert socket.gethostname() == 'cloud-hub-01'
signal.alarm(20)
c = sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro', uri=True)
c.execute('PRAGMA query_only=ON')
c.execute('BEGIN')
out = {'observed_at':datetime.now(timezone.utc).isoformat(), 'tasks':{}, 'mutation':False}
for tid in ('durable-autonomy-32294baa104b986f-0f7328b04ac27806-phase-a-lease-local-01', 'root-ascent-20260909-v8-direction-control-001-io-repair1'):
    out['tasks'][tid] = {}
    for ledger in ('tasks.jsonl','results.jsonl','evidence_index.jsonl'):
        rows = c.execute("SELECT commit_seq,payload_sha256,payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 15", (str(R/'14_ledgers'/ledger),tid)).fetchall()
        result = []
        for commit, sha, raw in rows:
            p = json.loads(raw)
            item = {k:p[k] for k in ('task_id','task_type','status','created_at','claimed_at','completed_at','timestamp','claim_id','result_fence_status','producer_attestation_status','file_id','stored_as','content_sha256','evidence_type','evidence_id') if k in p}
            item.update(commit_seq=commit, payload_sha256=sha)
            d = p.get('details') or {}
            item['detail_keys'] = list(d)
            item['details'] = {k:d[k] for k in ('status_ok','exit_code','error_code','reason','status','structured_result','evidence_upload','evidence_upload_ok') if k in d}
            result.append(item)
        out['tasks'][tid][ledger] = result
c.close()
raw = (R/'14_ledgers/latest_node_state.json').read_bytes()
n = json.loads(raw).get('workers',{}).get('local-01',{})
out['worker'] = {k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','worker_generation','runtime_instance_id','current_task','current_claim_id')}
out['worker']['compact_capability'] = 'research_artifact_compact_workspace_v1' in n.get('capabilities',[])
out['node_snapshot_sha256'] = hashlib.sha256(raw).hexdigest()
canary = R/'03_evidence/inbox/2026-09-09T18-47-15_local-01_d1091b3fd12b_worker_lease_continuity_durable-autonomy-32294baa104b986f-0f7328b04ac27806-phase-a-lease-local-01.json'
body = canary.read_bytes()
assert hashlib.sha256(body).hexdigest() == '8322b8b469ad27974e8c5198fd1f4e9a24fd85789b050295076b0e635d067c70'
e = json.loads(body)
out['continuity_evidence'] = {k:e[k] for k in ('schema_version','task_id','node_id','status_ok','started_at','finished_at','requested_duration_seconds','checkpoint_count','runtime_instance_ids','runtime_source_hashes','current_task_consistent','no_trading_started','no_forward_dry_run_started','no_live_small_started')}
out['continuity_evidence']['path'] = str(canary)
out['continuity_evidence']['sha256'] = hashlib.sha256(body).hexdigest()
out['root_pointer_sha256'] = hashlib.sha256((R/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()
out['frozen_R2_sha256'] = hashlib.sha256((R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/closure_R2_manifest.json').read_bytes()).hexdigest()
print(json.dumps(out, indent=2))
