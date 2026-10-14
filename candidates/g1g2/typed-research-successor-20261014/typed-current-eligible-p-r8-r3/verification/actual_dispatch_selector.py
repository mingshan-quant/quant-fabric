"""Actual seven helper CodeTypes only; synthetic scratch ledgers, no app/claim."""
import ast,copy,hashlib,json,sys,types,tempfile
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).absolute().parents[1]
sys.dont_write_bytecode=True;sys.path.insert(0,str(ROOT/'runtime'))
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_p_r8 as p
from qf_typed_migration_r2 import loaded
cases=[]
def passed(n):cases.append({'name':n,'status':'PASS'})
def reject(n,fn):
 try:fn()
 except (ValueError,KeyError,TypeError):passed(n)
 else:raise AssertionError(n)
raw=(ROOT/'inputs/actual986_selector_helpers.source.py').read_bytes();tree=ast.parse(raw)
api=types.ModuleType('actual_helpers_fixture');api.__file__=str(ROOT/'inputs/actual986_selector_helpers.source.py')
api.__dict__.update(Path=Path,json=json,hashlib=hashlib,datetime=datetime,
 api_logger=types.SimpleNamespace(warning=lambda *a,**k:None),READ_LEGACY_TASKS=True,_QUARANTINE_DIGEST_CACHE={})
exec(compile(tree,api.__file__,'exec',dont_inherit=True),vars(api))
with tempfile.TemporaryDirectory() as temp:
 api.PROJECT_ROOT=Path(temp);api.TASKS_LEDGER=Path(temp)/'14_ledgers/tasks.jsonl';api.LEGACY_TASKS_LEDGER=Path(temp)/'02_tasks/tasks.jsonl'
 for file in (api.TASKS_LEDGER,api.LEGACY_TASKS_LEDGER):file.parent.mkdir();file.write_bytes(b'')
 assert selector.qualify(api,raw,p.api_function);passed('actual_seven_helper_bodies_and_recursive_globals_qualify')
 original=api.read_jsonl;api.read_jsonl=lambda *a,**k:[]
 reject('same_public_file_changed_loaded_state_helper_refused',lambda:selector.qualify(api,raw,p.api_function));api.read_jsonl=original
 original.__wrapped__=None
 reject('plain_selector_wrapped_None_refused',lambda:selector.qualify(api,raw,p.api_function));del original.__wrapped__
 original_get=api.task_ledger_records;api.latest_task_states.__globals__['task_ledger_records']=lambda:[]
 reject('current_fn_unchanged_selector_global_replaced_refused',lambda:selector.qualify(api,raw,p.api_function));api.task_ledger_records=original_get
 # No claim, renewal, v8 write, constructor or production reader is called.
 task=dict(task_id='ONE',status='pending',target_node='NODE',task_type='freqtrade_min_backtest',params={'D_storage_request':{'persistent_growth_bound_bytes':100,'peak_bound_bytes':200}})
 event=dict(task_id='ONE',status='stale_claim',claimed_by='NODE')
 api.LEGACY_TASKS_LEDGER.write_text(json.dumps(task)+'\n');api.TASKS_LEDGER.write_text(json.dumps(event)+'\n')
 accepted={'ONE':dict(task,status='stale_claim',claimed_by='NODE')}
 view=selector.read(api,accepted,raw,p.api_function)
 assert view['states']['ONE']['params_present'] is False and view['states']['ONE']['params_target_node'] is None
 passed('real_last_record_selects_status_without_restored_params')
 before=copy.deepcopy(accepted);control=dict(task_id='ONE',event='task_retired_l02_decommissioned')
 api.TASKS_LEDGER.write_text(json.dumps(control)+'\n');view=selector.read(api,accepted,raw,p.api_function)
 assert selector.classification(view['states']['ONE'],at='2026-10-14T08:00:00Z',parse_instant=p.instant)=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS' and before==accepted
 passed('recognized_retirement_excludes_current_dispatch_without_changing_history')
 reject('absent_status_unknown_event_not_terminal',lambda:selector.classification(selector.align(accepted,{'ONE':dict(control,event='UNKNOWN')})['states']['ONE'],at='2026-10-14T08:00:00Z',parse_instant=p.instant))
 reject('present_original_status_disagrees_with_accepted_reader',lambda:selector.align(accepted,{'ONE':dict(event,status='pending')}))
 reject('accepted_component_missing_original_dispatch_row',lambda:selector.align(accepted,{}))
 bad=dict(task);bad['params']={'D_storage_request':{'persistent_growth_bound_bytes':0,'peak_bound_bytes':0}}
 reject('present_original_params_changed_not_backfilled',lambda:selector.align({'ONE':task},{'ONE':bad}))
 api.TASKS_LEDGER.write_text(json.dumps(event)+'\n')
 idx=api.quarantine_index_path(api.TASKS_LEDGER);idx.write_text(json.dumps({'quarantined_lines':[]}))
 st=idx.stat();api._QUARANTINE_DIGEST_CACHE[str(idx)]=((st.st_mtime_ns,st.st_size),{'POISON'})
 reject('same_mtime_sidecar_cache_wrong_digest_refused',lambda:selector.source_files(api));api._QUARANTINE_DIGEST_CACHE.clear()
 reject('retirement_control_with_status_not_absent_exemption',lambda:selector.align(accepted,{'ONE':dict(control,status='pending')}))
 # Exact new 56ca claim/renew source used for the AST gates. No execution.
 current=(ROOT/'inputs/claim_task_atomically.source.py').read_bytes()+b'\n\n'+(ROOT/'inputs/renew_worker_task_lease.source.py').read_bytes()
 proof=p.source_proof(current)
 assert proof['selector_helper_sources']==selector.HELPERS
 passed('actual986_claim_renew_proof_includes_exact_selector_source_chain')
 node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='GEN',runtime_source_hash='a'*64,timestamp='2026-10-14T08:00:00Z')
 body=types.SimpleNamespace(node_id='NODE',worker_generation='GEN',runtime_source_hash='a'*64,retained_task_ids=['ONE'])
 view=selector.align(accepted,{'ONE':control})
 result=p.project(accepted,node,body,proof,at='2026-10-14T08:00:00Z',dispatch_view=view)
 assert result['current_non_dispatchable_task_ids']==['ONE'] and result['rows'][0]['D_storage_request']==task['params']['D_storage_request'] and result['historical_charge_released'] is False
 passed('same_cut_preserves_numeric_history_and_explicit_raw_retirement_selector')
 # Backfilled node cannot hide currently unassigned raw pending dispatch.
 accepted_other={'ONE':dict(task,target_node='OTHER')};raw_pending={'ONE':dict(task_id='ONE',status='pending')}
 view=selector.align(accepted_other,raw_pending);body.retained_task_ids=[]
 result=p.project(accepted_other,node,body,proof,at='2026-10-14T08:00:00Z',dispatch_view=view)
 assert len(result['rows'])==1 and result['current_numeric_requested_task_ids']==['ONE']
 passed('raw_current_unassigned_pending_not_excluded_by_history_target')
print(json.dumps(dict(schema='actual986_dispatch_selector_author_r8_r2',tests=len(cases),cases=cases,
 claim_called=False,renew_called=False,application_imported=False,production=False,native=False,resource_qualified=False),indent=2))
