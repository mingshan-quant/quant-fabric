"""CAS the bounded claim rejection surface; never repeat the completed live probe."""
import json
from context import B, REMOTE, run, save, stage_files

S = B / 'hub-diagnostic/r2'
assert json.loads((S/'test-receipt.json').read_bytes())['pass']
stage_files([p for p in S.rglob('*') if p.is_file() and not p.is_symlink()
             and '__pycache__' not in p.parts] + [B/'deploy_diagnostic.py'])
CODE = 'BASE='+repr(REMOTE)+r'''
import sys;sys.dont_write_bytecode=True
import datetime,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);S=B/'hub-diagnostic/r2';D=B.parent
sys.path[:0]=[str(D/'research'),str(D/'live-preflight-20260913/hub-integration/r3')]
from deploy_api_pin_guard import host_identity,services,health,restart,ready_health,deployment_lock
from deploy_hub_delta import apply
host_identity();plan=json.loads((S/'plan.json').read_bytes())
receipt=S/'live-transition.json';assert not receipt.exists(),'reconcile existing transition'
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert not node.get('current_task') and not node.get('current_claim_id'),'Worker busy'
con=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
deadline=time.monotonic()+8;con.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
states=dict(con.execute("SELECT json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.status') FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal",(str(R/'14_ledgers/tasks.jsonl'),)))
con.close();assert not any(s in ('running','claimed') for s in states.values()),'canonical active claims'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':services(),'health_before':health(),
 'worker_before':{k:node.get(k) for k in ('timestamp','worker_version','runtime_instance_id','current_task')},
 'active_claims_before':0,'economic_attempts':0,'independent_acceptance':False}
start=time.monotonic()
with deployment_lock():
 out['dry_run']=apply(R,S,plan,'dry-run');out['apply']=apply(R,S,plan,'apply')
 try:
  restart();out['health_after']=ready_health();out['after']=services();out['status']='DEPLOYED_API_TLS_HEALTHY'
 except Exception as error:
  out['failure_class']=type(error).__name__;out['restore']=apply(R,S,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['status']='ROLLED_BACK'
out['transition_seconds']=time.monotonic()-start;out['interrupted_requests']='UNKNOWN'
with receipt.open('x') as f:json.dump(out,f,indent=2)
print(json.dumps(out))
'''
out=run(CODE,120)
p=save('hub-diagnostic/r2/live-transition-transport.json',out);stage_files([p])
print(json.dumps(out))
