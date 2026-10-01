"""Idle-only two-file CAS, bounded service transition, automatic guarded restore."""
import json
from context import B, REMOTE, run, save, stage_files

assert json.loads((B/'hub/api-test-receipt-r2.json').read_bytes())['rc'] == 0
assert json.loads((B/'hub/rollback-drill.json').read_bytes())['pass'] is True
stage_files([B/'deploy_hub.py'])
CODE = 'BASE=' + repr(REMOTE) + r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json,sqlite3,subprocess,time,urllib.request,urllib.error,ssl
R=Path('/opt/quant-fabric');B=Path(BASE);S=B/'hub';D=B.parent
sys.path[:0]=[str(D/'research'),str(D/'live-preflight-20260913/hub-integration/r3')]
from deploy_api_pin_guard import host_identity,health,ready_health,deployment_lock
from deploy_hub_delta import apply
units=['cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service']
def services():
 p=subprocess.run(['systemctl','show',*units,'--property=Id,MainPID,ActiveState,ExecMainStartTimestamp,NRestarts'],capture_output=True,text=True,timeout=12,check=True)
 return p.stdout
def restart():
 subprocess.run(['systemctl','restart',*units],capture_output=True,timeout=100,check=True)
def claims_idle():
 n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
 assert not n.get('current_task') and not n.get('current_claim_id'),'worker_busy'
 c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
 limit=time.monotonic()+8;c.set_progress_handler(lambda:int(time.monotonic()>limit),10000)
 states=dict(c.execute("SELECT json_extract(payload_json,'$.task_id'),json_extract(payload_json,'$.status') FROM outbox WHERE ledger_path=? ORDER BY commit_seq,ordinal",(str(R/'14_ledgers/tasks.jsonl'),)))
 c.close();assert not any(s in ('running','claimed') for s in states.values()),'canonical_active_claim'
 return {k:n.get(k) for k in ('timestamp','worker_version','runtime_instance_id','current_task')}
plan=json.loads((S/'plan.json').read_bytes());path=S/'live-transition.json'
assert not path.exists(),'existing transition: reconcile before retry'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host':host_identity(),
     'before':services(),'health_before':health(),'worker_before':claims_idle(),
     'economic_attempts':0,'independent_acceptance':False}
start=time.monotonic()
with deployment_lock():
 claims_idle();out['dry_run']=apply(R,S,plan,'dry-run');out['apply']=apply(R,S,plan,'apply')
 try:
  restart();out['health_after']=ready_health();out['after']=services()
  assert out['after'].count('ActiveState=active')==3
  for row in plan['files']:
   assert hashlib.sha256((R/row['target']).read_bytes()).hexdigest()==row['after_sha256']
  out['status']='DEPLOYED_API_TLS_MUX_HEALTHY'
 except BaseException as error:
  out['failure_class']=type(error).__name__
  out['restore']=apply(R,S,plan,'restore-before-first-new-seal')
  restart();out['health_restored']=ready_health();out['status']='ROLLED_BACK'
out['transition_seconds']=round(time.monotonic()-start,6)
out['interrupted_requests']='UNKNOWN_SHORT_IDLE_TRANSITION'
out['finished_at']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with path.open('x') as f:json.dump(out,f,indent=2)
print(json.dumps(out))
'''
result = run(CODE, 200)
p = save('hub/live-transition-transport.json', result)
stage_files([p])
print(json.dumps(result))
