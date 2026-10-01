"""One native non-economic probe for the exact published118 successor."""
import copy
import hashlib
import json
import sys
from context import B, REMOTE, run, save, stage_files

sys.path.insert(0, str(B / 'source/10_scripts'))
from paired_research_contract import digest, live_preflight_id

baseline = json.loads((B / 'fresh-p0.json').read_bytes())
original = next(x['record'] for x in baseline['recent_control_records']
                if x['commit'] == 3372 and x['ledger'].endswith('/tasks.jsonl'))
manifest = json.loads((B/'publication118-final/worker-v118/local-worker-client_windows_v1_v118_manifest.json').read_bytes())
identity = {'version': '1.1.23.118', 'source_hash': manifest['source_hash'],
            'package_hash': manifest['package_hash'], 'manifest_identity_hash': digest(manifest)}
marker = {'schema': 'qf_paired_live_preflight_v1', 'original_task_id': original['task_id'],
          'original_params_sha256': digest(original['params']), 'original_claim_id': original['claim_id'],
          'original_worker_generation': original['worker_generation'],
          'original_worker_identity': original['params']['require_cashflow_worker_identity'],
          'economic_execution_forbidden': True, 'max_seconds': 120}
task = {k: copy.deepcopy(original[k]) for k in ('task_type', 'target_node', 'params', 'required_capabilities')}
task.update(task_id=live_preflight_id(original['task_id'], original['claim_id'], identity),
            require_worker_version='V1.1.23.118', priority=60, source='manual',
            parent_mission='CODEX-QUANT-ROOT-ASCENT-20260909')
task['required_capabilities'] = sorted(set(task['required_capabilities'] + ['paired_live_preflight_v1']))
task['params']['paired_live_preflight'] = marker
task['params']['require_cashflow_worker_identity'] = identity
path = B/'probe118/task.json'
if path.exists():
    assert json.loads(path.read_bytes()) == task
else:
    save('probe118/task.json', task)
stage_files([path, B/'probe118.py'])

CODE = 'BASE=' + repr(REMOTE) + '\nEXPECTED=' + repr(hashlib.sha256(path.read_bytes()).hexdigest()) + r'''
import sys;sys.dont_write_bytecode=True
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from safe_task_ingestion import ingest_tasks,latest_status_by_id,normalize_task
from paired_research_contract import validate_live_preflight_task
from worker_dispatch_gate import evaluate_worker_dispatch
assert hashlib.sha256((R/'06_services/cloud-hub-api/main.py').read_bytes()).hexdigest()=='33952aa0463871b77777109a8055c32a35f264c60113b5743dc038848665cf10'
p=B/'probe118/task.json';assert hashlib.sha256(p.read_bytes()).hexdigest()==EXPECTED
t=json.loads(p.read_bytes());out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':t['task_id'],'economic_execution_forbidden':True}
states=latest_status_by_id()
if t['task_id'] in states:
 out.update(status='ALREADY_SEEN_NOT_READMITTED',canonical_status=states[t['task_id']])
else:
 out['contract']=validate_live_preflight_task(t,R)
 assert normalize_task(t,'manual')['params']==t['params']
 out['gate']=evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.118',required_capabilities=t['required_capabilities'],task_risk_class='RESEARCH_EXECUTION',task_type=t['task_type'])
 if not out['gate']['dispatch_eligible']:out['status']='WAIT_EXISTING_GATE'
 else:
  out['dry_run']=ingest_tasks([t],source='manual',dry_run=True,payload_label=str(p))
  assert not out['dry_run']['manifest']['errors'] and len(out['dry_run']['manifest']['ingested'])==1
  out['admission']=ingest_tasks([t],source='manual',payload_label=str(p))
  assert not out['admission']['manifest']['errors']
  out['status']='ENGINEERING_PREFLIGHT_ADMITTED'
print(json.dumps(out))
'''
if __name__ == '__main__':
    result = run(CODE, 90)
    stamp = result['at'].replace(':', '').replace('.', '')
    p = save('probe118/admission-' + stamp + '.json', result)
    stage_files([p])
    print(json.dumps(result))
