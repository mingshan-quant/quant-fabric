import ast,hashlib,json,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;R=O.parent;sys.path.insert(0,str(R/'runtime'))
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_p_r8 as p
import qf_current_eligible_common_r8 as common
import qf_current_reader_binding_r8_r2 as binding
import qf_current_eligible_worker_r8 as worker_join
import qf_current_eligible_issuer_r8 as issuer
raw=(R/'inputs/actual986_selector_helpers.source.py').read_bytes()
api=types.ModuleType('review_actual_helpers');api.__file__=str(R/'inputs/actual986_selector_helpers.source.py')
api.__dict__.update(Path=Path,json=json,hashlib=hashlib,datetime=datetime,
 api_logger=types.SimpleNamespace(warning=lambda *a,**k:None),READ_LEGACY_TASKS=True,_QUARANTINE_DIGEST_CACHE={})
exec(compile(raw,api.__file__,'exec',dont_inherit=True),vars(api))
proof=p.source_proof((R/'inputs/claim_task_atomically.source.py').read_bytes()+b'\n'+(R/'inputs/renew_worker_task_lease.source.py').read_bytes())
reader=binding.load();cases=[]
with tempfile.TemporaryDirectory() as directory:
 api.PROJECT_ROOT=Path(directory);api.TASKS_LEDGER=Path(directory)/'14_ledgers/tasks.jsonl';api.LEGACY_TASKS_LEDGER=Path(directory)/'02_tasks/tasks.jsonl'
 for file in (api.TASKS_LEDGER,api.LEGACY_TASKS_LEDGER):file.parent.mkdir();file.write_bytes(b'')
 selector.qualify(api,raw,p.api_function)
 for target,top,claimed,known in [(v,None,None,True) for v in (False,0,[],{},None,'')] + [('NODE',None,None,True),('OTHER',None,None,True),(False,'OTHER',None,True),('OTHER','NODE',None,True),(False,None,'OTHER',True),(False,None,None,False)]:
  task=dict(task_id='REVIEW_PENDING',status='pending',task_type='freqtrade_min_backtest',params=dict(target_node=target,D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
  if top is not None:task['target_node']=top
  if claimed is not None:task['claimed_by']=claimed
  if not known:task['params'].pop('D_storage_request')
  expected=api.task_matches_worker(task,'NODE')
  api.TASKS_LEDGER.write_text(json.dumps(task)+'\n')
  assert type(expected) is bool
  assert api.latest_task_states()['REVIEW_PENDING']==task
  states={};sizes={};dispatch={}
  eof=reader.fold_current_stream(api.TASKS_LEDGER,states,sizes,quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states=dispatch)
  assert eof['complete_eof'] is True
  evidence=dict(accepted_projection_complete_eof=True,original_last_record_selection=True,dispatch_fields_backfilled=False,physical_storage_obligation_coverage=False,historical_charge_released=False,original_dispatch_view=dict(schema='original_last_record_dispatch_view_r8_r2',states=dispatch,retirement_control_task_ids=[],historical_charge_released=False))
  view=selector.validate_reader_view(api,states,evidence,raw,p.api_function)
  at='2026-10-14T08:00:00Z'
  node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',runtime_source_hash='a'*64,timestamp=at)
  body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=[])
  result=p.project(states,node,body,proof,at=at,dispatch_view=view)
  assert result['complete'] is True
  inventory=common.inventory(result['current_dispatch_cut'])
  assert len(result['rows'])==int(expected)
  assert inventory['current_potential_task_ids']==(['REVIEW_PENDING'] if expected and known else [])
  assert inventory['current_unproven_task_ids']==(['REVIEW_PENDING'] if expected and not known else [])
  worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64)
  io=types.SimpleNamespace(scope_hash='c'*64,scope={'persistent_roots':list(range(11))})
  state=dict(scope_sha256='c'*64,reservations={})
  owned=dict(status='MATCH',relevant_compute_inventory_complete=True,native_actor_scope='CURRENT_DECLARED_FT_PYTHON_SHELL_FAMILY_AND_HELD_HOST',worker_generation='GEN',worker_source_sha256='a'*64,active_compute_slot_upper_bound=0,jobs=[],observed_utc=at)
  joined=worker_join.join(result,worker,io,state,{},owned,{},dict(unknown_day=True),at=at)
  assert joined['canonical_unmatched_requested_growth_bytes']==(None if expected and not known else 100 if expected else 0)
  assert joined['canonical_unmatched_requested_peak_bytes']==(None if expected and not known else 200 if expected else 0)
  assert joined['retained_positive_charge']==dict(unknown_day=True) and joined['old_charge_released'] is False
  wire=dict(schema_version=issuer.SCHEMA,generation='GEN',observed_utc=at,business_day='2026-10-14',ram_total_bytes=8*1024**3,ram_available_bytes=6*1024**3,d_free_bytes=64*1024**3,d_project_net_growth_bytes=5000,active_compute_processes=0,temporary_peak_bytes=10000,outstanding_task_ids=[],source_identity='a'*64,d_retained_growth_reservation_bytes=4000,current_dispatch_cut=result['current_dispatch_cut'],current_dispatch_cut_sha256=result['current_dispatch_cut_sha256'],current_dispatch_reader_source_sha256=binding.PINS[binding.NAME+'.py'])
  value=dict(node,deterministic_resources=wire)
  limits=dict(ram_peak_bytes=1024**3,temporary_peak_bytes=128*1024**2,max_output_bytes_per_execution=128*1024**2,max_project_bytes_per_business_day=2_000_000_000)
  try:issuer.validate(value,limits,'NODE','GEN',datetime(2026,10,14,8,tzinfo=timezone.utc),states,proof,binding.PINS[binding.NAME+'.py'],dispatch_view=view)
  except Exception as error:
   assert expected
   assert str(error) in ('typed_engine_r1:eligible_issuer_conservative_single_current_compute_slot','typed_engine_r1:eligible_issuer_current_dispatch_demand_UNKNOWN')
   issuer_refused=True
  else:
   assert not expected
   issuer_refused=False
  cases.append(dict(target_type=type(target).__name__,top_target=top,claimed_by=claimed,bounds_known=known,original_match=expected,complete_eof=True,rows=len(result['rows']),future_ids=inventory['current_potential_task_ids'],unknown_ids=inventory['current_unproven_task_ids'],Worker_growth=joined['canonical_unmatched_requested_growth_bytes'],issuer_refused=issuer_refused,old_UNKNOWN_retained=True))
 for status,claimed,lease,identity in [('running','NODE','2026-10-14T08:01:00Z',True),('claimed','OTHER','2026-10-14T08:01:00Z',True),('running','NODE','2026-10-14T07:59:00Z',True),('running',None,'2026-10-14T08:01:00Z',False)]:
  task=dict(task_id='RENEW_REVIEW',status=status,task_type='freqtrade_min_backtest',claimed_by=claimed,lease_expires_at=lease,params=dict(target_node=False,D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
  if identity:task.update(claim_id='CLAIM',worker_generation='GEN')
  api.TASKS_LEDGER.write_text(json.dumps(task)+'\n');states={};sizes={};dispatch={}
  eof=reader.fold_current_stream(api.TASKS_LEDGER,states,sizes,quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states=dispatch)
  evidence=dict(accepted_projection_complete_eof=True,original_last_record_selection=True,dispatch_fields_backfilled=False,physical_storage_obligation_coverage=False,historical_charge_released=False,original_dispatch_view=dict(schema='original_last_record_dispatch_view_r8_r2',states=dispatch,retirement_control_task_ids=[],historical_charge_released=False))
  view=selector.validate_reader_view(api,states,evidence,raw,p.api_function)
  result=p.project(states,node,body,proof,at=at,dispatch_view=view);inventory=common.inventory(result['current_dispatch_cut'])
  assert eof['complete_eof'] is True and len(result['rows'])==1
  expected_unknown=not identity or lease<'2026-10-14T08:00:00Z'
  assert inventory['current_unproven_task_ids']==(['RENEW_REVIEW'] if expected_unknown else [])
  assert inventory['current_potential_task_ids']==([] if expected_unknown else ['RENEW_REVIEW'])
  assert inventory['current_delivered_task_ids']==([] if expected_unknown else ['RENEW_REVIEW'])
  assert result['historical_charge_released'] is False and result['execution_eligible'] is False
  cases.append(dict(status=status,claimed_by=claimed,expiry=lease,identity=identity,rows=1,unknown=expected_unknown,conservative_foreign_renewal_not_authorized=True))
 binding.qualification(reader);selector.qualify(api,raw,p.api_function)
value=dict(schema='author_actual986_target_domain_forward_r8_r3',actual_utc=datetime.now(timezone.utc).isoformat(),status='AFFECTED_SOURCE_TESTS_PASS',cases=cases,original_helper_source_exact=True,reader_source_exact=True,fixture='synthetic scratch JSONL plus actual seven helper CodeTypes and new reader/project/common full functions',claim_called=False,application_started=False,native=False,production=False,live_record_claimability_proven=False)
(R/'AUTHOR_TARGET_DOMAIN_R8_R3.json').write_text(json.dumps(value,indent=2)+'\n')
print(json.dumps(dict(status=value['status'],cases=len(cases))))
