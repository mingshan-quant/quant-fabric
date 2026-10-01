"""One explicit engineering admission through the existing canonical writer."""
from context import B, run, save, stage_files
import json

CODE = r'''
from pathlib import Path
import datetime,hashlib,json,sys
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch
from safe_task_ingestion import ingest_tasks, latest_status_by_id
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/paired-readiness-20260913'
p=D/'runtime-proof/task.json'
assert hashlib.sha256(p.read_bytes()).hexdigest() == '47e297527c016befa9b90e776745b5f0971cf9ca2ddbb5e8eae7c08fb5aa11b9'
t=json.loads(p.read_bytes())
assert t['task_type']=='worker_paired_readiness' and t['params']['increment_economic_trial'] is False
states=latest_status_by_id()
if t['task_id'] in states:
 result={'seen':True,'task_id':t['task_id'],'status':states[t['task_id']],'no_repeated_admission':True}
else:
 gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.116',
     required_capabilities=['worker_paired_readiness_v1'],task_risk_class='PACKAGE_ATTESTATION',
     task_type='worker_paired_readiness')
 if not gate['dispatch_eligible']:
  result={'admitted':False,'gate':gate}
 else:
  result=ingest_tasks([t],source='manual',payload_label=str(p))
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'result':result}))
'''

if __name__ == '__main__':
    result = run(CODE, 90)
    stamp = result['at'].replace(':', '').replace('.', '')
    path = save('runtime-proof/admission-' + stamp + '.json', result)
    stage_files([path])
    print(json.dumps(result, ensure_ascii=False))
