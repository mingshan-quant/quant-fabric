"""Activate the reviewed private route with reversible HTTP/TLS smoke."""
import json
from context import REMOTE, run, save

CODE = 'BASE=' + repr(REMOTE) + r'''
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,sys,time,urllib.request,urllib.error
R=Path('/opt/quant-fabric'); B=Path(BASE); D=B.parent; S=B/'compatibility-source-publication'
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,services,health,restart,ready_health,deployment_lock
host_identity()
receipt=B/'api-private-reload-receipt.json'
assert not receipt.exists(),'reconcile existing receipt before transition'
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert not n.get('current_task'),'active Worker: defer API transition'
assert 0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(n['timestamp'].replace('Z','+00:00'))).total_seconds()<120
plan=json.loads((S/'plan.json').read_bytes())
for row in plan['files']:
 assert hashlib.sha256((R/row['target']).read_bytes()).hexdigest()==row['after_sha256']
out={'at':datetime.now(timezone.utc).isoformat(),'worker_before':{k:n.get(k) for k in
 ('worker_version','timestamp','current_task','worker_generation')},'before':services(),'health_before':health()}
start=time.monotonic()
with deployment_lock():
 try:
  restart();out['health_after']=ready_health();out['after']=services()
  assert all(out['after'][u]['MainPID']!=out['before'][u]['MainPID'] for u in out['before'])
  url='http://127.0.0.1:18081/api/research-artifact/private/'+'0'*64+'/qf_research_artifact_'+'0'*64+'.json'
  try:
   with urllib.request.urlopen(url,timeout=5) as r:status=r.status
  except urllib.error.HTTPError as error:status=error.code
  assert status==401,('private unauthenticated HTTP status',status)
  out['unauthenticated_private_http_status']=status
  out['status']='PRIVATE_API_RELOADED_HTTP_TLS_HEALTHY_AUTHENTICATION_ENFORCED'
 except Exception as error:
  sys.path.insert(0,str(S))
  from deploy_hub_delta import apply
  out['failure_class']=type(error).__name__
  out['restoration']=apply(R,S,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['after']=services()
  out['status']='ROLLED_BACK_TO_PREIMAGE_API_HEALTHY'
out.update(transition_seconds=time.monotonic()-start,formal_acceptance=False,
 interrupted_request_count='UNKNOWN_NOT_PROVEN_ZERO',new_economic_execution=False)
with receipt.open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps(out))
'''

if __name__ == '__main__':
    result=run(CODE,180)
    save('api-private-reload-receipt.json',result)
    print(json.dumps(result))
