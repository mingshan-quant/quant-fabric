"""One scoped API transition, using the existing service/recovery adapter."""
import json
from context import REMOTE, run, save, stage_files

CODE = 'BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,sqlite3,sys,time,urllib.request,urllib.error
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B.parent
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,services,health,restart,ready_health,deployment_lock
host_identity();receipt=B/'api-readiness-reload-receipt.json'
assert not receipt.exists(),'Existing transition: reconcile, not restart'
plan=json.loads((B/'hub-deployment/plan.json').read_bytes())
for row in plan['files']:
 assert hashlib.sha256((R/row['target']).read_bytes()).hexdigest()==row['after_sha256']
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert not n.get('current_task')
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
c.execute('PRAGMA query_only=ON');latest={}
for raw, in c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal',(str(R/'14_ledgers/tasks.jsonl'),)):
 t=json.loads(raw);latest[t['task_id']]=t
c.close()
assert not [t for t in latest.values() if t.get('status') in ('claimed','running')], 'active execution'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':services(),'health_before':health(),
     'worker_before':{k:n.get(k) for k in ('timestamp','worker_version','worker_generation','current_task')},
     'canonical_active_claims':0,'worker_online_not_inferred':True}
start=time.monotonic()
with deployment_lock():
 try:
  restart();out['health_after']=ready_health();out['after']=services()
  assert all(out['before'][u]['MainPID']!=out['after'][u]['MainPID'] for u in out['before'])
  url='http://127.0.0.1:18081/api/research-artifact/private/'+'0'*64+'/qf_research_artifact_'+'0'*64+'.json'
  try:
   with urllib.request.urlopen(url,timeout=5) as response:status=response.status
  except urllib.error.HTTPError as error:status=error.code
  assert status==401
  out['unauthenticated_private_status']=status
  out['status']='API_CLAIM_REVALIDATION_LOADED_HTTP_TLS_HEALTHY'
 except Exception as error:
  sys.path.insert(0,str(D/'research-operating-20260913/deployment-recovery'))
  from deploy_hub_delta import apply
  out['failure_class']=type(error).__name__
  out['restore']=apply(R,B,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['after']=services()
  out['status']='ROLLED_BACK_ALL_HUB_DELTA_PREIMAGE_HEALTHY'
out.update(transition_seconds=time.monotonic()-start,formal_acceptance=False,
           interrupted_requests='UNKNOWN_NOT_CLAIMED_ZERO',economic_executions=0)
with receipt.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 180)
    path = save('hub-deployment/api-reload-transport-receipt.json', result)
    stage_files([path])
    print(json.dumps(result))
