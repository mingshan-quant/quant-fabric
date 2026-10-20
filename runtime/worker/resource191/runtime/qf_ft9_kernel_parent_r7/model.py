"""Bounded kernel frames and original CP attempt transitions; no engine/OS calls."""
import base64
from copy import deepcopy
import hashlib
import json
import math
import re
from . import original_verifier_model_r4 as original

MAX_INPUT=1048576
MAX_OUTPUT=9437184
MARKER='ft9_memory_kernel_r7'
MODE='typed-FT9-finite-backtesting-memory-r5'
SUCCESS_KEYS=frozenset(('schema','context','capsule_b64','capsule_sha256','candidate','execution_window_seconds',
 'runtime_identity','stats_sha256','metadata_sha256','source_subset','input_cut','kernel_effect_mode',
 'OS_readonly_claimed','native_network_firewall_claimed','capsule_authenticated','resource_or_grant_qualified','economic_acceptance'))
FALSE_KEYS=('OS_readonly_claimed','native_network_firewall_claimed','capsule_authenticated','resource_or_grant_qualified','economic_acceptance')
STAGES=frozenset(('SOURCE','INPUT','INPUT_PLAN','INPUT_INVENTORY','OFFLINE_INSTALL','LOADED_SOURCE',
 'ORIGINAL_EXCHANGE','MIGRATION_PRECHECK','ORIGINAL_CONSTRUCTOR','ORIGINAL_START','ACTUAL_CAPTURE','COST_CAPSULE'))

def need(ok,code):
 if not ok:raise ValueError('ft9_kernel_parent_r7:'+code)

def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(value):return hashlib.sha256(encoded(value)).hexdigest()
def sha(raw):return hashlib.sha256(raw).hexdigest()

def finite_tree(value):
 count=0
 def visit(v,depth):
  nonlocal count
  count+=1;need(count<=262144 and depth<=32,'FRAME_TREE_BOUND')
  if type(v) is dict:
   need(all(type(k) is str and len(k)<=1024 for k in v),'FRAME_KEY')
   for item in v.values():visit(item,depth+1)
  elif type(v) is list:
   for item in v:visit(item,depth+1)
  elif type(v) is str:need(len(v)<=MAX_OUTPUT,'FRAME_STRING_BOUND')
  elif type(v) is int:need(v.bit_length()<=4096,'FRAME_INTEGER_BOUND')
  elif type(v) is float:need(math.isfinite(v),'FRAME_NONFINITE')
  else:need(v is None or type(v) is bool,'FRAME_TYPE')
 visit(value,0)

def input_bound(value):
 upper=0;count=0
 def visit(item,depth):
  nonlocal upper,count
  count+=1;upper+=8;need(count<=65536 and depth<=32 and upper<=MAX_INPUT,'REQUEST_BOUND')
  if type(item) is dict:
   need(all(type(k) is str and len(k)<=1024 for k in item),'REQUEST_KEYS')
   for key,v in item.items():upper+=6*len(key.encode())+4;visit(v,depth+1)
  elif type(item) is list:
   for v in item:visit(v,depth+1)
  elif type(item) is str:
   need(len(item)<=MAX_INPUT,'REQUEST_BOUND');upper+=6*len(item.encode())+2
  elif type(item) is int:need(item.bit_length()<=4096,'REQUEST_INTEGER_BOUND');upper+=item.bit_length()+4
  elif type(item) is float:need(math.isfinite(item),'REQUEST_NONFINITE');upper+=32
  else:need(item is None or type(item) is bool,'REQUEST_TYPE')
  need(upper<=MAX_INPUT,'REQUEST_BOUND')
 visit(value,0)

def strict(pairs):
 value={}
 for key,item in pairs:need(key not in value,'FRAME_DUPLICATE');value[key]=item
 return value

def decode(raw,limit):
 need(type(raw) is bytes and 0<len(raw)<=limit,'FRAME_BOUND')
 value=json.loads(raw,object_pairs_hook=strict,parse_constant=lambda _:need(False,'FRAME_NONFINITE'))
 need(type(value) is dict,'FRAME_OBJECT');finite_tree(value);return value

def request(spec,task,expected):
 need(type(spec) is dict and set(spec)=={'mode','config','params','runtime_binding','source_context'} and spec['mode']==MODE,'REQUEST')
 need(encoded(spec['params'])==encoded(task['params']) and spec['source_context']==expected,'REQUEST_ASSOCIATION')
 need(type(spec['runtime_binding']) is dict and spec['runtime_binding'].get('ready_sha256')==expected['runtime_ready_sha256'] and
      spec['runtime_binding'].get('task_id')==task['task_id'],'REQUEST_READY')
 input_bound(spec);raw=encoded(spec);need(0<len(raw)<=MAX_INPUT,'REQUEST_BOUND')
 return raw,dict(request_sha256=sha(raw),request_bytes=len(raw),context=deepcopy(expected))

def intent(state,boundary,task,identity,*,preparation=False):
 marker_key='ft9_memory_preparation_r7' if preparation else MARKER
 next_state=deepcopy(state);record=original.started(next_state,boundary,task)
 need(marker_key not in record,'REPLAY_FORBIDDEN')
 marker=dict(schema='typed_FT9_memory_kernel_attempt_r7',state='INTENT_OCCUPIED',identity=deepcopy(identity),
  automatic_retry=False,refund=False,old_charge_released=False)
 need(len(encoded(marker))<=4096,'MARKER_BOUND');record[marker_key]=marker
 return next_state,digest(marker)

def terminal(state,boundary,task,intent_sha,outcome,*,preparation=False):
 marker_key='ft9_memory_preparation_r7' if preparation else MARKER
 next_state=deepcopy(state);record=original.started(next_state,boundary,task);prior=record.get(marker_key)
 need(type(prior) is dict and prior.get('state')=='INTENT_OCCUPIED' and digest(prior)==intent_sha,'INTENT_CHANGED')
 need(type(outcome) is dict and outcome.get('state') in ('CAPTURE_RETURNED','REFUSED','UNKNOWN') and len(encoded(outcome))<=4096,'TERMINAL_BOUND')
 record[marker_key]=dict(prior,state=outcome['state'],outcome=deepcopy(outcome));return next_state

CHILD_PREDICATES=frozenset(('ACTUAL_LOADED_VERSION', 'ACTUAL_OFFLINE_AUDIT_ASSOCIATION', 'ACTUAL_STRATEGY_FILE_IDENTITY', 'CANDLE_SCALAR_NONFINITE_OR_TYPE', 'CAPTURE_STDOUT_BOUND', 'DATA_FILE_BYTE_BOUND', 'DATA_FINAL_FILE_CHANGED', 'DATA_FINAL_INVENTORY_CHANGED_OR_TIME', 'DATA_INVENTORY_BOUND', 'DATA_OPEN_CHANGED', 'DATA_POST_DIRECTORY_CHANGED', 'DATA_POST_FILE_CHANGED', 'DATA_POST_NAMES_CHANGED', 'DATA_READ_CHANGED', 'DATA_ROW_BOUND', 'DATA_TOTAL_BYTE_BOUND', 'DUPLICATE_JSON_KEY', 'EXPLICIT_KERNEL_SPEC', 'FINITE_ORIGINAL_CANDLE_ROWS', 'FINITE_STRATEGY_SEARCH_DIRECTORY', 'FT9_capture_r5:complete_actual_trade_count', 'FT9_capture_r5:cyclic_result', 'FT9_capture_r5:encoded_result_bound', 'FT9_capture_r5:finite_comparison', 'FT9_capture_r5:finite_numeric_array', 'FT9_capture_r5:nonfinite_decimal', 'FT9_capture_r5:nonfinite_result', 'FT9_capture_r5:numpy_array_descriptor', 'FT9_capture_r5:numpy_module_shape', 'FT9_capture_r5:numpy_scalar_descriptor', 'FT9_capture_r5:one_actual_result_strategy', 'FT9_capture_r5:original_result_fields', 'FT9_capture_r5:result_byte_bound', 'FT9_capture_r5:result_integer_bound', 'FT9_capture_r5:result_keys', 'FT9_capture_r5:result_string_bound', 'FT9_capture_r5:result_text_bound', 'FT9_capture_r5:result_tree_bound', 'FT9_capture_r5:unsupported_result_type', 'FT9_finite_plan_r5:D_effect_domain', 'FT9_finite_plan_r5:credentialless_static_exchange', 'FT9_finite_plan_r5:date_range', 'FT9_finite_plan_r5:exact_offline_exchange_family', 'FT9_finite_plan_r5:explicit_backtest_isolated_mode', 'FT9_finite_plan_r5:explicit_bounded_fee', 'FT9_finite_plan_r5:finite_amount_dry_run_wallet', 'FT9_finite_plan_r5:finite_amount_stake_amount', 'FT9_finite_plan_r5:finite_execution_options', 'FT9_finite_plan_r5:finite_open_trade_count', 'FT9_finite_plan_r5:finite_two_day_range', 'FT9_finite_plan_r5:one_plain_strategy_class', 'FT9_finite_plan_r5:original_IStrategy_base', 'FT9_finite_plan_r5:original_layout', 'FT9_finite_plan_r5:plan_shape', 'FT9_finite_plan_r5:strategy_AST_bound', 'FT9_finite_plan_r5:strategy_bytes', 'FT9_finite_plan_r5:strategy_from_import', 'FT9_finite_plan_r5:strategy_identity', 'FT9_finite_plan_r5:strategy_import', 'FT9_finite_plan_r5:strategy_object_mutation', 'FT9_finite_plan_r5:strategy_private_lookup', 'FT9_finite_plan_r5:strategy_shape', 'FT9_finite_plan_r5:supported_call_shape', 'FT9_finite_plan_r5:supported_strategy_class_member', 'FT9_finite_plan_r5:supported_strategy_method', 'FT9_finite_plan_r5:top_level_effect_shape', 'FT9_finite_plan_r5:unsupported_strategy_attribute', 'FT9_finite_plan_r5:unsupported_strategy_call_member', 'FT9_finite_plan_r5:unsupported_strategy_control', 'FT9_finite_plan_r5:unsupported_strategy_name', 'FT9_finite_plan_r5:unsupported_strategy_named_call', 'FT9_migration_inventory_r5:data_file_alias', 'FT9_migration_inventory_r5:data_file_changed', 'FT9_migration_inventory_r5:directory_changed', 'FT9_migration_inventory_r5:filename_bound', 'FT9_migration_inventory_r5:filename_shape', 'FT9_migration_inventory_r5:finite_numeric_seconds', 'FT9_migration_inventory_r5:finite_unique_names', 'FT9_migration_inventory_r5:funding_seconds_missing', 'FT9_migration_inventory_r5:funding_timeframe', 'FT9_migration_inventory_r5:inventory_entry_bound', 'FT9_migration_inventory_r5:inventory_time_bound', 'FT9_migration_inventory_r5:object_type', 'FT9_migration_inventory_r5:observation_schema', 'FT9_migration_inventory_r5:original_CandleType_would_reject', 'FT9_migration_inventory_r5:original_funding_migration_may_mutate', 'FT9_migration_inventory_r5:path_reparse', 'FT9_migration_inventory_r5:physical_path', 'FT9_migration_inventory_r5:source_timeframe_seconds_missing', 'FT9_migration_inventory_r5:trading_mode', 'FT9_source_subset_r5:Backtesting_callee_identity', 'FT9_source_subset_r5:Backtesting_direct_helper_pointer', 'FT9_source_subset_r5:actual_loaded_module', 'FT9_source_subset_r5:datahandler_globals', 'FT9_source_subset_r5:declared_member', 'FT9_source_subset_r5:decorator_count', 'FT9_source_subset_r5:loaded_function_binding', 'FT9_source_subset_r5:migration_callee_identity', 'FT9_source_subset_r5:nonliteral_default', 'FT9_source_subset_r5:ordinary_function_descriptor', 'FT9_source_subset_r5:original_Backtesting_class', 'FT9_source_subset_r5:original_Binanceusdm_subclass', 'FT9_source_subset_r5:original_JSON_handler_class', 'FT9_source_subset_r5:original_ccxt_module_pointer', 'FT9_source_subset_r5:original_descriptor', 'FT9_source_subset_r5:original_direct_helper_class', 'FT9_source_subset_r5:original_enum_class', 'FT9_source_subset_r5:original_enum_members', 'FT9_source_subset_r5:original_exchange_resolution_graph', 'FT9_source_subset_r5:original_filename_regex', 'FT9_source_subset_r5:original_timeframe_pointer', 'FT9_source_subset_r5:physical_package_root', 'FT9_source_subset_r5:source_final_changed', 'FT9_source_subset_r5:source_identity', 'FT9_source_subset_r5:source_open_changed', 'FT9_source_subset_r5:source_read_changed', 'FT9_source_subset_r5:source_reparse', 'FT9_source_subset_r5:source_shape', 'FT9_source_subset_r5:tiers_identity', 'FT9_source_subset_r5:tiers_open_changed', 'FT9_source_subset_r5:tiers_read_changed', 'FT9_source_subset_r5:tiers_reparse', 'FT9_source_subset_r5:tiers_shape', 'FT9_source_subset_r5:undeclared_Backtesting_method', 'FT9_source_subset_r5:unsupported_decorator', 'KERNEL_FIELDS_SHAPE', 'KERNEL_INPUT_BOUND', 'MEMORY_MODE_POST_CHANGED', 'NONFINITE_DATA_JSON', 'NONFINITE_INPUT_JSON', 'OFFLINE_BUNDLE_BYTE_BOUND', 'ORIGINAL_BACKTESTING_INSTANCE', 'ORIGINAL_BINANCEUSDM_INSTANCE', 'ORIGINAL_CONTEXT_AND_READY', 'ORIGINAL_EXCHANGE_OPTION_METHOD', 'ORIGINAL_KERNEL_UNPROVEN', 'ORIGINAL_LOADED_STRATEGY_FILE', 'ORIGINAL_OFFLINE_ENV_BINDING', 'ORIGINAL_RUNTIME_PROFILE', 'ORIGINAL_TIERS_POST_CHANGED', 'PRIVATE_INDEX_IDENTITY', 'PRIVATE_INDEX_SHAPE', 'PRIVATE_NAMESPACE_ALREADY_LOADED', 'PRIVATE_SOURCE_IDENTITY', 'PRIVATE_SOURCE_OPEN_CHANGED', 'PRIVATE_SOURCE_READ_CHANGED', 'PRIVATE_SOURCE_REPARSE', 'PRIVATE_SOURCE_SHAPE', 'SOURCE_OR_INPUT_UNPROVEN', 'STRATEGY_POST_CHANGED', 'STRATEGY_SEARCH_TIME_BOUND', 'VENDOR_STDIO_BOUND', 'VENDOR_STDIO_SHAPE', 'ft9_capsule_r2:JSON_byte_bound', 'ft9_capsule_r2:JSON_object', 'ft9_capsule_r2:audit_execution_window', 'ft9_capsule_r2:audit_time', 'ft9_capsule_r2:audit_time_required', 'ft9_capsule_r2:capsule_byte_bound', 'ft9_capsule_r2:capsule_file_identity', 'ft9_capsule_r2:capsule_file_index', 'ft9_capsule_r2:capsule_member_shape', 'ft9_capsule_r2:capsule_member_size', 'ft9_capsule_r2:capsule_source_schema', 'ft9_capsule_r2:context_fields', 'ft9_capsule_r2:cost_JSON_byte_bound', 'ft9_capsule_r2:cost_JSON_object', 'ft9_capsule_r2:duplicate_JSON_key', 'ft9_capsule_r2:duplicate_capsule_member', 'ft9_capsule_r2:exact_capsule_members', 'ft9_capsule_r2:execution_window', 'ft9_capsule_r2:expanded_capsule_bound', 'ft9_capsule_r2:explicit_v3_contract', 'ft9_capsule_r2:external_context_or_window_mismatch', 'ft9_capsule_r2:finite_complete_trade_count', 'ft9_capsule_r2:finite_trade_count', 'ft9_capsule_r2:invalid_archive', 'ft9_capsule_r2:nonfinite_JSON', 'ft9_capsule_r2:offline_audit_shape', 'ft9_capsule_r2:one_complete_strategy', 'ft9_capsule_r2:original_offline_contract_binding', 'ft9_capsule_r2:params_context_mismatch', 'ft9_capsule_r2:runtime_identity_fields', 'ft9_capsule_r2:runtime_identity_mismatch', 'ft9_capsule_r2:same_strategy_source', 'ft9_capsule_r2:stats_raw_byte_bound', 'ft9_memory_export:aggregate_payload_bound', 'ft9_memory_export:bound_runtime_identity_required', 'ft9_memory_export:cache_must_already_be_disabled', 'ft9_memory_export:complete_trade_count', 'ft9_memory_export:config_and_params', 'ft9_memory_export:dict_keys', 'ft9_memory_export:exact_json_types', 'ft9_memory_export:exact_strategy_class', 'ft9_memory_export:exact_strategy_directory', 'ft9_memory_export:execution_contract', 'ft9_memory_export:explicit_v3_request', 'ft9_memory_export:external_execution_window', 'ft9_memory_export:finite_date_range', 'ft9_memory_export:finite_pairs', 'ft9_memory_export:freqai_forbidden', 'ft9_memory_export:inline_strategy', 'ft9_memory_export:inline_strategy_only', 'ft9_memory_export:integer_bound', 'ft9_memory_export:nonfinite_value', 'ft9_memory_export:one_result_strategy', 'ft9_memory_export:one_strategy', 'ft9_memory_export:one_strategy_comparison', 'ft9_memory_export:original_dimensions', 'ft9_memory_export:original_json_data', 'ft9_memory_export:original_pair_whitelist', 'ft9_memory_export:parent_appendix', 'ft9_memory_export:pre_serialization_bound', 'ft9_memory_export:research_offline_only', 'ft9_memory_export:same_strategy_bytes', 'ft9_memory_export:serialized_bound', 'ft9_memory_export:static_pairlist', 'ft9_memory_export:strategy_bytes_bound', 'ft9_memory_export:strategy_class', 'ft9_memory_export:strategy_file_name', 'ft9_memory_export:strategy_hash', 'ft9_memory_export:strategy_syntax', 'ft9_memory_export:string_bound', 'ft9_memory_export:task_path_or_command_override', 'ft9_memory_export:tree_bound', 'ft9_source_inventory:absolute_package_root', 'ft9_source_inventory:aggregate_source_bound', 'ft9_source_inventory:declared_version_source', 'ft9_source_inventory:source_final_changed', 'ft9_source_inventory:source_open_changed', 'ft9_source_inventory:source_physical', 'ft9_source_inventory:source_read_changed', 'ft9_source_inventory:source_reparse', 'ft9_source_inventory:source_scan_final_time_bound', 'ft9_source_inventory:source_scan_time_bound', 'ft9_verifier_entry:base64_bound', 'ft9_verifier_entry:fresh_cost_namespace_required', 'ft9_verifier_entry:input_byte_bound', 'ft9_verifier_entry:isolated_no_site_no_bytecode_required', 'ft9_verifier_entry:load_source_changed', 'ft9_verifier_entry:no_arbitrary_arguments', 'ft9_verifier_entry:nonfinite_input', 'ft9_verifier_entry:request_fields', 'ft9_verifier_entry:short_output_write', 'ft9_verifier_entry:source_identity', 'ft9_verifier_entry:source_open_changed', 'ft9_verifier_entry:source_physical', 'ft9_verifier_entry:source_read_changed', 'ft9_verifier_entry:source_reparse', 'ft9_verifier_entry:source_shape', 'ft9_verifier_entry:terminal_source_changed', 'offline_metadata_bundle_hash_mismatch', 'offline_metadata_bundle_not_object', 'offline_metadata_bundle_or_hash_missing', 'offline_metadata_bundle_schema_invalid', 'offline_metadata_bundle_unreadable', 'offline_metadata_ccxt_parse_symbol_missing', 'offline_metadata_ccxt_unavailable', 'offline_metadata_ccxt_version_mismatch', 'offline_metadata_contract_hash_missing', 'offline_metadata_exchange_invalid', 'offline_metadata_execution_assumptions_missing', 'offline_metadata_execution_semantics_invalid', 'offline_metadata_fee_semantics_invalid', 'offline_metadata_freqtrade_version_mismatch', 'offline_metadata_memory_audit_bound', 'offline_metadata_memory_audit_missing', 'offline_metadata_memory_audit_repeated', 'offline_metadata_must_not_claim_historical_truth', 'offline_metadata_network_mode_invalid', 'offline_metadata_raw_source_hash_missing', 'offline_metadata_required_symbol_missing', 'offline_metadata_required_symbols_invalid', 'offline_metadata_required_symbols_missing', 'offline_metadata_semantic_class_invalid', 'offline_metadata_symbols_invalid'))

CHILD_PREDICATES=CHILD_PREDICATES|frozenset(['exact_R4:BASELINE', 'exact_R4:CONTROL', 'exact_R4:STRATEGY', 'exact_R4:DSL', 'exact_R4:NATIVE_PROFILE', 'exact_R4:EVIDENCE_REF', 'exact_R4:COST', 'exact_R4:DURATION', 'ft9_capsule_r2:exact_R4_projection'])

def output(raw,returncode,identity,parent_window):
 need(type(returncode) is int and type(raw) is bytes and raw.endswith(b'\n'),'OUTPUT_FRAME')
 value=decode(raw[:-1],MAX_OUTPUT)
 if returncode==2:
  need(set(value)=={'schema','stage','predicate','exception_class','first_failure_preserved','raw_error_exported','effect_attempted','input_context','execution_eligible','automatic_retry'} and
   value['schema']=='FT9_finite_kernel_first_failure_r6' and value['stage'] in STAGES and
   type(value['predicate']) is str and value['predicate'] in CHILD_PREDICATES and
   value['exception_class'] in ('ValueError','TypeError','Refusal','JSONDecodeError','OSError','FileNotFoundError','RecursionError','OTHER') and
   value['first_failure_preserved'] is True and value['raw_error_exported'] is False and
   type(value['effect_attempted']) is bool and value['execution_eligible'] is False and value['automatic_retry'] is False,'CHILD_FAILURE')
  ctx=value['input_context'];need(ctx is None or type(ctx) is dict and set(ctx)=={'file_ordinal','row_ordinal','column_ordinal'} and
   all(v is None or type(v) is int and 0<=v<bound for v,bound in zip((ctx['file_ordinal'],ctx['row_ordinal'],ctx['column_ordinal']),(256,2*1024*1024,12))),'CHILD_FAILURE_CONTEXT')
  return dict(state='REFUSED',child_failure=value,output_sha256=sha(raw),output_bytes=len(raw))
 need(returncode==0 and set(value)==SUCCESS_KEYS and value['schema']=='FT9_actual_memory_capture_r5' and
      value['context']==identity['context'] and all(value[k] is False for k in FALSE_KEYS),'OUTPUT_ASSOCIATION')
 window=value['execution_window_seconds']
 need(type(parent_window) is list and len(parent_window)==2 and all(type(v) is int for v in parent_window) and
      type(window) is list and len(window)==2 and all(type(v) is int for v in window) and
      parent_window[0]<=window[0]<=window[1]<=parent_window[1]+1,'CHILD_CLOCK_WINDOW')
 need(type(value['capsule_b64']) is str and len(value['capsule_b64'])<=8*1024*1024,'CAPSULE_BOUND')
 try:capsule=base64.b64decode(value['capsule_b64'],validate=True)
 except (ValueError,TypeError):raise ValueError('ft9_kernel_parent_r7:CAPSULE_FRAME') from None
 need(0<len(capsule)<=6*1024*1024 and sha(capsule)==value['capsule_sha256'],'CAPSULE_HASH')
 for name in ('stats_sha256','metadata_sha256'):need(type(value[name]) is str and re.fullmatch('[0-9a-f]{64}',value[name]),'CAPTURE_HASH')
 need(type(value['candidate']) is dict and type(value['runtime_identity']) is dict and type(value['source_subset']) is dict and type(value['input_cut']) is dict and
      value['kernel_effect_mode']=='FINITE_SOURCE_LIMITED_WITH_ORIGINAL_PARENT_ACCOUNTING','CAPTURE_FIELDS')
 return dict(state='CAPTURE_RETURNED',capture=value,capsule=capsule,output_sha256=sha(raw),output_bytes=len(raw))

CODES=frozenset(('CHILD_REFUSED', 'ACTUAL_KERNEL_BOUND_METHOD', 'ACTUAL_KERNEL_CALLSITE', 'CAPSULE_BOUND', 'CAPSULE_HASH', 'CAPTURE_FIELDS', 'CAPTURE_HASH', 'CHILD_CLOCK_WINDOW', 'CHILD_FAILURE', 'CHILD_FAILURE_CONTEXT', 'CLAIM_CHANGED', 'CONFIG_MARKET', 'CONTEXT', 'COST_ORIGINAL_PROFILE', 'FINITE_TRADES', 'FRAME_BOUND', 'FRAME_DUPLICATE', 'FRAME_INTEGER_BOUND', 'FRAME_KEY', 'FRAME_NONFINITE', 'FRAME_OBJECT', 'FRAME_STRING_BOUND', 'FRAME_TREE_BOUND', 'FRAME_TYPE', 'GRANT_CHANGED', 'INTENT_CHANGED', 'JSON_BOUND', 'MARKER_BOUND', 'METADATA_BASENAME', 'METADATA_BUNDLE_HASH_OR_BOUND', 'METADATA_CONTRACT', 'METADATA_CONTRACT_HASH', 'METADATA_ENV', 'METADATA_ENV_D_SCOPE', 'METADATA_IDENTITY', 'METADATA_RESPONSE_OR_REDIRECT', 'METADATA_SEMANTICS', 'METADATA_TRANSPORT_CHANGED', 'NATIVE_ALLOCATION', 'NATIVE_CLOSE', 'NATIVE_CREATE', 'NATIVE_EXCLUSIVE_DESTINATION', 'NATIVE_FLUSH', 'NATIVE_PAYLOAD_BOUND', 'NATIVE_PREALLOCATE', 'NATIVE_READBACK', 'NATIVE_WRITE', 'ORIGINAL_ACTIVE_TASK', 'ORIGINAL_FINITE_WINDOW', 'ORIGINAL_RESULT_ACK_RECORD_BOUND', 'OUTPUT_ASSOCIATION', 'OUTPUT_FRAME', 'PINNED_METADATA_TLS', 'REPLAY_FORBIDDEN', 'REQUEST', 'REQUEST_ASSOCIATION', 'REQUEST_BOUND', 'REQUEST_READY', 'SOURCE_SELECTED_IO', 'STARTED_REQUIRED', 'TERMINAL_BOUND', 'VERIFIER_ASSOCIATION', 'WORKER_SOURCE'))


def parent_failure(error,process,outcome):
 code='UNMAPPED'
 if isinstance(error,ValueError) and len(error.args)==1 and type(error.args[0]) is str:
  text=error.args[0]
  if text.startswith('ft9_kernel_parent_r7:') and text.split(':',1)[1] in CODES:code=text.split(':',1)[1]
 result=dict(schema='bounded_FT9_kernel_parent_failure_r7',stage='JOB_OR_TERMINAL',predicate=code,
  exception_class=type(error).__name__ if type(error).__name__ in ('ValueError','OSError','TimeoutError','RuntimeError') else 'OTHER',
  first_failure_preserved=code!='UNMAPPED',raw_error_exported=False,process=deepcopy(process),automatic_retry=False,refund=False)
 if type(outcome) is dict and outcome.get('state')=='REFUSED' and code=='CHILD_REFUSED':
  result['child_failure']=deepcopy(outcome['child_failure']);result['first_failure_preserved']=True
 return result

CHILD_PREDICATES=CHILD_PREDICATES|frozenset(['FT9_source_subset_r5:build_compiler_identity', 'FT9_source_subset_r5:build_manifest_source_pin', 'FT9_source_subset_r5:build_physical_filename', 'r19_code_byte_bound', 'r19_code_item_depth_or_byte_bound', 'r19_cpython311_required', 'r19_exact_CodeType_required', 'r19_fingerprint_dependency_binding_changed', 'r19_integer_bound', 'r19_native_cli:CAPTURE_BINDING_CHANGED', 'r19_native_cli:COMPLETE_BYTE_PAYLOADS', 'r19_native_cli:COUNTED_D_CONFIG', 'r19_native_cli:CREDENTIALLESS_RESEARCH_CONFIG', 'r19_native_cli:DYNAMIC_CONFIG_WRITER', 'r19_native_cli:EXPLICIT_SELECTOR', 'r19_native_cli:FINITE_MEMORY_EXPORT_REQUIRED', 'r19_native_cli:NATIVE_CLASS', 'r19_native_cli:NATIVE_CLI_NONZERO_EXIT', 'r19_native_cli:NATIVE_COST_OR_SIZE_CHANGED', 'r19_native_cli:NATIVE_EFFECT_MODE_CHANGED', 'r19_native_cli:NATIVE_EFFECT_OR_DIMENSIONS_CHANGED', 'r19_native_cli:NATIVE_MODULE', 'r19_native_cli:NATIVE_START_BINDING', 'r19_native_cli:ONE_ACTUAL_BACKTEST', 'r19_native_cli:ONE_COMPLETE_NATIVE_RESULT_REQUIRED', 'r19_native_cli:ORIGINAL_FINITE_PLAN_CHANGED', 'r19_native_cli:ORIGINAL_FIXED_SAMPLE', 'r19_native_cli:ORIGINAL_FIXED_STRATEGY', 'r19_native_cli:ORIGINAL_INLINE_SOURCE', 'r19_native_cli:UNDECLARED_CHILD_EFFECT', 'r19_nonfinite_code_constant_refused', 'r19_unordered_member_or_tuple_bound', 'r19_unsupported_code_constant'])
