"""Forward v5 same raw-selector cut: synthetic identity/numerics only."""
import copy,json,sys,types
from datetime import datetime
from pathlib import Path
R=Path(__file__).absolute().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(R/'runtime'))
import qf_current_eligible_p_r8 as p
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_common_r8 as common
import qf_current_eligible_worker_r8 as join
import qf_current_eligible_issuer_r8 as issuer
cases=[]
def passed(n):cases.append(dict(name=n,status='PASS'))
def refuse(n,fn):
 try:fn()
 except (ValueError,TypeError,KeyError):passed(n)
 else:raise AssertionError(n)
at='2026-10-14T08:00:00+00:00';now=datetime.fromisoformat(at)
node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',runtime_source_hash='a'*64,timestamp=at)
body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=['OLD'])
old=dict(task_id='OLD',task_type='freqtrade_min_backtest',status='stale_claim',target_node='NODE',params=dict(deterministic_resource_reservation=dict(output_bytes=1000)))
tasks={'OLD':old};raw={'OLD':dict(task_id='OLD',event='task_retired_l02_decommissioned')};view=selector.align(tasks,raw)
proof=p.source_proof((R/'inputs/claim_task_atomically.source.py').read_bytes()+b'\n'+(R/'inputs/renew_worker_task_lease.source.py').read_bytes())
reply=p.project(tasks,node,body,proof,at=at,dispatch_view=view)
wire=dict(schema_version=issuer.SCHEMA,generation='GEN',observed_utc=at,business_day='2026-10-14',ram_total_bytes=8*1024**3,ram_available_bytes=6*1024**3,d_free_bytes=64*1024**3,d_project_net_growth_bytes=5000,active_compute_processes=0,temporary_peak_bytes=10000,outstanding_task_ids=[],source_identity='a'*64,d_retained_growth_reservation_bytes=4000,current_dispatch_cut=reply['current_dispatch_cut'],current_dispatch_cut_sha256=reply['current_dispatch_cut_sha256'],current_dispatch_reader_source_sha256='b'*64)
value=dict(node,deterministic_resources=wire)
limits=dict(ram_peak_bytes=1024**3,temporary_peak_bytes=128*1024**2,max_output_bytes_per_execution=128*1024**2,max_project_bytes_per_business_day=2_000_000_000)
assert issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64,dispatch_view=view) is value
assert common.inventory(reply['current_dispatch_cut'])['retained_numeric_Hub_output_reservation_bytes']==1000
passed('retired_current_domain_exclusion_retains_numeric_Hub_old_obligation_same_cut')
refuse('same_read_command_without_exact_raw_selector_is_insufficient',lambda:issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64))
changed=copy.deepcopy(view);changed['states']['OLD'].update(status='pending',status_present=True,retirement_control=False)
refuse('issuer_original_last_record_becomes_pending_while_Worker_cut_unchanged',lambda:issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64,dispatch_view=changed))
changed=copy.deepcopy(value);changed['deterministic_resources']['schema_version']='worker_deterministic_resources_v4'
refuse('old_v4_surface_gate_wire_does_not_masquerade_as_v5_raw_dispatch',lambda:issuer.validate(changed,limits,'NODE','GEN',now,tasks,proof,'b'*64,dispatch_view=view))
worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64)
io=types.SimpleNamespace(scope_hash='c'*64,scope={'persistent_roots':list(range(11))})
state=dict(scope_sha256='c'*64,reservations={'OLD':{'status':'UNKNOWN','request':{},'claim_id':None}})
owned=dict(status='MATCH',relevant_compute_inventory_complete=True,native_actor_scope='CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST',worker_generation='GEN',worker_source_sha256='a'*64,active_compute_slot_upper_bound=0,jobs=[],observed_utc=at)
cp=dict(unknown_task_ids=['OLD']);day=dict(unknown_day=True)
result=join.join(reply,worker,io,state,{},owned,cp,day,at=at)
assert result['original_checkpoint_inventory']==cp and result['retained_positive_charge']==day and result['canonical_unmatched_requested_growth_bytes']==0 and result['historical_unknown_storage_task_ids']==['OLD']
passed('future_request_sum_zero_not_storage_UNKNOWN_release_or_full_resource_P')
owned_bad=copy.deepcopy(owned);owned_bad['jobs']=[{'binding':{'task_id':'OLD'}}]
refuse('retired_dispatch_still_live_native_Job_refuses_exclusion',lambda:join.join(reply,worker,io,state,{},owned_bad,cp,day,at=at))
refuse('retired_string_not_current_claim_exception',lambda:issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64,current_task='OLD',dispatch_view=view))
current=dict(task_id='NEW',status='running',claimed_by='NODE',claim_id='CLAIM',worker_generation='GEN',lease_expires_at='2026-10-14T08:01:00Z',target_node='NODE',params={})
last=dict(task_id='NEW',status='running',lease_expires_at='2026-10-14T08:01:00Z')
current_view=selector.align({'NEW':current},{'NEW':last})
assert selector.classification(current_view['states']['NEW'],at=at,parse_instant=p.instant)=='ORIGINAL_CURRENT_CUSTODY_UNPROVEN'
passed('backfilled_claim_identity_cannot_exempt_missing_original_renewal_custody')
print(json.dumps(dict(schema='typed_current_selector_same_cut_author_r8_r2',tests=len(cases),cases=cases,native=False,application_imported=False,production=False,grant=False,resource_qualified=False),indent=2))
