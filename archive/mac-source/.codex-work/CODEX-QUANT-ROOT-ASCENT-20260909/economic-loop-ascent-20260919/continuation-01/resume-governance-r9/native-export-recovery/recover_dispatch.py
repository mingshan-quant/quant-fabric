"""One canonical source-only maintenance request, idempotent by exact custody."""
import datetime,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1]
sys.path.insert(0,str(C))
from context import run,save,REMOTE
out=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\n'+r'''
import datetime,hashlib,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from normal_run_recovery_custody import request_for,task_id_for,history,CAPABILITY
from safe_task_ingestion import ingest_tasks
from research_development_supply import frozen,encoded
from worker_dispatch_gate import evaluate_worker_dispatch
request=request_for(R,'economic-loop-c01-governed-r9-child-01-run-01-trial-001','85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1');request['operation']='recover'
tid=task_id_for(request)
prior=history(R,tid)
if prior:
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'status':'ALREADY_REGISTERED_NO_REDISPATCH','rows':len(prior)}));raise SystemExit(0)
gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
if gate.get('dispatch_eligible') is not True:
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'WAIT_ACTUAL_WORKER','gate':gate}));raise SystemExit(0)
manifest=json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
identity={'version':manifest['worker_version'].lstrip('Vv'),'package_hash':manifest['package_hash'],'source_hash':manifest['source_hash'],'manifest_identity_hash':hashlib.sha256(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
if identity['version']!='1.1.23.131':raise ValueError('exact_tested_recovery_release_required')
task={'task_id':tid,'task_type':'freqtrade_original_export_recovery','target_node':'local-01','priority':70,'params':request,'require_worker_version':manifest['worker_version'],'required_capabilities':[CAPABILITY],
      'recovery_worker_identity':identity,'max_runtime_seconds':180,'expires_at':(datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(minutes=30)).isoformat(),
      'source':'same_mission_original_source_custody_repair','research_only':True,'live_forbidden':True,'economic_attempt':False}
dest=Path(BASE)/'maintenance';frozen(dest/'task.json',encoded(task))
check=ingest_tasks([task],source='same_mission_original_source_custody_repair',dry_run=True,write_evidence=False)
if check['manifest']['errors']:print(json.dumps({'status':'ADMISSION_REFUSED','dry_run':check}));raise SystemExit(0)
result=ingest_tasks([task],source='same_mission_original_source_custody_repair',payload_label=str(dest/'task.json'))
frozen(dest/'admission.json',encoded(result))
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'status':'SUBMITTED','admission':result,'engine_rerun':False,'model_call':False}))
''',60)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S')
save('resume-governance-r9/native-export-recovery/dispatch-'+stamp+'.json',out)
print(json.dumps(out,indent=2))
