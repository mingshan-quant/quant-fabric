"""One bounded non-economic continuity probe through existing ingestion."""
import json
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path[:0]=[str(R/'10_scripts'),str(D.parent)]
from deploy_api_pin_guard import host_identity,sha
from build_frozen_program import freeze
host=host_identity()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
rows=c.execute("SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal",(str(R/'14_ledgers/tasks.jsonl'),)).fetchall()
latest={}
for (raw,) in rows:
    row=json.loads(raw);latest[row['task_id']]=row
c.close()
original=latest['root-ascent-20260909-v10-calendar-control-001']
assert original['status']=='expired' and original['retry_after_stale_claim'] is False
matches=[{k:t.get(k) for k in ('task_id','task_type','status','claimed_at','target_node')} for t in latest.values() if t.get('status') in ('pending','claimed','running') and t.get('target_node')=='local-01']
assert not matches, 'existing work: '+json.dumps(matches)
from worker_dispatch_gate import evaluate_worker_dispatch
gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,task_risk_class='PACKAGE_ATTESTATION',task_type='worker_lease_continuity_canary')
assert gate['dispatch_eligible'],json.dumps(gate)
manifest=json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
tid='root-ascent-20260909-v10-claim-reply-canary-001'
if tid in latest:
    print(json.dumps({'status':'EXISTING_DO_NOT_REDISPATCH','task_status':latest[tid]['status']}));sys.exit(0)
task=dict(task_id=tid,task_type='worker_lease_continuity_canary',target_node='local-01',priority=99,
    params=dict(duration_seconds=15,checkpoint_interval_seconds=3,
        require_worker_version=manifest['worker_version'],required_capabilities=['worker_lease_continuity_canary_v1123_42'],
        fault_contract_sha256=sha((D/'source.txt').read_bytes()),economic_execution=False,automatic_retry=False,
        parent_task_id=original['task_id']),live_forbidden=True)
freeze(D/'reply-probe-task.json',{'tasks':[task]})
freeze(D/'reply-probe-reception.json',{'at':datetime.now(timezone.utc).isoformat(),'host':host,'source_sha256':sha((D/'source.txt').read_bytes()),'original_status':original['status'],'active_local_tasks':matches,'worker_gate':gate,'owner_source':'1SNsE61rn_3VbAYRRZYASns11a2Lz-rtG','economic_reexecution':False})
from safe_task_ingestion import ingest_tasks
preview=ingest_tasks([task],source='manual',dry_run=True,payload_label=str(D/'reply-probe-task.json'))
assert not preview['manifest']['errors'],json.dumps(preview)
result=ingest_tasks([task],source='manual',payload_label=str(D/'reply-probe-task.json'))
freeze(D/'reply-probe-ingestion.json',result)
print(json.dumps(result))
