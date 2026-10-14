"""Private pure data/projection tests; never Main ROOT/Provider/paid code/CLI."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,json,sys,importlib.util,ast
sys.dont_write_bytecode=True
R=Path(__file__).resolve().parents[1];SOURCE=R.parent/'current-resource-reception-r9-delivery/received-56be4208/originals'
spec=importlib.util.spec_from_file_location('_own_no_paid_candidate',R/'runtime/prepare_no_paid_reception.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
p=m._projection
reg=(SOURCE/'task-budget-registration.json').read_bytes();journal=(SOURCE/'task-budget-journal-v1.jsonl').read_bytes()
now=datetime(2026,10,15,0,0,tzinfo=timezone.utc);view=p.project(reg,journal,now)
assert view['legacy_retained_risk_micro_cny']==15532032 and view['day_unsettled_hold_upper_micro_cny']==2228224 and view['all_retained_risk_micro_cny']==17760256
assert view['conditional_day_upper_micro_cny']==82239744 and view['conditional_stricter_upper_micro_cny']==68039744
assert view['available_balance_micro_cny'] is None and view['new_reservation_micro_cny'] is None
assert view['legacy_busy']==[] and view['legacy_remote_unknown']==['governance'] and view['day_busy']==[]
cases=['actual36row_source_only_NO_SEND_hold_retained_not_refunded','old85800000_ceiling_and100000000_day_not_balance','original_unknown_governance_preserved_no_global_zero']
assert p.project(reg,journal,now+timedelta(days=1))['all_retained_risk_micro_cny']==17760256
cases.append('unknown_retained_across06business_day')
def refuses(label,call):
 try:call()
 except (ValueError,KeyError,TypeError):cases.append(label)
 else:raise AssertionError(label)
refuses('chain_tamper',lambda:p.project(reg,journal.replace(b'15532032',b'15532033',1),now))
refuses('partial_EOF',lambda:p.project(reg,journal[:-1],now))
refuses('clock_rollback',lambda:p.project(reg,journal,datetime(2026,10,8,tzinfo=timezone.utc)))
original=json.loads((R.parent/'finite-subject-r2/root/04_reports/finite-research187-20261014-r2/scope.precriteria.json').read_bytes())
scope=dict(original,not_before=(now+timedelta(hours=1)).isoformat(),expires_at=(now+timedelta(hours=4)).isoformat())
ref={'path':'04_reports/SYNTHETIC_NOT_LIVE/scope.json','sha256':p.sha(p.encode(scope))}
out=m.candidate(scope,ref,view,m.ROOT_SHA,now)
assert out['status']=='PREPARED_NOT_ENROLLED' and out['new_paid_route_enabled'] is False and out['research_grant'] is False and out['native_acceptance'] is False
assert out['finance_history']['all_retained_risk_micro_cny']==17760256 and out['new_financial_reservation_micro_cny'] is None
cases.append('future_original_v3_candidate_only_no_registration_grant_or_paid_route')
refuses('old_expired_scope',lambda:m.candidate(original,ref,view,m.ROOT_SHA,now))
refuses('wrong_Root',lambda:m.candidate(scope,ref,view,'0'*64,now))
refuses('wrong_owner',lambda:m.candidate(dict(scope,owner_source={'path':str(m.OWNER_PATH),'sha256':'0'*64}),ref,view,m.ROOT_SHA,now))
refuses('Dcap_expansion',lambda:m.candidate(dict(scope,limits=dict(scope['limits'],max_project_bytes_per_business_day=2000000001)),ref,view,m.ROOT_SHA,now))
refuses('relative_stopped_RuleR2_not_substituted',lambda:m.candidate(dict(scope,schema_version='hermes_deterministic_relative_RUN_issuer_scope_v4'),ref,view,m.ROOT_SHA,now))
reception=p.encode(out);reception_ref={'path':'04_reports/SYNTHETIC_NOT_LIVE/NO_EXTERNAL_PAID_RECEPTION_CANDIDATE.json','sha256':p.sha(reception)}
manifest={'constructed_by':'SYNTHETIC_NOT_LIVE','frozen_review_criteria_required':True,'deterministic_issuer_delegation':scope}
bound=m.bind_manifest(p.encode(manifest),p.encode(scope),reception,reception_ref,reg,journal);assert p.strict(bound)['no_external_paid_resource_reception']==reception_ref
cases.append('new_manifest_provenance_full_hash_binding_before_P0P1P2_only')
refuses('do_not_overwrite_reviewed_manifest_provenance',lambda:m.bind_manifest(bound,p.encode(scope),reception,reception_ref,reg,journal))
refuses('grant_forgery_reception_refused',lambda:m.bind_manifest(p.encode(manifest),p.encode(scope),p.encode(dict(out,research_grant=True)),{'path':reception_ref['path'],'sha256':p.sha(p.encode(dict(out,research_grant=True)))},reg,journal))
refuses('cross_scope_receipt_refused',lambda:m.bind_manifest(p.encode(dict(manifest,deterministic_issuer_delegation=dict(scope,max_epochs=2))),p.encode(dict(scope,max_epochs=2)),reception,reception_ref,reg,journal))
for label,key,value in [('eligible','execution_eligible',True),('renewed','old_authority_renewed',True),('reserved','new_financial_reservation_micro_cny',1),('refund','refund',True),('enrolled','status','ENROLLED'),('source','source_qualified',True),('balance','available_balance_micro_cny',1)]:
 forged=p.encode(dict(out,**{key:value}));fref=dict(reception_ref,sha256=p.sha(forged))
 refuses('forged_'+label,lambda forged=forged,fref=fref:m.bind_manifest(p.encode(manifest),p.encode(scope),forged,fref,reg,journal))
forged=p.encode(dict(out,finance_history=dict(view,legacy_retained_risk_micro_cny=0,day_unsettled_hold_upper_micro_cny=0,all_retained_risk_micro_cny=0)))
refuses('zeroed_finance_history',lambda:m.bind_manifest(p.encode(manifest),p.encode(scope),forged,dict(reception_ref,sha256=p.sha(forged)),reg,journal))
for field,value in [('conditional_stricter_upper_micro_cny',100000000),('original_legacy_ceiling_micro_cny',100000000)]:
 forged=p.encode(dict(out,finance_history=dict(view,**{field:value})))
 refuses('forged_view_'+field,lambda forged=forged:m.bind_manifest(p.encode(manifest),p.encode(scope),forged,dict(reception_ref,sha256=p.sha(forged)),reg,journal))
for field,value in [('legacy_remote_unknown',[]),('consumed_stages',[]),('journal_sha256','0'*64),('journal_head','0'*64)]:
 forged=p.encode(dict(out,finance_history=dict(view,**{field:value})))
 refuses('exact_raw_projection_'+field,lambda forged=forged:m.bind_manifest(p.encode(manifest),p.encode(scope),forged,dict(reception_ref,sha256=p.sha(forged)),reg,journal))
for f in (R/'runtime').glob('*.py'):
 text=f.read_text();tree=ast.parse(text);compile(text,str(f),'exec',dont_inherit=True)
 assert not any(isinstance(n,ast.Import) and any(a.name.split('.')[0] in ('openai','httpx','requests','subprocess','run_agent') for a in n.names) for n in ast.walk(tree))
assert 'Ledger(' not in (R/'runtime/prepare_no_paid_reception.py').read_text()
cases.append('no_paid_runtime_import_or_old_ledger_writer')
print(json.dumps(dict(tests=len(cases),cases=cases,fixture='plain original journal data + synthetic future scope, no real ROOT or original code execution',Provider=0,original_R2_runtime_called=False,Root=False,new_grant=False)))
