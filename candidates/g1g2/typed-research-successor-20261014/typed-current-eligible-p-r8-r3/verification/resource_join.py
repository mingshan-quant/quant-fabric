"""Actual private pure resource bodies; native/CP acquisition not invoked."""
import copy,hashlib,json,sys,types
from datetime import datetime,timedelta
from pathlib import Path
HERE=Path(__file__).absolute().parent
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE.parent/'runtime'))
base=types.ModuleType('qf_research_d_io');base.ResearchDIO=type('ResearchDIO',(),{})
base.c=types.SimpleNamespace(instant=datetime.fromisoformat)
live=types.ModuleType('qf_research_d_live');live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
live.LocalStorageOwner=type('LocalStorageOwner',(),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(live.LocalStorageOwner,),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=live.LocalStorageOwner
day=types.ModuleType('qf_d_day_charge');day.day=lambda dt:(dt+timedelta(hours=2)).date().isoformat()
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner,qf_d_day_charge=day)
from qf_typed_migration_r2 import resources as resource,loaded
import qf_current_eligible_p_r8 as dispatch
import qf_current_eligible_common_r8 as common
import qf_current_eligible_worker_r8 as worker_join
cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def refuse(name,call):
    try:call()
    except (ValueError,KeyError,TypeError):passed(name)
    else:raise AssertionError(name+'_accepted')
at='2026-10-14T08:00:00+00:00'
worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64)
io=types.SimpleNamespace(scope_hash='b'*64,scope=dict(persistent_roots=list(range(11))))
body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=[])
node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',runtime_source_hash='a'*64,timestamp=at)
proof=dict(API_loaded_source_sha256=dispatch.API_SHA,claim_allowed_status='pending',renew_allowed_statuses=['claimed','running'],expired_lease_is_renewable=False)
old=dict(task_id='OLD',status='stale_claim',target_node='NODE',task_type='freqtrade_min_backtest',params=None)
reply=dispatch.project({'OLD':old},node,body,proof,at=at)
state=dict(scope_sha256=io.scope_hash,reservations={})
owned=dict(status='MATCH',worker_generation='GEN',worker_source_sha256='a'*64,relevant_compute_inventory_complete=True,
    native_actor_scope='CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST',active_compute_slot_upper_bound=0,jobs=[],observed_utc=at)
checkpoint=dict(checkpoint_growth_reservation_bytes=500,checkpoint_peak_reservation_bytes=700,unknown_task_ids=[])
day_value=dict(business_day='2026-10-14',pending_charge_unknown=False,owned_day_reserved_bytes=1500)
canonical=worker_join.join(reply,worker,io,state,{},owned,checkpoint,day_value,at=at)
native=dict(ram_total_bytes=8*1024**3,ram_available_bytes=6*1024**3,d_free_bytes=64*1024**3)
usage=dict(schema='typed_actual_day_usage_upper_r2',scope_sha256=io.scope_hash,daily_net_growth_upper_bytes=2000,
    observed_at=at,business_day='2026-10-14',old_charge_released=False)
queues=dict(queue_path_interval_complete=True,noncanonical_pending_growth_bytes=100,noncanonical_pending_peak_bytes=200)
for module in (resource,dispatch,common,worker_join):loaded.module(module)
prior=resource.project_v3(worker,io,native,usage,day_value,canonical,owned,queues,at=at)
assert prior['d_project_net_growth_bytes']==2000 and prior['d_retained_growth_reservation_bytes']==2100
assert canonical['historical_unknown_storage_task_ids']==['OLD'] and old['params'] is None
passed('original_numeric_day_CP_and_queue_checks_leave_historical_unknown_and_net_semantics_intact')
bad=copy.deepcopy(canonical);bad['original_checkpoint_inventory']['unknown_task_ids']=['OLD_CP']
refuse('true_local_checkpoint_UNKNOWN_still_blocks_full_numeric_projection',
       lambda:resource.project_v3(worker,io,native,usage,day_value,bad,owned,queues,at=at))
bad=dict(day_value,pending_charge_unknown=True)
refuse('old_day_charge_unknown_not_released_by_Hub_eligibility',
       lambda:resource.project_v3(worker,io,native,usage,bad,canonical,owned,queues,at=at))
bad=dict(queues,queue_path_interval_complete=False)
refuse('incomplete_result_evidence_queue_still_blocks',
       lambda:resource.project_v3(worker,io,native,usage,day_value,canonical,owned,bad,at=at))
refuse('full_v4_requires_actual_reader_binding_not_old_d588_or_fixture',
       lambda:resource.project(worker,io,native,usage,day_value,canonical,owned,queues,at=at))
bad=dict(owned,jobs=[dict(binding=dict(task_id='NOT_IN_CURRENT_CUT'))])
refuse('actual_registered_Job_not_in_complete_canonical_cut_refuses_exclusion',
       lambda:worker_join.join(reply,worker,io,state,{},bad,checkpoint,day_value,at=at))
original=dispatch.classify
dispatch.classify=lambda task,at: 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
refuse('same_disk_source_with_replaced_dispatch_helper_rejected',lambda:loaded.module(dispatch))
dispatch.classify=original
dispatch.classify.__wrapped__=None
refuse('undeclared_wrapped_None_on_dispatch_helper_rejected',lambda:loaded.module(dispatch))
del dispatch.classify.__wrapped__
loaded.module(dispatch)
passed('private_loaded_dispatch_source_requalified_after_negative_fixture_restore')
print(json.dumps(dict(schema='current_cut_resource_source_join_author_r8',tests=len(cases),cases=cases,
    public_original_constructed=False,native=False,actual_CP=False,API=False,reader=False,production=False,
    explicit_class_definition_seams=True,numeric_fixture_is_resource_evidence=False,old_charge_released=False),indent=2))
