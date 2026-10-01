"""One formal maintenance observation, never a model or research invocation."""
import json
from pathlib import Path
import sys
from deploy_worker import run, save

CODE=r'''
import datetime,json,pathlib,sqlite3,sys
R=pathlib.Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from safe_task_ingestion import ingest_tasks
tid='root-ascent-20260909-dsh-routing-attestation-20260913'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
found=c.execute("SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq DESC LIMIT 1",(str(R/'14_ledgers/tasks.jsonl'),tid)).fetchone();c.close()
if found:
 print(json.dumps({'reused':True,'task':json.loads(found[0])}));raise SystemExit(0)
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
m=json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
assert str(n['worker_version']).lower().lstrip('v')=='1.1.23.112','new_scope_requires_actual_112_receiver'
assert n['runtime_source_hash']==m['source_hash'] and n['package_hash']==m['package_hash']
import hashlib
identity=hashlib.sha256(json.dumps(m,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
assert n['manifest_identity_hash']==identity
task={'task_id':tid,'task_type':'deepseek_harness_attestation','target_node':'local-01',
 'priority':'normal','status':'pending','live_forbidden':True,'deploy_forbidden':True,
 'require_worker_version':'1.1.23.112',
 'required_capabilities':['deepseek_harness_attestation_v1123_63','dsh_routing_attestation_v1'],
 'params':{'attestation_scope':'effective_routing_v1','expected_worker_version':'1.1.23.112',
 'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True,
 'live_forbidden':True,'deploy_forbidden':True,'dry_run_forbidden':True,
 'side_effects_forbidden':True,'automatic_retry':False,'max_attempts':1,
 'dedup_key':tid,'parent_mission':'CODEX-QUANT-ROOT-ASCENT-20260909',
 'task_family':'read_only_runtime_identity','task_source':'owner_authorized_integrated_mission',
 'value_gate':'Observe SYSTEM official effective default routing without booting or calling a model',
 'activation_scope':'research_only','authorization_scope':'read_only_diagnostic_no_model_no_trade'}}
dry=ingest_tasks([task],source='root_ascent_continuation_routing_attestation',dry_run=True,write_evidence=False)
if dry['manifest']['errors']:
 print(json.dumps({'admitted':False,'dry_run':dry}));raise SystemExit(0)
result=ingest_tasks([task],source='root_ascent_continuation_routing_attestation',write_evidence=True)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'admission':result}))
'''

if __name__=='__main__':
 save('routing-attestation-admission.json',run(CODE,limit=80))
