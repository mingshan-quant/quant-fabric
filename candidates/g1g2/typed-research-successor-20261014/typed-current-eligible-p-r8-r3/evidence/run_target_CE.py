import ast,hashlib,json,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;R=O.parent/'typed-current-eligible-p-r8-r2';sys.path.insert(0,str(R/'runtime'))
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_p_r8 as p
import qf_current_eligible_common_r8 as common
import qf_current_reader_binding_r8_r2 as binding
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
 for target in (False,0,[],{}):
  task=dict(task_id='REVIEW_PENDING',status='pending',task_type='freqtrade_min_backtest',params=dict(target_node=target,D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
  api.TASKS_LEDGER.write_text(json.dumps(task)+'\n')
  assert api.task_matches_worker(task,'NODE') is True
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
  assert result['complete'] is True and result['rows']==[] and result['current_numeric_requested_task_ids']==[]
  inventory=common.inventory(result['current_dispatch_cut'])
  assert inventory['current_potential_task_ids']==[] and inventory['current_unproven_task_ids']==[]
  cases.append(dict(target_type=type(target).__name__,original_match=True,complete_eof=True,new_complete=True,new_rows=0,new_future_ids=inventory['current_potential_task_ids'],new_unknown_ids=inventory['current_unproven_task_ids']))
 binding.qualification(reader);selector.qualify(api,raw,p.api_function)
value=dict(schema='independent_actual986_falsey_target_dispatch_CE_r8_r2',actual_utc=datetime.now(timezone.utc).isoformat(),status='COUNTEREXAMPLE_REPRODUCED',cases=cases,original_helper_source_exact=True,reader_source_exact=True,fixture='synthetic scratch JSONL plus actual seven helper CodeTypes and new reader/project/common full functions',claim_called=False,application_started=False,native=False,production=False,live_record_claimability_proven=False)
(O/'FALSEY_TARGET_COUNTEREXAMPLE.json').write_text(json.dumps(value,indent=2)+'\n')
print(json.dumps(dict(status=value['status'],cases=len(cases))))
