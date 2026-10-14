"""Independent P2 engineering source review; no native/data archive/API."""
import ast, contextlib, copy, hashlib, io, json, runpy, sys
from datetime import datetime,timezone
from pathlib import Path
sys.dont_write_bytecode=True
BASE=Path(__file__).absolute().parent.parent
SUB=BASE/'finite-subject-r1';ROOT=SUB/'root';OUT=Path(__file__).absolute().parent
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('P2_external_effect_forbidden')
 if event=='open' and isinstance(args[0],(str,bytes)) and str(args[0]).lower().endswith('.zip'):
  raise AssertionError('P2_market_archive_read_forbidden')
sys.addaudithook(audit)
with contextlib.redirect_stdout(io.StringIO()) as capture:
 e=runpy.run_path(str(SUB/'runtime/review_subject.py'));e['run']()
author=json.loads(capture.getvalue());assert author['status']=='PASS' and author['tests']==28
(OUT/'ORIGINAL_SOURCE_REPLAY.json').write_text(capture.getvalue())
g=e['g'];refs=json.loads((SUB/'metadata/FROZEN_SUBJECT_REFS.json').read_bytes())
manifest=g.obj(ROOT,refs['manifest']);criteria=g.obj(ROOT,refs['criteria']);scope=manifest['deterministic_issuer_delegation']
assert refs['manifest']['sha256']=='9b072bcbdeb46dd5fa743dc869450b24a3293eb32e8e8d088e551dc43ad309e1'
assert refs['criteria']['sha256']=='0ae5f07e57d127cb8c61fc4ae00c73f7e579ce4903fe6afc61ddd8938adcf702'
cases=[];read_refs=[]
def check(name,ok):assert ok,name;cases.append(dict(name=name,status='PASS'))
def reject(name,mutate):
 bad=copy.deepcopy(scope);mutate(bad)
 try:g.validate_intake_delegation(ROOT,bad)
 except (ValueError,OSError,KeyError,TypeError):check(name,True)
 else:raise AssertionError(name)
check('new_subject_refs_exact_original_bytes',g.sha(g.ref(ROOT,refs['manifest']))==refs['manifest']['sha256'] and g.sha(g.ref(ROOT,refs['criteria']))==refs['criteria']['sha256'])
check('criteria_scope_uses_original_encoded',criteria['scope_sha256']==g.sha(g.encoded(scope)))
check('criteria_closed_before_manifest_construction',g.timestamp(criteria['frozen_at'])<g.timestamp(manifest['construction_started_at']))
check('finite_issue_revoke_only_no_model_or_dispatch',scope['operations']==['issue','revoke'])
check('one_epoch_three_executions_single_slot',scope['max_epochs']==1 and scope['max_total_executions']==3 and scope['limits']['max_concurrent_executions']==1)
check('06_AsiaShanghai_two_billion_preserved',scope['limits']['max_project_bytes_per_business_day']==2_000_000_000)
plan=g.epoch_plan(ROOT,scope);epoch=plan['epochs'][0]
check('three_trial_implicit_time_within_epoch',3*scope['limits']['max_task_seconds']==5400<=scope['limits']['max_epoch_seconds']==10800)
check('window_finite_with_explicit_planned_epoch',g.timestamp(epoch['not_before'])>=g.timestamp(scope['not_before']) and g.timestamp(epoch['expires_at'])<=g.timestamp(scope['expires_at']))
profile=g.obj(ROOT,scope['consumer_load_profile'])
check('current_e9_profile_binding',profile['source_directory']=='11_packages/research_supply/run-source-e9c577d246ad8604b8ecdfe4f5a485a941fce246d69d1ebfff3de95db5165ac6/runtime')
check('current_API986_owner_binding',scope['consumer_owners']['main']['sha256']=='9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba')
check('review_scope_not_live_authority',manifest['source_review_only'] is True and manifest['native_acceptance'] is False and manifest['execution_eligible'] is False)
engine=None;program_ids=[];task_ids=[];semantics=[]
origbase=BASE/'inputs/new-subject-a16fd01/materialized';oldplan=json.loads((origbase/'epoch-plan.json').read_bytes())
for index,(entry,oldentry) in enumerate(zip(epoch['catalog'],oldplan['epochs'][0]['catalog'])):
 program=g.obj(ROOT,entry['program']);trial=program['trials'][0]
 task=g.obj(ROOT,{'path':trial['task_payload_path'],'sha256':trial['task_payload_sha256']});params=task['params']
 old=json.loads((origbase/oldentry['program']['path']).read_bytes());oldtask=json.loads((origbase/old['trials'][0]['task_payload_path']).read_bytes())
 check('program_research_only_disabled_'+str(index),program['enabled'] is False and program['registered'] is False and all(program[k] is True for k in ['research_only','no_real_funds','no_automatic_promotion']))
 check('same_exposed_development_not_new_OOS_'+str(index),program['sample_class']==old['sample_class']=='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS' and params['outcome_exposure']['exposed_before_design'] is True and params['outcome_exposure']['new_independent_evidence'] is False and params['independent_mechanism_increment'] is False)
 check('same_cost_strategy_semantic_identity_'+str(index),program['cost_model']==old['cost_model'] and trial['research_identity']==old['trials'][0]['research_identity'] and params['strategy_file_name']==oldtask['params']['strategy_file_name'])
 check('no_paid_live_fetch_or_automatic_promotion_'+str(index),all(params[k] is True for k in ['research_only','no_real_funds','no_automatic_promotion','live_forbidden','deploy_forbidden','dry_run_forbidden','external_fetch_forbidden']) and params['auto_download_missing_data'] is False)
 check('current_187_cashflow_identity_'+str(index),params['require_worker_version']=='1.1.23.187' and params['require_cashflow_worker_identity']=={'version':'1.1.23.187','source_hash':'242be11e199167d118cfcde986119879ca73bc8df39d284e256aa458bfb32acf','package_hash':'2478294c7e23f47d057aa78d71497132459dab2863ccbc7ea3161569605f4a09','manifest_identity_hash':'5bb73d0574afc5115f03f54d5afbe8acb9495231c58f86955086c600deccc750'})
 program_ids.append(program['program_id']);task_ids.append(task['task_id']);semantics.append(trial['research_identity'])
 for binding in entry['dependencies']+list(entry['execution_inputs'].values()):
  if binding['path'].endswith('.zip'):
   check('archive_ref_only_'+str(index)+'_'+binding['sha256'],binding in oldentry['dependencies'] and not (ROOT/binding['path']).exists());continue
  raw=g.ref(ROOT,binding);read_refs.append(dict(binding,bytes=len(raw),git_blob_sha1=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()))
 engine=g.obj(ROOT,entry['execution_inputs']['engine'])
check('new_program_task_ids_unique',len(set(program_ids))==len(set(task_ids))==3 and all(x.startswith('finite187-') for x in program_ids) and all(x.startswith('qf-finite187-') for x in task_ids))
check('metadata_engine_explicit_not_runnable',engine['runnable'] is False and engine['authority'] is False and engine['source_assembly_only'] is True and engine['freqtrade_version']=='2026.8' and engine['FT2026_9_is_parallel_migration_not_this_plan_gate'] is True)
plan_noauth=json.loads((ROOT/'04_reports/finite-research187-20261014-r1/ENGINEERING_PLAN_NOT_AUTHORITY.json').read_bytes())
check('shared100_task_cap_not_daily_reset',plan_noauth['shared_task_budget_cny_upper']==100 and plan_noauth['shared_budget_source_is_task_cap_not_invented_daily_or_monthly_allowance'] is True and plan_noauth['new_budget'] is False and plan_noauth['billing_remaining_cny'] is None)
check('unknown_old_charge_and_failed_7754_retained',plan_noauth['unknown_old_charges_retained'] is True and plan_noauth['actual_D_adopt_7754']=='FAILED_EFFECT_UNKNOWN_NO_REFUND_NO_RETRY' and plan_noauth['grant'] is False and plan_noauth['allocation_committed'] is False)
for name,fn in [('bool_epoch_cap',lambda s:s.update(max_epochs=True)),('zero_exec_cap',lambda s:s.update(max_total_executions=0)),('bool_uid',lambda s:s.update(issuer_uid=False)),('negative_revoke_gen',lambda s:s.update(revocation_generation=-1)),('caller_new_field',lambda s:s.update(dispatch=True)),('model_op',lambda s:s.update(operations=['issue','revoke','model'])),('owner_wrong_digest',lambda s:s['owner_source'].update(sha256='1'*64)),('limit_bool',lambda s:s['limits'].update(max_executions=True)),('parallel_limit',lambda s:s['limits'].update(max_concurrent_executions=2)),('wrong_profile_source_binding',lambda s:s.update(issuer_entry={'path':'10_scripts/research_deterministic_grant.py','sha256':s['issuer_entry']['sha256']}))]:reject(name,fn)
(OUT/'SOURCE_READBACK.json').write_text(json.dumps(dict(subject=refs,material_refs=read_refs,ZIP_read=False,old_semantics_preserved=True),indent=2)+'\n')
raw=dict(schema='independent_P2_finite_subject_actual_run_v1',status='PASS',subject_manifest_sha256=refs['manifest']['sha256'],criteria_sha256=refs['criteria']['sha256'],actual_utc=datetime.now(timezone.utc).isoformat(),reviewer_identity='/root/native_assembly_review_r2',cases=cases,tests=len(cases),original_source_replay_cases=author['tests'],review_scope='DETERMINISTIC_RESEARCH_DELEGATION_ONLY',native_acceptance=False,live_resources=False,paid_calls_authorized=False,market_archive_read=False,Root_or_OOS_changed=False,grant_issued=False,protected_policy_deployed=False,activity_metering=None,activity_metering_reason='No reliable per-review platform inference/backend/billing telemetry exposed.',live_limits=['current frozen scope binds original0745 v1 issuer; resource v3 requires explicit forward scope/profile/issuer adoption before live issue','typed IO/Job/parent effects and actual P/day resources still need source/live gates','native intake/activation/Signer/Registry/current-scope CAS remain original supported enrollment outputs, not future receipt source-review prerequisites'])
(OUT/'P2_ACTUAL_RUN.json').write_text(json.dumps(raw,indent=2)+'\n')
print(json.dumps(dict(status=raw['status'],tests=raw['tests'],subject_manifest_sha256=raw['subject_manifest_sha256'],actual_utc=raw['actual_utc'])))
