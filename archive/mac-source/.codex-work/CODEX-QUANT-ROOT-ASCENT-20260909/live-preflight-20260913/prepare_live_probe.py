"""Bind one engineering preflight to the failed canonical claim and frozen input."""
import copy,hashlib,json,sys
from context import B,save,stage_files
sys.path.insert(0,str(B/'hub/review-r2/10_scripts'))
from paired_research_contract import digest,live_preflight_id

rows=json.loads((B/'initial-p0.json').read_bytes())['records']
original=next(r['record'] for r in rows if r['commit']==3333 and r['ledger'].endswith('/tasks.jsonl'))
r=json.loads((B/'publication117/worker-v117/CAS_RECEIPT.json').read_bytes())
identity={'version':'1.1.23.117','source_hash':r['source_sha256'],'package_hash':r['package_sha256'],
 'manifest_identity_hash':r['manifest_identity_sha256']}
marker={'schema':'qf_paired_live_preflight_v1','original_task_id':original['task_id'],
 'original_params_sha256':digest(original['params']),'original_claim_id':original['claim_id'],
 'original_worker_generation':original['worker_generation'],
 'original_worker_identity':original['params']['require_cashflow_worker_identity'],
 'economic_execution_forbidden':True,'max_seconds':120}
task={k:copy.deepcopy(original[k]) for k in ['task_type','target_node','params','required_capabilities']}
task.update(task_id=live_preflight_id(original['task_id'],original['claim_id'],identity),
 require_worker_version='V1.1.23.117',priority=60,source='manual',
 parent_mission='CODEX-QUANT-ROOT-ASCENT-20260909')
task['required_capabilities'].append('paired_live_preflight_v1')
task['params'].update(require_cashflow_worker_identity=identity,paired_live_preflight=marker)
restored=copy.deepcopy(task['params']);restored.pop('paired_live_preflight')
restored['require_cashflow_worker_identity']=marker['original_worker_identity']
assert restored==original['params']
path=save('runtime-proof/task.json',task)
receipt={'task_id':task['task_id'],'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
 'frozen_original_params_restored':True,'new_economic_attempts':0,'admitted':False}
p=save('runtime-proof/preparation.json',receipt)
stage_files([path,p,B/'prepare_live_probe.py']);print(json.dumps(receipt))
