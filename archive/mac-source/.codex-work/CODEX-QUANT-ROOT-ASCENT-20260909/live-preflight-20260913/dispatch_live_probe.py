"""Exactly one canonical engineering admission, after final runtime gates."""
import json
from context import B,REMOTE,run,save,stage_files

CODE='BASE='+repr(REMOTE)+r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from safe_task_ingestion import ingest_tasks,latest_status_by_id,normalize_task
from paired_research_contract import validate_live_preflight_task
from worker_dispatch_gate import evaluate_worker_dispatch
expected={'10_scripts/paired_research_contract.py':'c167d6e6e02c970a4084a917afd66cb3f54ec1602f938d6aef830db1958dac90',
 '10_scripts/research_program_controller.py':'8afa8f1ef4d6db55fbe9303bb60c9cef5f0b87d058a50efab5efdc3fe691add4',
 '06_services/cloud-hub-api/main.py':'af377c63a29911738dc043ce5a43ed83c21250407382b41aecf5a8dcd0aa70d9'}
for relative,sha in expected.items():assert hashlib.sha256((R/relative).read_bytes()).hexdigest()==sha,relative
p=B/'runtime-proof/task.json';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='88f9c114dd646e96766f401eaabb196fce9cf5879fdbbb0c6a33cf971c5db482'
t=json.loads(raw);out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':t['task_id'],
 'new_economic_attempts':0,'independent_acceptance':False}
states=latest_status_by_id()
if t['task_id'] in states:
 out.update(status='ALREADY_SEEN_NOT_READMITTED',canonical_status=states[t['task_id']])
else:
 out['contract']=validate_live_preflight_task(t,R)
 normalized=normalize_task(t,'manual')
 assert normalized['params']==t['params'],'normalizer altered frozen params'
 out['gate']=evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.117',
  required_capabilities=t['required_capabilities'],task_risk_class='RESEARCH_EXECUTION',task_type=t['task_type'])
 if not out['gate']['dispatch_eligible']:out['status']='WAIT_EXISTING_GOVERNANCE_RECHECK'
 else:
  dry=ingest_tasks([t],source='manual',dry_run=True,payload_label=str(p));out['dry_run']=dry
  assert not dry['manifest']['errors'] and len(dry['manifest']['ingested'])==1,'dry-run refused'
  out['admission']=ingest_tasks([t],source='manual',payload_label=str(p))
  assert not out['admission']['manifest']['errors'],'native admission refused'
  out['status']='ENGINEERING_PREFLIGHT_ADMITTED'
print(json.dumps(out))
'''

if __name__=='__main__':
    result=run(CODE,90)
    stamp=result['at'].replace(':','').replace('.','')
    p=save('runtime-proof/admission-'+stamp+'.json',result)
    stage_files([p,B/'dispatch_live_probe.py']);print(json.dumps(result))
