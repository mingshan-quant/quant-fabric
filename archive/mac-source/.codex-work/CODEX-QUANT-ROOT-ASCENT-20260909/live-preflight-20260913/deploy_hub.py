"""Apply exact three-file delta and recover automatically if API/TLS smoke fails."""
import json
from context import B,REMOTE,run,save,stage_files

CODE='BASE='+repr(REMOTE)+r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,sys,time,urllib.request,urllib.error
R=Path('/opt/quant-fabric');B=Path(BASE);D=B.parent
sys.path[:0]=[str(D/'research'),str(D/'research-operating-20260913/deployment-recovery')]
from deploy_api_pin_guard import host_identity,services,health,restart,ready_health,deployment_lock
from deploy_hub_delta import apply
host_identity();plan=json.loads((B/'hub-deployment/plan.json').read_bytes())
receipt=B/'hub-deployment/live-transition.json'
assert not receipt.exists(),'Existing transition: reconcile instead of restart'
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert not node.get('current_task'),'Worker busy'
con=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
con.execute('PRAGMA query_only=ON');states={}
for raw, in con.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 t=json.loads(raw);states[t['task_id']]=t
con.close()
assert not any(t.get('status') in ('running','claimed') for t in states.values()),'Active canonical lease'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':services(),'health_before':health(),
     'worker_before':{k:node.get(k) for k in ('timestamp','worker_version','runtime_instance_id','current_task')},
     'active_claims_before':0,'new_economic_attempts':0,'independent_acceptance':False}
start=time.monotonic()
with deployment_lock():
 out['dry_run']=apply(R,B,plan,'dry-run')
 out['apply']=apply(R,B,plan,'apply')
 try:
  restart();out['health_after']=ready_health();out['after']=services()
  assert all(out['before'][unit]['MainPID']!=out['after'][unit]['MainPID'] for unit in out['before'])
  try:
   urllib.request.urlopen('http://127.0.0.1:18081/api/research-artifact/private/'+'0'*64+'/qf_research_artifact_'+'0'*64+'.json',timeout=5)
  except urllib.error.HTTPError as error:out['unauthenticated_private_status']=error.code
  assert out['unauthenticated_private_status']==401
  out['status']='DEPLOYED_API_TLS_HEALTHY'
 except Exception as error:
  out['failure_class']=type(error).__name__;out['restore']=apply(R,B,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['status']='ROLLED_BACK_PREIMAGE_API_TLS_HEALTHY'
out['transition_seconds']=time.monotonic()-start
out['interrupted_requests']='UNKNOWN_NOT_CLAIMED_ZERO'
receipt.write_text(json.dumps(out,indent=2))
print(json.dumps(out))
'''

if __name__=='__main__':
    passing=[p for p in (B/'hub').glob('retained-regression*.json') if json.loads(p.read_bytes()).get('pass')]
    assert len(passing)==1
    stage_files([B/'deploy_hub.py',*passing])
    result=run(CODE,180);save('hub-deployment/live-transition-transport.json',result)
    print(json.dumps(result))
