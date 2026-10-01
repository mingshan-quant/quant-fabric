"""Activate imported gate code; restore prior modules if HTTP/TLS smoke fails."""
import json
from context import B, REMOTE, run, save

CODE='BASE='+repr(REMOTE)+r'''
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sys,time
R=Path('/opt/quant-fabric');B=Path(BASE);D=B.parent
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,services,health,restart,ready_health,deployment_lock
host_identity()
receipt=B/'api-gate-reload-receipt.json'
assert not receipt.exists(),'already transitioned; reconcile existing receipt'
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert not n.get('current_task'),'active Worker: defer API transition'
assert 0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(n['timestamp'].replace('Z','+00:00'))).total_seconds()<120
plan=json.loads((B/'paired-hub-plan.json').read_bytes())
for row in plan['files']:
 assert hashlib.sha256((R/row['target']).read_bytes()).hexdigest()==row['after_sha256']
out={'at':datetime.now(timezone.utc).isoformat(),'worker_before':{k:n.get(k) for k in
 ('worker_version','timestamp','current_task','worker_generation')},'before':services(),'health_before':health()}
start=time.monotonic()
with deployment_lock():
 try:
  restart();out['health_after']=ready_health();out['after']=services()
  assert all(out['after'][u]['MainPID']!=out['before'][u]['MainPID'] for u in out['before'])
  out['status']='API_GATE_CODE_RELOADED_HTTP_TLS_HEALTHY'
 except Exception as error:
  sys.path.insert(0,BASE)
  from deploy_hub_delta import apply
  out['failure_class']=type(error).__name__
  out['restoration']=apply(R,B,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['after']=services()
  out['status']='ROLLED_BACK_TO_PREIMAGE_API_HEALTHY'
out.update(transition_seconds=time.monotonic()-start,formal_acceptance=False,
 interrupted_request_count='UNKNOWN_NOT_PROVEN_ZERO',new_economic_execution=False)
with receipt.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out))
'''
if __name__=='__main__':
    result=run(CODE,180)
    save('api-gate-reload-receipt.json',result)
    print(json.dumps(result))
