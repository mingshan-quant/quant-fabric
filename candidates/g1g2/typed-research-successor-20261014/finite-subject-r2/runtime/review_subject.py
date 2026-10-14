"""Actual P0/P1 source checks for this new manifest, never native qualification."""
import copy
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parents[1]; BASE=HERE.parent; ROOT=HERE/'root'
sys.path.insert(0,str(BASE/'native-assembly-r2/runtime'))
import research_deterministic_grant as g
PREFIX='04_reports/finite-research187-20261014-r2'
def run():
 refs=json.loads((HERE/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())
 manifest=g.obj(ROOT,refs['manifest']); scope=manifest['deterministic_issuer_delegation']
 criteria=g.obj(ROOT,refs['criteria']); cases=[]
 def check(name,ok):
  assert ok,name; cases.append(name)
 g.validate_intake_delegation(ROOT,scope)
 check('original_live_false_scope_and_epoch_plan_accept',True)
 check('criteria_frozen_before_new_manifest',g.timestamp(criteria['frozen_at'])<g.timestamp(manifest['construction_started_at']))
 check('exact_current_root_scope_criteria',criteria['active_root_sha256']=='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619' and criteria['scope_sha256']==g.sha(g.encoded(scope)))
 plan=g.epoch_plan(ROOT,scope)
 originals=json.loads((BASE/'inputs/new-subject-a16fd01/materialized/epoch-plan.json').read_bytes())
 check('one_epoch_three_trials_original_limits',len(plan['epochs'])==1 and scope['max_total_executions']==3 and plan['epochs'][0]['limits']==originals['epochs'][0]['limits'])
 original_base=BASE/'inputs/new-subject-a16fd01/materialized'
 for index,(item,olditem) in enumerate(zip(plan['epochs'][0]['catalog'],originals['epochs'][0]['catalog'])):
  program=g.obj(ROOT,item['program']); oldprogram=json.loads((original_base/olditem['program']['path']).read_bytes())
  trial=program['trials'][0]; oldtrial=oldprogram['trials'][0]
  task=g.obj(ROOT,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']})
  oldtask=json.loads((original_base/oldtrial['task_payload_path']).read_bytes())
  check('semantic_cost_sample_exact_'+str(index),trial['research_identity']==oldtrial['research_identity'] and program['cost_model']==oldprogram['cost_model'] and program['sample_class']==oldprogram['sample_class'])
  allowed={'deterministic_execution_inputs','require_worker_version','require_cashflow_worker_identity','candidate_contract_path'}
  check('all_other_task_params_byte_semantic_equal_'+str(index),{k:v for k,v in task['params'].items() if k not in allowed}=={k:v for k,v in oldtask['params'].items() if k not in allowed})
  check('new_ids_not_old_ticket_'+str(index),program['program_id']!=oldprogram['program_id'] and task['task_id']!=oldtask['task_id'] and not program['enabled'] and not program['registered'])
  check('strategy_file_name_not_stripped_'+str(index),task['params']['strategy_file_name']==oldtask['params']['strategy_file_name'])
  for key,value in item['execution_inputs'].items():
   if value['path'].endswith('.zip'):
    check('original_market_ref_not_reexported_'+str(index),value==olditem['execution_inputs'][key] and not (ROOT/value['path']).exists())
   else: g.ref(ROOT,value)
  for dep in item['dependencies']:
   if not dep['path'].endswith('.zip'): g.ref(ROOT,dep)
   else:
    check('original_market_reference_preserved_'+str(index),dep in olditem['dependencies'] and not (ROOT/dep['path']).exists())
 check('actual_production216_interpreter_scalar_no_placeholder',scope['issuer_python']==json.loads((HERE/'metadata/ISSUER_PYTHON.json').read_bytes()))
 check('source_plan_not_resource_grant',manifest['execution_eligible'] is False and manifest['native_acceptance'] is False)
 negatives=[('owner_wrong_hash',lambda s:s['owner_source'].update(sha256='0'*64)),
  ('unbounded_execution_count',lambda s:s.update(max_total_executions=1025)),
  ('undelegated_operation',lambda s:s['operations'].append('dispatch')),
  ('expired_scope',lambda s:s.update(expires_at=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat())),
  ('profile_wrong_hash',lambda s:s['consumer_load_profile'].update(sha256='0'*64)),
  ('old_catalog_identity',lambda s:s.update(catalog_sha256='0'*64)),
  ('path_alias_owner',lambda s:s['owner_source'].update(path='../owner-source.txt'))]
 for name,mutation in negatives:
  bad=copy.deepcopy(scope); mutation(bad)
  try:g.validate_intake_delegation(ROOT,bad)
  except (ValueError,FileNotFoundError):cases.append('rejected_'+name)
  else:raise AssertionError('accepted_'+name)
 result={'schema':'finite_subject_new_manifest_source_review_run_v1','status':'PASS',
  'subject_manifest_sha256':refs['manifest']['sha256'],'criteria_sha256':refs['criteria']['sha256'],
  'actual_utc':datetime.now(timezone.utc).isoformat(),'tests':len(cases),'cases':cases,
  'original_sources_sha256':{'research_deterministic_grant.py':g._IMPORTED_SELF_SHA},
  'market_archives_read':False,'native_authority_validated':False,'production':False,
  'grant_issued':False,'new_tasks':0,'old_failures_changed':False,
  'billing_remaining':None,'P_bytes':None,'unknown_old_charges_retained':True}
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':run()
