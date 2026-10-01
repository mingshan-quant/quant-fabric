"""Single read-only incident task via existing authenticated Worker control path."""
from pathlib import Path
import json
import sqlite3
import sys
from datetime import datetime, timezone
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path[:0]=[str(R/'10_scripts'),str(D.parent)]
from deploy_api_pin_guard import host_identity,sha
from build_frozen_program import freeze
from safe_task_ingestion import ingest_tasks
from worker_dispatch_gate import evaluate_worker_dispatch
host=host_identity()
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
rows=c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',
               (str(R/'14_ledgers/tasks.jsonl'),)).fetchall()
latest={}
for raw, in rows:
    row=json.loads(raw);latest[row['task_id']]=row
c.close()
tid='root-ascent-20260909-v10-claim-custody-readonly-002'
if tid in latest:
    print(json.dumps({'status':'EXISTING_NO_REDISPATCH','task_status':latest[tid]['status']}));sys.exit(0)
original=latest['root-ascent-20260909-v10-calendar-control-001']
assert original['status']=='expired' and original['retry_after_stale_claim'] is False
assert not [x for x in latest.values() if x.get('target_node')=='local-01' and x.get('status') in ('pending','claimed','running')]
gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,task_risk_class='PACKAGE_ATTESTATION',task_type='worker_system_observability')
assert gate['dispatch_eligible'],json.dumps(gate)
manifest=json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
assert manifest['source_hash']=='c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51'
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert node['runtime_source_hash']==manifest['source_hash']
task={'task_id':tid,'task_type':'worker_system_observability','target_node':'local-01','priority':99,'live_forbidden':True,
      'params':{'require_worker_version':'1.1.23.111','required_capabilities':['worker_claim_custody_readonly_v1'],
          'correction_of':'root-ascent-20260909-v10-claim-custody-readonly-001',
          'correction_reason':'probe ISO timestamp filter defect; same original records, no economic execution',
          'claim_custody':{'schema':'worker_claim_custody_readonly_v1','task_id':original['task_id'],
                           'claim_id':'cf6d18308d4146a4916edd3d60c1a63e'},
          'parent_task_id':original['task_id'],'automatic_retry':False,'economic_execution':False,
          'fault_contract_sha256':sha((D/'source.txt').read_bytes())}}
freeze(D/'custody-task-002.json',{'tasks':[task]})
preview=ingest_tasks([task],source='manual',dry_run=True,payload_label=str(D/'custody-task-002.json'))
assert not preview['manifest']['errors'],json.dumps(preview)
receipt=ingest_tasks([task],source='manual',payload_label=str(D/'custody-task-002.json'))
freeze(D/'custody-ingestion-002.json',receipt)
print(json.dumps(receipt))
