"""Existing, read-only Worker attestation; stable task identity, no model calls."""
import json
import subprocess
from context import B,D,PY,SSH

SCRIPT=r'''
import datetime,json,pathlib,sqlite3,sys
R=pathlib.Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from safe_task_ingestion import ingest_tasks
tid='root-ascent-20260909-dsh-runtime-attestation-20260912'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
found=c.execute("SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC LIMIT 1",(str(R/'14_ledgers/tasks.jsonl'),tid)).fetchone()
c.close()
if found:
 print(json.dumps({'reused':True,'task':json.loads(found[0])}));raise SystemExit(0)
task={'task_id':tid,'task_type':'deepseek_harness_attestation','target_node':'local-01',
 'priority':'normal','status':'pending','live_forbidden':True,'deploy_forbidden':True,
 'require_worker_version':'1.1.23.111','required_capabilities':['deepseek_harness_attestation_v1123_63'],
 'params':{'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True,
 'dry_run_forbidden':True,'side_effects_forbidden':True,'automatic_retry':False,'max_attempts':1,
 'expected_release_tag':'NOT_PINNED_READ_ONLY_RUNTIME_ATTESTATION',
 'dedup_key':tid,'parent_mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'task_family':'read_only_runtime_identity','task_source':'owner_authorized_integrated_mission',
 'value_gate':'Resolve actual Windows DSH executable/version with existing no-model attestation handler',
 'activation_scope':'research_only','authorization_scope':'read_only_diagnostic_no_model_no_trade'}}
dry=ingest_tasks([task],source='root_ascent_integrated_runtime_attestation',dry_run=True,write_evidence=False)
if dry['manifest']['errors']:
 print(json.dumps({'admitted':False,'dry_run':dry}));raise SystemExit(0)
result=ingest_tasks([task],source='root_ascent_integrated_runtime_attestation',write_evidence=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'admission':result}))
'''
if __name__=='__main__':
    p=subprocess.run(SSH+[PY+' -B -'],input=SCRIPT,text=True,capture_output=True,check=True,timeout=60)
    data=json.loads(p.stdout)
    with (B/'worker-attestation-admission.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    print(json.dumps(data,ensure_ascii=False,indent=2))
