"""Synthetic Worker/issuer cut agreement and old-ledger retention cases.

No API/Reader/native/issuer initializer, claim, Provider or application import.
The pure issuer gate is exercised; actual source wrapper remains UNQUALIFIED.
"""
import ast,copy,hashlib,json,sys,types
from pathlib import Path
from datetime import datetime
HERE=Path(__file__).absolute().parent;ROOT=HERE.parents[1]
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE.parent/'runtime'))
import qf_current_eligible_p_r8 as p
import qf_current_eligible_common_r8 as common
import qf_current_eligible_worker_r8 as worker_join
import qf_current_eligible_issuer_r8 as issuer
import qf_current_eligible_issuer_assembly_r8 as assembly

cases=[]
def passed(name):cases.append(dict(name=name,status='PASS'))
def refuse(name,call):
    try:call()
    except (ValueError,TypeError,KeyError):passed(name)
    else:raise AssertionError(name+'_accepted')

at='2026-10-14T08:00:00+00:00';now=datetime.fromisoformat(at)
worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64)
node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',
          runtime_source_hash='a'*64,timestamp=at)
body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=[])
reference=ROOT/'frozen/base230/metadata/d-finite-effect-participant-r1/api-reference/main.py'
proof=p.source_proof(reference.read_bytes()) # old source is a semantic fixture, not actual986
old=dict(task_id='OLD',status='stale_claim',target_node='NODE',task_type='freqtrade_min_backtest',
         params=dict(deterministic_resource_reservation=dict(output_bytes=1000)))
tasks={'OLD':old}
reply=p.project(tasks,node,body,proof,at=at);cut=reply['current_dispatch_cut']
inventory=common.inventory(cut)
assert inventory['original_outstanding_task_ids']==['OLD'] and inventory['current_potential_task_ids']==[]
assert inventory['historical_unknown_storage_task_ids']==['OLD'] and inventory['retained_numeric_Hub_output_reservation_bytes']==1000
passed('stale_original_inventory_and_numeric_Hub_hold_retained_but_no_current_dispatch_slot')
wire=dict(schema_version=issuer.SCHEMA,generation='GEN',observed_utc=at,business_day='2026-10-14',
    ram_total_bytes=8*1024**3,ram_available_bytes=6*1024**3,d_free_bytes=64*1024**3,
    d_project_net_growth_bytes=5000,active_compute_processes=0,temporary_peak_bytes=10000,
    outstanding_task_ids=[],source_identity='a'*64,d_retained_growth_reservation_bytes=4000,
    current_dispatch_cut=cut,current_dispatch_cut_sha256=common.digest(cut),current_dispatch_reader_source_sha256='b'*64)
value=dict(node,deterministic_resources=wire)
limits=dict(ram_peak_bytes=1024**3,temporary_peak_bytes=128*1024**2,max_output_bytes_per_execution=128*1024**2,
            max_project_bytes_per_business_day=2_000_000_000)
original=copy.deepcopy(tasks)
assert issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64) is value and tasks==original
passed('same_complete_cut_gate_preserves_original_history_objects_no_global_P_claim')
altered=copy.deepcopy(tasks);altered['OLD']['status']='pending'
refuse('issuer_newly_dispatchable_row_not_in_Worker_cut',lambda:issuer.validate(value,limits,'NODE','GEN',now,altered,proof,'b'*64))
refuse('issuer_complete_canonical_read_omits_legacy_row',lambda:issuer.validate(value,limits,'NODE','GEN',now,{},proof,'b'*64))
altered=copy.deepcopy(tasks);altered['OLD']['params']['deterministic_resource_reservation']['output_bytes']=2000
refuse('issuer_historical_reservation_changed_same_status',lambda:issuer.validate(value,limits,'NODE','GEN',now,altered,proof,'b'*64))
for key,replacement in [('schema_version','worker_deterministic_resources_v3'),('outstanding_task_ids',['OLD']),
        ('d_retained_growth_reservation_bytes',999),('d_project_net_growth_bytes',None),('active_compute_processes',1),
        ('current_dispatch_reader_source_sha256','c'*64),('business_day','2026-10-13')]:
    invalid=copy.deepcopy(value);invalid['deterministic_resources'][key]=replacement
    refuse('issuer_'+key+'_differential_refusal',lambda:issuer.validate(invalid,limits,'NODE','GEN',now,tasks,proof,'b'*64))
altered=copy.deepcopy(value);altered['deterministic_resources']['current_dispatch_cut']['rows'][0]['canonical_terminal']=True
refuse('cut_tamper_without_reconstruction',lambda:issuer.validate(altered,limits,'NODE','GEN',now,tasks,proof,'b'*64))
refuse('current_task_string_not_a_claim_cannot_remove_new_output_reservation',
       lambda:issuer.validate(value,limits,'NODE','GEN',now,tasks,proof,'b'*64,current_task='OLD'))
altered=copy.deepcopy(value);altered['deterministic_resources']['d_project_net_growth_bytes']=1_999_999_999
refuse('old_day_net_not_free_space_and_no_new_output_room',lambda:issuer.validate(altered,limits,'NODE','GEN',now,tasks,proof,'b'*64))
altered=dict(limits,ram_peak_bytes=-1)
refuse('negative_limit_cannot_improve_RAM_margin',lambda:issuer.validate(value,altered,'NODE','GEN',now,tasks,proof,'b'*64))
current=dict(task_id='TASK',status='running',target_node='NODE',claimed_by='NODE',worker_generation='GEN',claim_id='CLAIM',
    lease_expires_at='2026-10-14T08:01:00+00:00',lease_token_sha256=hashlib.sha256(('r'*64).encode()).hexdigest(),
    task_type='freqtrade_min_backtest',params=dict(D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
active=dict(tasks,TASK=current);reply_active=p.project(active,node,body,proof,at=at)
active_value=copy.deepcopy(value);r=active_value['deterministic_resources']
r.update(current_dispatch_cut=reply_active['current_dispatch_cut'],current_dispatch_cut_sha256=reply_active['current_dispatch_cut_sha256'],
         outstanding_task_ids=['TASK'],active_compute_processes=1)
assert issuer.validate(active_value,limits,'NODE','GEN',now,active,proof,'b'*64,current_task='TASK',retained_reply_token='r'*64) is active_value
passed('same_actual_claim_shape_and_token_current_slot_exception_only_one_task')
refuse('retained_reply_wrong_original_token',lambda:issuer.validate(active_value,limits,'NODE','GEN',now,active,proof,'b'*64,
                                                                   current_task='TASK',retained_reply_token='s'*64))
refuse('lease_expired_after_cut_does_not_clear_native_child',lambda:issuer.validate(active_value,limits,'NODE','GEN',
    datetime.fromisoformat('2026-10-14T08:01:00+00:00'),active,proof,'b'*64,current_task='TASK'))
future=dict(current,status='pending',claim_id=None,claimed_by=None,lease_expires_at=None)
pending=dict(tasks,TASK=future);pr=p.project(pending,node,body,proof,at=at)
pv=copy.deepcopy(value);pv['deterministic_resources'].update(current_dispatch_cut=pr['current_dispatch_cut'],
                                                         current_dispatch_cut_sha256=pr['current_dispatch_cut_sha256'])
refuse('another_pending_original_task_still_occupies_single_slot',lambda:issuer.validate(pv,limits,'NODE','GEN',now,pending,proof,'b'*64))
bad=dict(current,status='MYSTERY');unproven=dict(tasks,TASK=bad);ur=p.project(unproven,node,body,proof,at=at)
uv=copy.deepcopy(value);uv['deterministic_resources'].update(current_dispatch_cut=ur['current_dispatch_cut'],
                                                         current_dispatch_cut_sha256=ur['current_dispatch_cut_sha256'])
refuse('unrecognized_status_no_terminal_default_or_numeric_P_zero',lambda:issuer.validate(uv,limits,'NODE','GEN',now,unproven,proof,'b'*64))
raw=assembly.assemble();frozen=(HERE.parent/'upstream/research_deterministic_grant_forward_v4.py').read_bytes()
assert raw==frozen and hashlib.sha256(raw).hexdigest()==issuer.ISSUER_SHA
passed('one_exact_original_fresh_resource_body_forward_all_other_source_bytes_preserved')
assert p.READER_SHA is None and p.API_SOURCE_PATH is None
passed('actual_source_binding_not_filled_from_old_reader_or_fixture_proof')
issuer.canonical_compatible({'OLD':old},tasks)
passed('original_canonical_supplied_fields_same_complete_reader_state')
retired=dict(task_id='RETIRED',event='task_retired_l02_decommissioned',original_status='pending')
issuer.canonical_compatible({'RETIRED':retired},tasks)
assert retired['original_status']=='pending' and 'status' not in retired
passed('legal_retirement_control_does_not_manufacture_terminal_or_command_and_raw_record_preserved')
refuse('unrecognized_control_omission_not_allowed',lambda:issuer.canonical_compatible(
       {'RETIRED':dict(retired,event='MYSTERY')},tasks))
refuse('retirement_event_with_status_not_blanket_exemption',lambda:issuer.canonical_compatible(
       {'RETIRED':dict(retired,status='running')},tasks))
refuse('canonical_valid_status_change_cannot_hide_behind_reader_snapshot',lambda:issuer.canonical_compatible(
       {'OLD':dict(old,status='pending')},tasks))
restored=dict(old,task_type='freqtrade_min_backtest',params=dict(D_storage_request=dict(persistent_growth_bound_bytes=10,peak_bound_bytes=20)))
issuer.canonical_compatible({'OLD':dict(task_id='OLD',status='stale_claim',target_node='NODE')},{'OLD':restored})
passed('complete_reader_can_restore_prior_command_fields_while_all_last_row_supplied_fields_match')
print(json.dumps(dict(schema='same_current_dispatch_cut_issuer_author_r8',tests=len(cases),cases=cases,
    actual_API=False,actual_reader=False,actual_native=False,actual_issuer_adoption=False,grant=False,
    original_history_changed=False,numeric_fixture_is_resource_evidence=False,Provider=False,production=False),indent=2))
