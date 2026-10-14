"""Synthetic current-demand/state projection; no actual API qualification."""
import copy,json,sys,types
from pathlib import Path
HERE=Path(__file__).absolute().parent;BASE=HERE.parents[1]
sys.path[:0]=[str(HERE.parent/'runtime'),str(BASE/'typed-engine-isolation-r1/runtime')]
import qf_current_eligible_p_r8 as p
import qf_current_eligible_worker_r8 as w
cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def reject(name,call):
 try:call()
 except (ValueError,TypeError,KeyError):passed(name)
 else:raise AssertionError(name+'_accepted')
at='2026-10-14T08:00:00+00:00'
body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=[])
node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',
 runtime_source_hash='a'*64,timestamp=at)
proof=dict(API_loaded_source_sha256=p.API_SHA,claim_allowed_status='pending',renew_allowed_statuses=['claimed','running'],
 expired_lease_is_renewable=False)
legacy=dict(task_id='OLD',status='stale_claim',target_node='NODE',task_type=None,params=None)
future=dict(task_id='NEW',status='pending',target_node='NODE',task_type='freqtrade_min_backtest',
 params=dict(D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
reply=p.project({'OLD':legacy,'NEW':future},node,body,proof,at=at)
assert reply['historical_unknown_storage_task_ids']==['OLD'] and reply['current_non_dispatchable_task_ids']==['OLD']
assert reply['current_numeric_requested_task_ids']==['NEW'] and legacy['params'] is None
passed('non_dispatchable_legacy_unknown_storage_retained_separately_from_future_demand')
worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64)
io=types.SimpleNamespace(scope_hash='b'*64,scope={'persistent_roots':list(range(11))})
state=dict(scope_sha256='b'*64,reservations={})
owned=dict(status='MATCH',relevant_compute_inventory_complete=True,native_actor_scope='CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST',
 worker_generation='GEN',worker_source_sha256='a'*64,active_compute_slot_upper_bound=0,jobs=[],observed_utc=at)
checkpoint=dict(checkpoint_growth_reservation_bytes=500,unknown_task_ids=['UNRELATED_OLD_CP'])
result=w.join(reply,worker,io,state,{},owned,checkpoint,dict(old_charge_unknown=True),at=at)
assert result['canonical_unmatched_requested_growth_bytes']==100 and result['historical_unknown_storage_task_ids']==['OLD']
assert result['original_checkpoint_inventory']==checkpoint and result['old_charge_released'] is False
passed('future_numeric_requested_P_leaves_old_CP_UNKNOWN_and_day_evidence_unchanged')
for status in ('stale_claim','need_worker_upgrade','stale_current_task'):
 row=dict(legacy,status=status);assert p.classify(row,at=at)=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
passed('three_observed_historical_statuses_use_dispatch_exclusion_never_terminal')
for status in (None,False,0,''):
 reject('unknown_status_'+repr(status)+'_not_default_terminal',lambda:p.classify(dict(legacy,status=status),at=at))
bad=copy.deepcopy(future);bad['params']=None
reply_bad=p.project({'OLD':legacy,'NEW':bad},node,body,proof,at=at)
result=w.join(reply_bad,worker,io,state,{},owned,checkpoint,{},at=at)
assert result['unknown_canonical_task_ids']==['NEW'] and result['canonical_unmatched_requested_growth_bytes'] is None
passed('potential_pending_unknown_request_is_null_P_not_zero')
for status in ('claimed','running'):
 row=dict(future,status=status,claimed_by='NODE',worker_generation='GEN',claim_id='CLAIM',lease_expires_at='2026-10-14T08:01:00+00:00')
 assert p.classify(row,at=at)=='MAY_RENEW_OR_ALREADY_RUNNING'
 row['lease_expires_at']='2026-10-14T07:59:59+00:00'
 assert p.classify(row,at=at)=='ORIGINAL_LEASE_EXPIRED_CURRENT_EXECUTION_UNPROVEN'
passed('expired_lease_alone_does_not_prove_child_exit_or_zero_demand')
bad=copy.deepcopy(owned);bad['jobs']=[dict(binding=dict(task_id='OLD'))]
reject('non_dispatchable_Hub_row_current_Job_still_present',lambda:w.join(reply,worker,io,state,{},bad,checkpoint,{},at=at))
for field,value in [('relevant_compute_inventory_complete',False),('worker_generation','OTHER'),('active_compute_slot_upper_bound',None)]:
 bad=dict(owned);bad[field]=value
 reject('native_actor_'+field+'_unproven_no_exclusion',lambda:w.join(reply,worker,io,state,{},bad,checkpoint,{},at=at))
body.retained_task_ids=['MISSING']
reply_missing=p.project({'OLD':legacy,'NEW':future},node,body,proof,at=at)
reject('missing_requested_history_no_complete_domain',lambda:w.join(reply_missing,worker,io,state,{},owned,checkpoint,{},at=at))
# Old reference AST is a semantic fixture only, explicitly not current986.
import ast
reference=BASE/'frozen/base230/metadata/d-finite-effect-participant-r1/api-reference/main.py'
declarations={n.name:n for n in ast.parse(reference.read_bytes()).body if isinstance(n,ast.FunctionDef)}
assert p.status_refusal(declarations['claim_task_atomically'],('pending',),'claim')
assert p.status_refusal(declarations['renew_worker_task_lease'],('claimed','running'),'renew')
passed('old_reference_status_gate_AST_fixture_only_not_current_source_qualification')
bad=copy.deepcopy(declarations['claim_task_atomically'])
for n in ast.walk(bad):
 if isinstance(n,ast.Compare) and p.get_status(n.left) and isinstance(n.ops[0],ast.NotEq):n.ops[0]=ast.Eq()
reject('different_claim_status_guard_not_same_semantic_proof',lambda:p.status_refusal(bad,('pending',),'claim'))
# A status term inside AND is insufficient: it would allow a non-pending task
# when the other branch was false. No broad literal/token whitelist is used.
bad=copy.deepcopy(declarations['claim_task_atomically'])
for n in ast.walk(bad):
 if isinstance(n,ast.If) and isinstance(n.test,ast.BoolOp) and isinstance(n.test.op,ast.Or) and any(
  isinstance(q,ast.Compare) and p.get_status(q.left) for q in n.test.values):n.test.op=ast.And()
reject('claim_AND_predicate_cannot_prove_pending_only_dispatch',lambda:p.status_refusal(bad,('pending',),'claim'))
print(json.dumps(dict(schema='current_eligible_P_pure_domain_author_draft_r8',tests=len(cases),cases=cases,
 API_actual_source_qualified=False,reader_actual_source_qualified=False,native=False,Provider=False,production=False,
 numeric_fixture_not_resource_evidence=True,old_charge_released=False),indent=2))
