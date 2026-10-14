"""Qualify and compare actual986 last-record dispatch, without running claims.

This is a second view, not a replacement ledger or release decision. The
accepted complete reader remains mandatory. Its reconstructed command fields
may supplement history but cannot change the raw last-record dispatch status.
"""
import ast,builtins,dis,hashlib,json,os,stat,sys,types
from datetime import datetime,timezone
from pathlib import Path
from qf_typed_engine_r1.source import need
from qf_typed_migration_r2 import loaded

HELPERS={
 'latest_task_states':'db770d242bf7bed5fe7bfc64ebc228c91ec680ade1e56f56509ce5f65f8d0571',
 'task_ledger_records':'4651e2beef032e6c09b6d552fd78d9d21b98d27056182acbec1f238a295a40da',
 'read_jsonl':'e2aa17159d9b907b82e6af16bb1d73526e41771ceabca478d7efe2675c6ffba8',
 'quarantine_digests':'5d61174544c54f15e56b437bdab987066dc64626564f884baf683e06cbdba526',
 'quarantine_index_path':'48d22d85c644faf82868a9b83560bc9302116616d5609894e8928c1d4ecaa399',
 'parse_iso':'c4b5244cb2addbf6d1dfe01f24f477b33d279b58d399cbfab57954d7de860ace',
 'task_matches_worker':'e68ec65309f5e2af07b367958fc05c3e083e1bedbd8027fefbb095b27e40284a',
}
RETIREMENT_EVENTS=frozenset(('task_retired_l02_decommissioned','task_retired','task_retired_decommissioned'))
# Actual names must be obtained from the original retirement consumer; unknown
# controls refuse below. This field is not a general absent-status exemption.
FIELDS=('task_id','task_type','status','target_node','claimed_by','claim_id',
        'worker_generation','lease_expires_at','lease_token_sha256')
MAX_LEDGER=134217728
MAX_STATES=65536
MAX_COMPACT=16777216
_JSON_LOADS=json.loads
_HASH_SHA256=hashlib.sha256


def encoded(value):
 return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode('ascii')


def qualify(api,raw,api_function):
 """Exact helper bodies and globals used by the last-record selection chain."""
 loaded.module(sys.modules[__name__])
 tree=ast.parse(raw);lines=raw.decode('utf-8').splitlines(keepends=True)
 nodes={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
 functions={}
 for name,pin in HELPERS.items():
  node=nodes[name];segment=''.join(lines[node.lineno-1:node.end_lineno]).rstrip('\n').encode('utf-8')
  need(hashlib.sha256(segment).hexdigest()==pin,'eligible_selector_original_helper_source_changed')
  functions[name]=api_function(api,raw,name)
 bindings=dict(functions,Path=Path,json=json,hashlib=hashlib,datetime=datetime,
               READ_LEGACY_TASKS=api.READ_LEGACY_TASKS,
               TASKS_LEDGER=api.PROJECT_ROOT/'14_ledgers/tasks.jsonl',
               LEGACY_TASKS_LEDGER=api.PROJECT_ROOT/'02_tasks/tasks.jsonl',
               _QUARANTINE_DIGEST_CACHE=api._QUARANTINE_DIGEST_CACHE,api_logger=api.api_logger)
 need(type(api.READ_LEGACY_TASKS) is bool and type(api._QUARANTINE_DIGEST_CACHE) is dict,
      'eligible_selector_original_namespace_type')
 need(json.loads is _JSON_LOADS and hashlib.sha256 is _HASH_SHA256,
      'eligible_selector_JSON_hash_dependency_changed')
 for fn in functions.values():
  need(fn.__builtins__ is vars(builtins),'eligible_selector_builtins_changed')
  for instruction in instructions(fn.__code__):
   if instruction.opname!='LOAD_GLOBAL':continue
   name=instruction.argval;actual=fn.__globals__.get(name,fn.__builtins__.get(name))
   if name in bindings:
    expected=bindings[name]
    match=(actual==expected if name in ('TASKS_LEDGER','LEGACY_TASKS_LEDGER','READ_LEGACY_TASKS') else actual is expected)
   else:match=name in vars(builtins) and actual is vars(builtins)[name]
   need(match,'eligible_selector_global_binding_changed')
 return functions


def instructions(code):
 for instruction in dis.get_instructions(code):yield instruction
 for child in code.co_consts:
  if type(child) is types.CodeType:yield from instructions(child)


def physical(path,maximum):
 path=Path(path)
 need(path.is_absolute() and path.resolve(strict=True)==path,'eligible_selector_physical_path_required')
 for item in (path,*path.parents):
  info=item.lstat();need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,
                        'eligible_selector_alias_or_reparse')
 info=path.lstat()
 need(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and 0<=info.st_size<=maximum,
      'eligible_selector_file_bound_or_alias')
 return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def source_files(api):
 paths=[api.TASKS_LEDGER]
 if api.READ_LEGACY_TASKS:paths.insert(0,api.LEGACY_TASKS_LEDGER)
 result={}
 for path in paths:
  result[str(path)]=physical(path,MAX_LEDGER)
  index=api.quarantine_index_path(path)
  if not index.exists():result[str(index)]=None;continue
  before=physical(index,1048576);raw=index.read_bytes()
  need(physical(index,1048576)==before and len(raw)==before[2],'eligible_selector_sidecar_changed')
  doc=json.loads(raw)
  need(type(doc) is dict and type(doc.get('quarantined_lines',[])) is list,
       'eligible_selector_sidecar_unknown')
  digests={str(row.get('line_sha256') or '').strip() for row in doc.get('quarantined_lines',[])
           if type(row) is dict and row.get('line_sha256')}
  cached=api._QUARANTINE_DIGEST_CACHE.get(str(index))
  if cached is not None:
   need(type(cached) in (tuple,list) and len(cached)==2 and cached[0]==(before[3],before[2]) and
        cached[1]==digests,'eligible_selector_cached_quarantine_not_same_source')
  result[str(index)]=(before,hashlib.sha256(raw).hexdigest())
 return result


def align(accepted,current):
 """No raw missing status, params fallback or retirement can grant execution."""
 need(type(accepted) is dict and type(current) is dict and len(accepted)<=MAX_STATES and
      len(current)<=MAX_STATES,'eligible_selector_complete_state_bound')
 result={};controls=[]
 for task_id,last in current.items():
  need(type(task_id) is str and type(last) is dict and last.get('task_id')==task_id,
       'eligible_selector_last_record_identity')
  history=accepted.get(task_id)
  retirement=last.get('event') in RETIREMENT_EVENTS and 'status' not in last
  if retirement:
   controls.append(task_id)
   if history is None:continue
  else:
   need(type(history) is dict,'eligible_selector_current_record_missing_accepted_reader')
  need(type(history) is dict and history.get('task_id')==task_id,
       'eligible_selector_history_record_identity')
  for field in FIELDS:
   if field in last:need(history.get(field)==last[field],'eligible_selector_present_dispatch_field_changed')
  if 'params' in last:need(history.get('params')==last['params'],'eligible_selector_present_params_changed')
  selector={field:last.get(field) for field in FIELDS}
  selector.update(status_present='status' in last,params_present='params' in last,
   params_target_node=(last['params'].get('target_node') if type(last.get('params')) is dict else None),
   params_type=type(last.get('params')).__name__,retirement_control=retirement,
   record_identity_sha256=hashlib.sha256(encoded(last)).hexdigest())
  result[task_id]=selector
 for task_id,history in accepted.items():
  need(task_id in current,'eligible_selector_accepted_record_missing_dispatcher')
 need(len(encoded(result))<=MAX_COMPACT,'eligible_selector_compact_current_state_bound')
 return dict(schema='original_last_record_dispatch_view_r8_r2',states=result,
             retirement_control_task_ids=sorted(controls),historical_charge_released=False)


def read(api,accepted,raw,api_function):
 """Caller holds the original shared claim lock; no claim/project writer call."""
 qualify(api,raw,api_function);before=source_files(api)
 current=api.latest_task_states()
 need(source_files(api)==before,'eligible_selector_ledger_or_sidecar_changed')
 result=align(accepted,current)
 qualify(api,raw,api_function)
 return result


def classification(selector,*,at,parse_instant):
 status=selector['status']
 if selector['retirement_control'] is True:
  need(selector['status_present'] is False and status is None,
       'eligible_selector_retirement_has_status')
  return 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
 if type(status) is not str or not status:
  need(False,'eligible_selector_unknown_last_status')
 if status not in ('pending','claimed','running'):
  return 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS'
 if status=='pending':
  if selector['params_type'] not in ('dict','NoneType') or selector['params_present'] and selector['params_type']!='dict' and not selector['target_node']:
   return 'ORIGINAL_CURRENT_CUSTODY_UNPROVEN'
  return 'MAY_CLAIM'
 if not all(type(selector.get(field)) is str and bool(selector[field]) for field in ('claimed_by','claim_id','worker_generation')):
  return 'ORIGINAL_CURRENT_CUSTODY_UNPROVEN'
 expiry=selector['lease_expires_at']
 return ('MAY_RENEW_OR_ALREADY_RUNNING' if parse_instant(expiry)>parse_instant(at) else
         'ORIGINAL_LEASE_EXPIRED_CURRENT_EXECUTION_UNPROVEN')


def loaded_api(path):
 matches=[m for m in tuple(sys.modules.values()) if type(m) is types.ModuleType and
          vars(m).get('__file__')==str(path)]
 need(len(matches)==1,'eligible_selector_actual_API_loaded_module_not_unique')
 return matches[0]


def validate_reader_view(api,accepted,evidence,raw,api_function):
 """Exact original selector source applied to same bounded EOF raw row view.

 The original helpers are qualified but never called to materialize a second
 history list. Source/cut shows every last raw record, including retirement.
 The same fixed reader owns both projections and the physical ledger proofs.
 """
 qualify(api,raw,api_function)
 need(type(evidence) is dict and evidence.get('accepted_projection_complete_eof') is True and
      evidence.get('original_last_record_selection') is True and
      evidence.get('dispatch_fields_backfilled') is False and
      evidence.get('physical_storage_obligation_coverage') is False and
      evidence.get('historical_charge_released') is False,'eligible_selector_exact_complete_reader_component_required')
 view=evidence['original_dispatch_view'];current=view['states']
 need(set(accepted)==set(current) and len(current)<=MAX_STATES and
      len(encoded(current))<=MAX_COMPACT,'eligible_selector_same_complete_row_domain_required')
 # Cache digests used by actual original read_jsonl must describe the exact
 # sidecars authenticated by this complete source view; no poisoned shortcut.
 source_files(api)
 for task_id,last in current.items():
  history=accepted[task_id]
  need(type(last) is dict and type(history) is dict and last.get('task_id')==task_id and
       history.get('task_id')==task_id,'eligible_selector_last_record_identity')
  if last.get('retirement_control') is True:
   need(last.get('status_present') is False and last.get('status') is None,
        'eligible_selector_retirement_has_status')
   continue
  need(all(history.get(field)==last.get(field) for field in FIELDS if field!='lease_token_sha256'),
       'eligible_selector_present_dispatch_field_changed')
  need(type(last.get('source_number')) is int and type(last.get('physical_line')) is int and
       last['physical_line']>0 and type(last.get('record_identity_sha256')) is str,
       'eligible_selector_original_row_identity_required')
 qualify(api,raw,api_function)
 return view
