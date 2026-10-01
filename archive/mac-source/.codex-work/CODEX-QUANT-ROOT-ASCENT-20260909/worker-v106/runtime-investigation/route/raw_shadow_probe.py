"""Executed by stdin on Hub: exact raw inputs, read-only DB, no writes."""
from pathlib import Path
import sqlite3

root=Path('/opt/quant-fabric')
tid='root-ascent-20260909-worker-v106-update-001'
conn=sqlite3.connect((root/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
conn.execute('PRAGMA query_only=ON')
history=transaction_history(conn,root,tid)
conn.close()
task=[r for r in history if r['ledger']=='tasks.jsonl'][-1]
item=[r for r in history if r['ledger']=='evidence_index.jsonl'][-1]
index=item['row']
basename=index['stored_as']
require(Path(basename).name==basename,'evidence_basename')
path=root/'03_evidence/inbox'/basename
require(path.is_file() and not path.is_symlink() and path.stat().st_size<=1024*1024,'evidence_file')
raw=path.read_bytes()
nodefile=root/'14_ledgers/latest_node_state.json'
require(nodefile.stat().st_size<4*1024*1024,'runtime_file_bound')
runtime=json.loads(nodefile.read_text())['workers']['local-01']
now=datetime.now(timezone.utc)
auth=dict(schema_version='maintenance_stage_failure_close_authorization_v1',
    authorization_id='SHADOW_ONLY_NOT_AN_AUTHORIZATION',approved_by='SHADOW_ONLY',
    status='APPROVED',action=ACTION,task_id=tid,node_id='local-01',
    claim_id=task['row']['claim_id'],worker_generation=task['row']['worker_generation'],
    task_commit_seq=task['commit_seq'],task_payload_sha256=task['payload_sha256'],
    task_projection_sha256=task['projection_sha256'],evidence_projection_sha256=item['projection_sha256'],
    evidence_id=index['evidence_id'],evidence_commit_seq=item['commit_seq'],
    evidence_payload_sha256=item['payload_sha256'],evidence_sha256=index['content_sha256'],
    original_runtime_identity=identity(index['producer_attestation']['runtime_identity']),
    replacement_runtime_identity=identity(runtime),target_identity={k:task['row']['params'][k] for k in TARGET_KEYS},
    issued_at=now.isoformat(),expires_at=(now+__import__('datetime').timedelta(minutes=10)).isoformat(),
    retry_task_id='SHADOW-ONLY-update-106-retry-once')
out={'observed_at':now.isoformat(),'read_only':True,'raw_canonical_rows':True,
    'actual_operator_authorization':False,'hypothetical_authorization_used_only_in_memory':True,
    'task_commit_seq':task['commit_seq'],'task_payload_sha256':task['payload_sha256'],
    'task_projection_sha256':task['projection_sha256'],'evidence_projection_sha256':item['projection_sha256'],
    'projection_hash_scope':'sha256_actual_outbox_payload_json_utf8_not_kernel_payload_sha256',
    'evidence_commit_seq':item['commit_seq'],'evidence_payload_sha256':item['payload_sha256'],
    'evidence_sha256':index['content_sha256'],'evidence_bytes':len(raw),
    'current_generation':runtime['runtime_instance_id'],'runtime_identity':identity(runtime),
    'heartbeat':runtime['timestamp'],'lease_expires_at':task['row']['lease_expires_at'],
    'result_count':sum(r['ledger']=='results.jsonl' for r in history),
    'source_aliases_in_actual_attestation':sorted(k for k in index['producer_attestation']['runtime_identity']
        if k in ('source_hash','runtime_source_hash'))}
try:
    plan=prepare_close(history,raw,auth,digest(auth),runtime,now)
    out.update(shadow_applicability='PASS',proposed_status=plan['record']['status'],
        proposal_has_result_fields=any(k.startswith('result_') for k in plan['record']),
        task_parameters_unchanged=plan['record']['params']==task['row']['params'],
        proposal_executable=False)
except Refused as error:
    out.update(shadow_applicability='REFUSED',reason=str(error))
print(json.dumps(out,indent=2))
