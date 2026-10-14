"""Fixed R7-derived reader/helpers only; bounded scratch EOF, no query child."""
import ast,copy,json,sys,tempfile,types
from pathlib import Path
R=Path(__file__).absolute().parents[1];sys.dont_write_bytecode=True;sys.path.insert(0,str(R/'runtime'))
import qf_current_reader_binding_r8_r2 as binding
import qf_current_dispatch_selector_r8_r2 as selector
import qf_current_eligible_p_r8 as p
reader=binding.load();cases=[]
def passed(n):cases.append(dict(name=n,status='PASS'))
def reject(n,fn):
 try:fn()
 except (ValueError,TypeError,KeyError):passed(n)
 else:raise AssertionError(n)
original=ast.parse((R/'inputs/API_R7_READER_ORIGINAL.py').read_bytes());forward=ast.parse((R/'runtime/qf_current_reader_r8_r2.py').read_bytes())
old={n.name:n for n in original.body if isinstance(n,ast.FunctionDef)};new={n.name:n for n in forward.body if isinstance(n,ast.FunctionDef)}
changed=[k for k,n in old.items() if ast.dump(n,include_attributes=False)!=ast.dump(new[k],include_attributes=False)]
assert changed==['fold_current_stream','_task_snapshot'];passed('all_original_R7_public_API_history_node_methods_AST_exact')
assert reader.MAX_LEDGER_SCAN_SECONDS==2 and reader.MAX_CURRENT_STATE_BYTES==16777216 and reader.MAX_HISTORY_SCAN_BYTES==134217728
passed('scan_time_history_row_and_memory_limits_not_increased')
original_fn=reader.dispatch_summary;reader.dispatch_summary=lambda *a: {}
reject('source_filename_hash_equal_loaded_raw_summary_replaced',lambda:binding.qualification(reader));reader.dispatch_summary=original_fn
original_fn.__wrapped__=None
reject('reader_plain_function_wrapped_None_rejected',lambda:binding.qualification(reader));del original_fn.__wrapped__
encoder=reader._CANONICAL_ENCODER;encoder.encode=lambda *a:'{}'
reject('same_JSONEncoder_instance_method_shadow_rejected',lambda:binding.qualification(reader));del encoder.encode
old_pin=reader._HELPER_PINS['deterministic_snapshot_query.py'];reader._HELPER_PINS['deterministic_snapshot_query.py']='0'*64
reject('query_source_pin_shadow_refused',lambda:binding.qualification(reader));reader._HELPER_PINS['deterministic_snapshot_query.py']=old_pin
assert binding.qualification(reader) is reader
passed('original_reader_source_qualification_restored_after_negative_cases')
with tempfile.TemporaryDirectory() as temp:
 directory=Path(temp);ledger=directory/'tasks.jsonl'
 task=dict(task_id='TASK',task_type='freqtrade_min_backtest',status='pending',params=dict(target_node='OTHER',D_storage_request=dict(persistent_growth_bound_bytes=100,peak_bound_bytes=200)))
 retirement=dict(task_id='TASK',event='task_retired_l02_decommissioned')
 raw=(json.dumps(task)+'\n'+json.dumps(retirement)+'\n').encode();ledger.write_bytes(raw)
 states={};sizes={};controls={};dispatch={}
 proof=reader.fold_current_stream(ledger,states,sizes,quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,retirement_controls=controls,dispatch_states=dispatch)
 assert proof['complete_eof'] is True and proof['bytes_scanned']==len(raw) and controls['TASK']['storage_obligation_released'] is False
 assert states['TASK']['params_object'] is True and states['TASK']['D_storage_request']==task['params']['D_storage_request']
 assert dispatch['TASK']['status'] is None and dispatch['TASK']['status_present'] is False and dispatch['TASK']['params_present'] is False and dispatch['TASK']['params_target_node'] is None
 passed('same_real_fold_preserves_history_and_raw_last_retirement_separately')
 assert selector.classification(dispatch['TASK'],at='2026-10-14T08:00:00Z',parse_instant=p.instant)=='ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
 passed('no_original_status_invented_from_retirement_original_status_or_time')
 # Later genuine lifecycle supersedes retirement in actual dispatcher, despite
 # original sticky monitor evidence. No permanent retirement blacklisting.
 next_task=dict(task,status='pending',params=dict(D_storage_request=dict(persistent_growth_bound_bytes=300,peak_bound_bytes=400)))
 ledger.write_bytes(raw+(json.dumps(next_task)+'\n').encode());states={};sizes={};controls={};dispatch={}
 reader.fold_current_stream(ledger,states,sizes,quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,retirement_controls=controls,dispatch_states=dispatch)
 assert controls and not dispatch['TASK']['retirement_control'] and dispatch['TASK']['params_target_node'] is None and states['TASK']['D_storage_request']['persistent_growth_bound_bytes']==300
 assert selector.classification(dispatch['TASK'],at='2026-10-14T08:00:00Z',parse_instant=p.instant)=='MAY_CLAIM'
 passed('later_original_pending_is_not_hidden_by_sticky_retirement_or_old_params_target')
 ledger.write_bytes(b'not-json\n')
 reject('unindexed_malformed_never_silently_skipped',lambda:reader.fold_current_stream(ledger,{}, {},quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states={}))
 ledger.write_bytes(b'{'*262145+b'\n')
 reject('raw_row_bound_still_before_resource_projection',lambda:reader.fold_current_stream(ledger,{}, {},quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states={}))
 # Existing shared state sizes include raw-dispatch allocations. They cannot
 # consume a second free 16MiB budget independent of command/history evidence.
 ledger.write_bytes((json.dumps(task)+'\n').encode())
 reject('dual_view_memory_charged_to_original_single_ceiling',lambda:reader.fold_current_stream(ledger,{}, {'EXISTING':16777216},quarantine_evidence=True,commitment_fields=True,lifecycle_events=True,dispatch_states={}))
error=reader.RoutedFailure('CANONICAL_LEDGER','STREAM_SCAN_TIME_BOUND',scan_context=dict(phase='BEFORE_ROW',source_number=1,physical_rows=123,bytes_scanned=456,cache_hits=7,complete_eof=False))
value=binding.failure(error)
assert value['predicate']=='STREAM_SCAN_TIME_BOUND' and value['scan_context']['bytes_scanned']==456 and value['scan_context']['cache_misses'] is None and value['raw_content_exported'] is False
passed('finite_first_reader_failure_keeps_real_scan_counts_and_missing_values')
error=reader.RoutedFailure('CANONICAL_LEDGER','SECRET arbitrary text /path TOKEN')
assert binding.failure(error)['predicate']=='READER_UNMAPPED'
passed('unlisted_error_text_never_exported_as_predicate')
print(json.dumps(dict(schema='typed_current_R7_reader_forward_author_r8_r2',tests=len(cases),cases=cases,child_query_executed=False,SQLite_opened=False,application_imported=False,production=False,actual_loaded_API_or_reader=False,resource_qualified=False),indent=2))
