"""Original-receiver prospective no-paid provenance for a new finite v3 scope.

Read original journal and candidate inputs, write one exclusive report candidate.
No Provider/app/signing imports, old registration updates, budget journal, grant,
Root/config/Registry writes or new balance/account requirement for this mode.
"""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import argparse,os,stat,json,hashlib,types,re
PROJECTION_SHA='427b59d9aad79404fc811ccaf899b7933ca5cdadfcffdb53b8673664986bf8b8'
_projection_path=Path(__file__).absolute().parent/'receiver_projection.py'
_st=_projection_path.lstat()
if _projection_path.resolve(strict=True)!=_projection_path or not stat.S_ISREG(_st.st_mode) or _st.st_nlink!=1 or _st.st_size>32768:raise ValueError('resource_reception_r9:PROJECTION_SOURCE')
_projection_raw=_projection_path.read_bytes()
if hashlib.sha256(_projection_raw).hexdigest()!=PROJECTION_SHA:raise ValueError('resource_reception_r9:PROJECTION_SOURCE')
_projection=types.ModuleType('_fixed_original_receiver_projection_r9')
exec(compile(_projection_raw,str(_projection_path),'exec',dont_inherit=True),_projection.__dict__)
need,sha,strict,encode,project,COMPLETE_TASK=(_projection.need,_projection.sha,_projection.strict,_projection.encode,_projection.project,_projection.COMPLETE_TASK)

ROOT=Path('/opt/quant-fabric')
STATE=ROOT/'04_reports/governance-receiving-20261009-r1/budget100-20261009'
INSTALL=STATE/'r10-business-continuation-20261010/budget-r2-installed'
OWNER_PATH=Path('04_reports/finite-source3-parentless/owner-source.txt')
OWNER_SHA='4acbb2e7b3787e9f4af4e0cd7fd5083316d3925fb9e969c57b66a8a9ac9d9b99'
ROOT_SHA='30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619'
INSTALL_MANIFEST='e887f2b021b59197b7e3d83cc0175b3f5739bfc439e6fa2a15e5ef94ab612488'
PINS={'task_authority.py':'eb3f57751a28f7c0e602c634f11940844a0197c3a75ac943a8a1f5aefaf45a49',
 'task_ledger.py':'1150d602a89d46251466ec068a5e204f50aa6499dde0a2b1144226895878d742',
 'business_day_budget.py':'4ca6ce9d792f7a6bf99b90021a7ff7230530e9cbf8a77ffbbf1ce1808eda86fc'}
LIMITS={'max_executions','max_task_seconds','max_concurrent_executions','max_project_bytes_per_business_day',
 'max_output_bytes_per_execution','temporary_peak_bytes','ram_peak_bytes','max_epoch_seconds','max_lease_seconds'}

def read(path,maximum=1048576):
 p=Path(path);need(p.is_absolute() and p.resolve(strict=True)==p,'PHYSICAL_PATH')
 for q in reversed((p,)+tuple(p.parents)):need(not stat.S_ISLNK(q.lstat().st_mode),'ALIAS')
 before=p.lstat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==os.getuid() and
  not before.st_mode&0o022 and 0<before.st_size<=maximum,'FILE_CUSTODY')
 shape=lambda s:(s.st_dev,s.st_ino,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
 with os.fdopen(fd,'rb') as f:
  need(shape(os.fstat(f.fileno()))==shape(before),'OPEN_CHANGED');raw=f.read(maximum+1)
  need(shape(os.fstat(f.fileno()))==shape(before),'READ_CHANGED')
 need(shape(p.lstat())==shape(before) and len(raw)==before.st_size,'PATH_CHANGED');return raw

def candidate(scope,scope_ref,view,root_hash,now):
 """Source preparation only; original intake reviews all other scope fields."""
 need(type(scope) is dict and scope.get('schema_version')=='hermes_deterministic_RUN_role_delegation_v3' and
  scope.get('mission')=='CODEX-QUANT-ROOT-ASCENT-20260909' and scope.get('batch')=='g1g2-ascent-20260926' and
  scope.get('issuer')=='cloud-hub-01 / Hermes' and scope.get('owner_source')=={'path':str(OWNER_PATH),'sha256':OWNER_SHA} and
  scope.get('operations')==['issue','revoke'] and root_hash==ROOT_SHA,'ORIGINAL_OWNER_ROOT_SCOPE')
 limits=scope.get('limits');need(type(limits) is dict and set(limits)==LIMITS and all(type(v) is int and v>=0 for v in limits.values()),'LIMITS')
 need(1<=limits['max_executions']<=8 and 60<=limits['max_task_seconds']<=1800 and limits['max_concurrent_executions']==1 and
  0<limits['max_project_bytes_per_business_day']<=2000000000 and
  0<limits['max_output_bytes_per_execution']<=limits['max_project_bytes_per_business_day'] and
  limits['temporary_peak_bytes']>0 and limits['ram_peak_bytes']>0 and
  60<=limits['max_epoch_seconds']<=86400 and 1<=limits['max_lease_seconds']<=300,'FINITE_LIMITS')
 stamp=_projection.stamp
 start,end=stamp(scope['not_before']),stamp(scope['expires_at'])
 need(now<=start<end and 0<(end-start).total_seconds()<=86400,'NEW_SCOPE_FUTURE_FINITE_WINDOW')
 need(type(scope.get('max_epochs')) is int and 1<=scope['max_epochs']<=128 and
  type(scope.get('max_total_executions')) is int and 1<=scope['max_total_executions']<=1024,'FINITE_SCOPE')
 need(scope.get('schema_version')!='hermes_deterministic_relative_RUN_issuer_scope_v4','STOPPED_RULE_NOT_USED')
 return dict(schema='original_receiver_no_external_paid_reception_candidate_r9',status='PREPARED_NOT_ENROLLED',
  complete_task_id=COMPLETE_TASK,receiver_task_id='t_6d3eba11',owner_source={'path':str(OWNER_PATH),'sha256':OWNER_SHA},
  active_root_sha256=root_hash,candidate_scope=scope_ref,candidate_limits=limits,source_qualified=False,
  finance_history=view,route='original_Hermes_zero_model_intake_RUN_v3_then_original_issue_register',
  new_paid_route_enabled=False,available_balance_micro_cny=None,new_financial_reservation_micro_cny=None,
  native_acceptance=False,research_grant=False,execution_eligible=False,refund=False,old_authority_renewed=False,
  total_project_cost_zero_claim=False,required_consumption='Include immutable candidate ref in new manifest/P0P1P2 provenance; original scope validation/native parent/Signer/Registry and resource admission remain mandatory')

def validate_reception(reception,scope,scope_raw,registration_raw,journal_raw):
 expected={'schema','status','complete_task_id','receiver_task_id','owner_source','active_root_sha256','candidate_scope',
  'candidate_limits','source_qualified','finance_history','route','new_paid_route_enabled','available_balance_micro_cny',
  'new_financial_reservation_micro_cny','native_acceptance','research_grant','execution_eligible','refund',
  'old_authority_renewed','total_project_cost_zero_claim','required_consumption'}
 need(type(reception) is dict and set(reception)==expected and reception['schema']=='original_receiver_no_external_paid_reception_candidate_r9' and
  reception['status']=='PREPARED_NOT_ENROLLED' and reception['complete_task_id']==COMPLETE_TASK and
  reception['receiver_task_id']=='t_6d3eba11' and reception['owner_source']=={'path':str(OWNER_PATH),'sha256':OWNER_SHA} and
  reception['active_root_sha256']==ROOT_SHA and reception['candidate_limits']==scope['limits'],'RECEPTION_FULL_CONTRACT')
 for key in ('source_qualified','new_paid_route_enabled','native_acceptance','research_grant','execution_eligible','refund','old_authority_renewed','total_project_cost_zero_claim'):
  need(reception[key] is False,'RECEPTION_FALSE_FLAGS')
 need(reception['available_balance_micro_cny'] is None and reception['new_financial_reservation_micro_cny'] is None and
  reception['route']=='original_Hermes_zero_model_intake_RUN_v3_then_original_issue_register','RECEPTION_NO_MONEY_AUTHORITY')
 need(type(reception['candidate_scope']) is dict and set(reception['candidate_scope'])=={'path','sha256'} and
  reception['candidate_scope']['sha256']==sha(scope_raw),'RECEPTION_SAME_SCOPE_BYTES')
 view=reception['finance_history']
 need(type(view) is dict and view.get('schema')=='original_R2_budget_readback_projection_r9' and
  view.get('registration_sha256')==_projection.REGISTRATION_SHA and view.get('baseline_journal_sha256')==_projection.BASELINE_SHA and
  view.get('baseline_bytes')==_projection.BASELINE_BYTES and type(view.get('rows')) is int and 36<=view['rows']<=1024 and
  view.get('complete_task_id')==COMPLETE_TASK,'RECEPTION_ORIGINAL36_LINEAGE')
 need(type(view.get('legacy_retained_risk_micro_cny')) is int and view['legacy_retained_risk_micro_cny']>=15532032 and
  type(view.get('day_unsettled_hold_upper_micro_cny')) is int and view['day_unsettled_hold_upper_micro_cny']>=2228224 and
  view.get('all_retained_risk_micro_cny')==view['legacy_retained_risk_micro_cny']+view['day_unsettled_hold_upper_micro_cny'] and
  view.get('actual_legacy_charge_micro_cny') is None and view.get('available_balance_micro_cny') is None and
  view.get('new_reservation_micro_cny') is None and view.get('refund') is False and
  view.get('old_unknown_released') is False and view.get('financial_authorization') is False,'RECEPTION_RETAINED_UNKNOWN')
 expected_view={'schema','registration_sha256','journal_sha256','baseline_journal_sha256','baseline_bytes','observed_utc','journal_head','rows','complete_task_id','business_day',
  'legacy_retained_risk_micro_cny','day_unsettled_hold_upper_micro_cny','all_retained_risk_micro_cny','confirmed_day_charges_micro_cny',
  'actual_legacy_charge_micro_cny','original_legacy_ceiling_micro_cny','conditional_day_upper_micro_cny','conditional_stricter_upper_micro_cny',
  'available_balance_micro_cny','new_reservation_micro_cny','legacy_busy','legacy_remote_unknown','day_busy','day_remote_unknown','consumed_stages','refund','old_unknown_released','financial_authorization'}
 need(set(view)==expected_view,'RECEPTION_VIEW_FIELDS')
 need(all(type(view[k]) is str and re.fullmatch('[0-9a-f]{64}',view[k]) for k in ('registration_sha256','journal_sha256','baseline_journal_sha256','journal_head')) and
  type(view['business_day']) is str and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',view['business_day']),'RECEPTION_VIEW_IDENTITIES')
 need(type(view['confirmed_day_charges_micro_cny']) is int and 0<=view['confirmed_day_charges_micro_cny']<=100000000 and
  type(view['original_legacy_ceiling_micro_cny']) is int and view['legacy_retained_risk_micro_cny']<=view['original_legacy_ceiling_micro_cny']<=85800000 and
  view['conditional_day_upper_micro_cny']==max(0,100000000-view['all_retained_risk_micro_cny']-view['confirmed_day_charges_micro_cny']) and
  view['conditional_stricter_upper_micro_cny']==max(0,view['original_legacy_ceiling_micro_cny']-view['all_retained_risk_micro_cny']-view['confirmed_day_charges_micro_cny']),'RECEPTION_CONDITIONAL_ARITHMETIC')
 for k in ('legacy_busy','legacy_remote_unknown','day_busy','day_remote_unknown','consumed_stages'):
  need(type(view[k]) is list and len(view[k])<=1024 and all(type(v) is str and 0<len(v)<=96 for v in view[k]) and len(set(view[k]))==len(view[k]),'RECEPTION_STAGE_LIST')
 observed=_projection.stamp(view['observed_utc'])
 need(project(registration_raw,journal_raw,observed)==view,'RECEPTION_EXACT_ORIGINAL_VIEW')
 need(reception['required_consumption']=='Include immutable candidate ref in new manifest/P0P1P2 provenance; original scope validation/native parent/Signer/Registry and resource admission remain mandatory','RECEPTION_ORIGINAL_CONSUMPTION')
 return True


def bind_manifest(manifest_raw,scope_raw,reception_raw,reception_ref,registration_raw,journal_raw):
 """Pure new-subject-only provenance binding before original P0/P1/P2 freeze.

 No previously reviewed/signed manifest is edited by the CLI. Original intake
 consumes this entire new manifest identity; issuer financial fields unchanged.
 """
 manifest=strict(manifest_raw);scope=strict(scope_raw);reception=strict(reception_raw)
 need(type(manifest) is dict and manifest.get('deterministic_issuer_delegation')==scope and
  manifest.get('frozen_review_criteria_required') is True,'NEW_MANIFEST_SCOPE')
 need(type(reception_ref) is dict and set(reception_ref)=={'path','sha256'} and
  type(reception_ref['path']) is str and Path(reception_ref['path']).parts[:1]==('04_reports',) and
  not Path(reception_ref['path']).is_absolute() and '..' not in Path(reception_ref['path']).parts and
  reception_ref['sha256']==sha(reception_raw),'RECEPTION_REF')
 need(reception.get('schema')=='original_receiver_no_external_paid_reception_candidate_r9' and
  reception.get('complete_task_id')==COMPLETE_TASK and reception.get('new_paid_route_enabled') is False and
  reception.get('research_grant') is False and reception.get('native_acceptance') is False,'RECEPTION_NOT_AUTHORITY')
 need(type(reception.get('candidate_scope')) is dict and reception['candidate_scope'].get('sha256')==sha(scope_raw),'RECEPTION_SAME_SCOPE_BYTES')
 validate_reception(reception,scope,scope_raw,registration_raw,journal_raw)
 field='no_external_paid_resource_reception'
 need(field not in manifest,'NEW_MANIFEST_ONLY_NO_OVERWRITE')
 return encode(dict(manifest,**{field:reception_ref}))


def main():
 a=argparse.ArgumentParser();a.add_argument('--scope',type=Path,required=True);a.add_argument('--scope-sha256',required=True)
 a.add_argument('--expected-journal-head',required=True);a.add_argument('--output',type=Path,required=True);args=a.parse_args()
 need(ROOT.resolve(strict=True)==ROOT,'ROOT_PHYSICAL')
 owner=read(ROOT/OWNER_PATH,32768);need(len(owner)==14122 and sha(owner)==OWNER_SHA,'OWNER_SOURCE')
 active=read(ROOT/'00_root_seed/distributed_quant_self_operating_root_v9.txt',32768);need(sha(active)==ROOT_SHA,'ROOT_SOURCE')
 pointer=strict(read(ROOT/'00_root_seed/current_root_package.json',32768));need(pointer.get('sha256')==ROOT_SHA and pointer.get('status')=='active_root_package','ROOT_POINTER')
 need(sha(read(INSTALL/'manifest.json',131072))==INSTALL_MANIFEST,'R2_MANIFEST')
 for name,pin in PINS.items():need(sha(read(INSTALL/'closure/runtime'/name,131072))==pin,'R2_SOURCE')
 need(args.scope.is_absolute() and args.scope.is_relative_to(ROOT/'04_reports'),'SCOPE_REPORT_ONLY')
 raw=read(args.scope,131072);need(sha(raw)==args.scope_sha256,'SCOPE_PIN');scope=strict(raw)
 reg=read(STATE/'task-budget-registration.json');journal=read(STATE/'task-budget-journal-v1.jsonl')
 view=project(reg,journal,datetime.now(timezone.utc));need(view['journal_head']==args.expected_journal_head,'EXPECTED_JOURNAL_HEAD')
 out=args.output;need(out.is_absolute() and out.parent==args.scope.parent and out.name=='NO_EXTERNAL_PAID_RECEPTION_CANDIDATE.json' and
  out.parent.resolve(strict=True)==out.parent,'REPORT_OUTPUT_ONLY')
 result=candidate(scope,{'path':str(args.scope.relative_to(ROOT)),'sha256':sha(raw)},view,ROOT_SHA,datetime.now(timezone.utc))
 # No old financial source can drift between preparation and exclusive output.
 need(read(STATE/'task-budget-registration.json')==reg and read(STATE/'task-budget-journal-v1.jsonl')==journal and read(args.scope,131072)==raw,'SOURCE_CUT_CHANGED')
 data=encode(result);need(len(data)<=32768,'REPLY_BOUND')
 fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
 print(json.dumps({'status':result['status'],'path':str(out.relative_to(ROOT)),'bytes':len(data),'sha256':sha(data),
  'financial_or_native_authorization':False,'journal_written':False,'Provider_calls':0}));return 0
CODES=frozenset(('resource_reception_r9:ALIAS', 'resource_reception_r9:AMOUNT', 'resource_reception_r9:CLOCK_ROLLBACK', 'resource_reception_r9:DAY_CLOCK', 'resource_reception_r9:DAY_CLOSE', 'resource_reception_r9:DAY_HOLD', 'resource_reception_r9:DAY_HOLD_AMOUNT', 'resource_reception_r9:DAY_HOLD_BINDING', 'resource_reception_r9:DAY_SETTLED', 'resource_reception_r9:DAY_WIRE', 'resource_reception_r9:DUPLICATE_KEY', 'resource_reception_r9:DUPLICATE_STAGE', 'resource_reception_r9:EXPECTED_JOURNAL_HEAD', 'resource_reception_r9:FILE_CUSTODY', 'resource_reception_r9:FINITE_LIMITS', 'resource_reception_r9:FINITE_SCOPE', 'resource_reception_r9:JOURNAL_CHAIN', 'resource_reception_r9:JOURNAL_COUNT', 'resource_reception_r9:JOURNAL_FRAME', 'resource_reception_r9:JOURNAL_ROW', 'resource_reception_r9:JOURNAL_ROW_BOUND', 'resource_reception_r9:JSON_BOUND', 'resource_reception_r9:LIMITS', 'resource_reception_r9:NEW_MANIFEST_ONLY_NO_OVERWRITE', 'resource_reception_r9:NEW_MANIFEST_SCOPE', 'resource_reception_r9:NEW_SCOPE_FUTURE_FINITE_WINDOW', 'resource_reception_r9:NONFINITE', 'resource_reception_r9:OPEN_CHANGED', 'resource_reception_r9:ORIGINAL36_PREFIX_NOT_REPLACED', 'resource_reception_r9:ORIGINAL_LEGACY_CAP', 'resource_reception_r9:ORIGINAL_OPEN_NO_RESET', 'resource_reception_r9:ORIGINAL_OWNER_ROOT_SCOPE', 'resource_reception_r9:ORIGINAL_R2_AUTHORITY_COUNT', 'resource_reception_r9:ORIGINAL_REGISTRATION', 'resource_reception_r9:ORIGINAL_REGISTRATION_SHA', 'resource_reception_r9:OWNER_SOURCE', 'resource_reception_r9:PATH_CHANGED', 'resource_reception_r9:PHYSICAL_PATH', 'resource_reception_r9:PROJECTION_SOURCE', 'resource_reception_r9:PROVIDER_RECOVERY', 'resource_reception_r9:R2_MANIFEST', 'resource_reception_r9:R2_SOURCE', 'resource_reception_r9:READ_CHANGED', 'resource_reception_r9:RECEPTION_CONDITIONAL_ARITHMETIC', 'resource_reception_r9:RECEPTION_EXACT_ORIGINAL_VIEW', 'resource_reception_r9:RECEPTION_FALSE_FLAGS', 'resource_reception_r9:RECEPTION_FULL_CONTRACT', 'resource_reception_r9:RECEPTION_NOT_AUTHORITY', 'resource_reception_r9:RECEPTION_NO_MONEY_AUTHORITY', 'resource_reception_r9:RECEPTION_ORIGINAL36_LINEAGE', 'resource_reception_r9:RECEPTION_ORIGINAL_CONSUMPTION', 'resource_reception_r9:RECEPTION_REF', 'resource_reception_r9:RECEPTION_RETAINED_UNKNOWN', 'resource_reception_r9:RECEPTION_SAME_SCOPE_BYTES', 'resource_reception_r9:RECEPTION_STAGE_LIST', 'resource_reception_r9:RECEPTION_VIEW_FIELDS', 'resource_reception_r9:RECEPTION_VIEW_IDENTITIES', 'resource_reception_r9:REPLY_BOUND', 'resource_reception_r9:REPORT_OUTPUT_ONLY', 'resource_reception_r9:ROOT_PHYSICAL', 'resource_reception_r9:ROOT_POINTER', 'resource_reception_r9:ROOT_SOURCE', 'resource_reception_r9:SCOPE_PIN', 'resource_reception_r9:SCOPE_REPORT_ONLY', 'resource_reception_r9:SOURCE_CUT_CHANGED', 'resource_reception_r9:STOPPED_RULE_NOT_USED', 'resource_reception_r9:TIMESTAMP', 'resource_reception_r9:UNKNOWN_KIND'))
if __name__=='__main__':
 try:raise SystemExit(main())
 except (ValueError,OSError,KeyError,TypeError) as e:
  code=e.args[0] if type(e) is ValueError and len(e.args)==1 and type(e.args[0]) is str and e.args[0] in CODES else 'resource_reception_r9:UNMAPPED'
  print(json.dumps({'status':'REFUSED_NO_PROVIDER_NO_OLD_LEDGER_WRITE','predicate':code,'grant':False}));raise SystemExit(2)
