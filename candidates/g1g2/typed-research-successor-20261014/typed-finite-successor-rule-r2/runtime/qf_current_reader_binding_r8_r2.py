"""Fixed standalone R7-forward reader: no implicit loaded d588 fallback."""
import ast,builtins,fcntl,hashlib,importlib,json,marshal,os,stat,subprocess,sys,time,types
from pathlib import Path
from qf_typed_engine_r1.source import need,read_source,nested
from qf_typed_migration_r2 import loaded
from qf_typed_migration_r2.native_source import constants

NAME='qf_current_reader_r8_r2'
PINS={
 NAME+'.py':'96191eec3f441cc078d9f5f3ebab346ffeb665c5b3b9f9e71f5c68c55c812c1b',
 'deterministic_snapshot_query.py':'24604cf9f24fb7f703eae87d42885d0a966c42ce512d88a9febfbbf06f99c4f5',
 'deterministic_snapshot_sandbox.py':'0ce4e6940cabbd168c96268c71c32167cf8b9fbbd3c15ddc0339057c301b8e8e',
}
SOURCE_R7='21ba603c9db4b152c1927eb94a023a045fa5a277859c2e406d8a83edb9df3c32'
ORIGINAL_PHYSICAL='d58801e89a7d04a8cf70221c3002f572dc1549d91037c8beb019629e9dca94cc'
_STD={'fcntl':fcntl,'json':json,'Path':Path,'hashlib':hashlib,'subprocess':subprocess,'sys':sys,
      'stat':stat,'time':time,'os':os,'marshal':marshal}
_MONOTONIC=time.monotonic
_SUBPROCESS_RUN=subprocess.run


def qualification(reader):
 loaded.module(sys.modules[__name__])
 path=Path(__file__).absolute().parent/(NAME+'.py')
 need(reader.__file__==str(path),'eligible_reader_exact_private_path_required')
 raw=read_source(path,PINS[NAME+'.py']);tree=ast.parse(raw);compiled=compile(raw,str(path),'exec',dont_inherit=True)
 constants(reader,tree)
 functions={}
 classes={}
 for node in tree.body:
  if isinstance(node,ast.FunctionDef):
   functions[node.name]=loaded.function(vars(reader).get(node.name),nested(compiled,node.name),node,reader,compiled)
  if isinstance(node,ast.ClassDef):
   klass=vars(reader).get(node.name)
   need(type(klass) is type and klass.__bases__==(ValueError,), 'eligible_reader_exception_class_changed')
   declared={n.name:n for n in node.body if isinstance(n,ast.FunctionDef)}
   need(set(vars(klass))==set(declared)|{'__module__','__doc__','__weakref__'},
        'eligible_reader_exception_members_changed')
   for name,body in declared.items():
    loaded.function(vars(klass)[name],nested(compiled,node.name,name),body,reader,compiled,klass=klass)
   classes[node.name]=klass
 helper_pins={name:pin for name,pin in PINS.items() if name!=NAME+'.py'}
 need(reader._HELPER_PINS==helper_pins and set(reader._HELPERS)==set(helper_pins),
      'eligible_reader_query_sandbox_selection_changed')
 for name,pin in helper_pins.items():
  helper=read_source(path.parent/name,pin)
  need(type(reader._HELPERS[name]) is bytes and reader._HELPERS[name]==helper,
       'eligible_reader_cached_child_source_changed')
 encoder=reader._CANONICAL_ENCODER
 need(type(encoder) is json.JSONEncoder and vars(encoder)==dict(skipkeys=False,ensure_ascii=True,
      check_circular=True,allow_nan=False,sort_keys=True,indent=None,item_separator=',',key_separator=':'),
      'eligible_reader_encoder_configuration_changed')
 for name in ('encode','iterencode'):
  method=getattr(encoder,name)
  need(type(method) is types.MethodType and method.__self__ is encoder and
       method.__func__ is vars(json.JSONEncoder)[name],'eligible_reader_encoder_method_shadowed')
 need(time.monotonic is _MONOTONIC and subprocess.run is _SUBPROCESS_RUN,
      'eligible_reader_clock_or_child_dispatch_changed')
 expected=dict(_STD,**functions,**classes,_HELPERS=reader._HELPERS,
               _HELPER_PINS=reader._HELPER_PINS,_CANONICAL_ENCODER=encoder)
 for name,fn in functions.items():
  need(fn.__builtins__ is vars(builtins),'eligible_reader_builtin_dispatch_changed')
  for code in codes(fn.__code__):
   import dis
   for op in dis.get_instructions(code):
    if op.opname!='LOAD_GLOBAL':continue
    key=op.argval;value=fn.__globals__.get(key,fn.__builtins__.get(key))
    if key in expected:match=value is expected[key]
    elif key=='__file__':match=value==str(path)
    elif key in vars(builtins):match=value is vars(builtins)[key]
    else:match=key.isupper() and key in vars(reader)
    need(match,'eligible_reader_helper_global_binding_changed')
 need(reader.MAX_CURRENT_STATE_BYTES==16777216 and reader.MAX_HISTORY_SCAN_BYTES==134217728 and
      reader.MAX_ROW_BYTES==262144 and reader.MAX_ROWS==65536 and reader.MAX_LEDGER_SCAN_SECONDS==2.0,
      'eligible_reader_original_limits_changed')
 return reader


def codes(code):
 yield code
 for child in code.co_consts:
  if type(child) is types.CodeType:yield from codes(child)


def load():
 # Only this source-fixed read-only module initializes its approved source-byte
 # cache. It does not import the API/application, run SQLite or create a file.
 path=Path(__file__).absolute().parent/(NAME+'.py')
 read_source(path,PINS[NAME+'.py'])
 return qualification(importlib.import_module(NAME))


def inventory(root,*,include_legacy):
 reader=load()
 states,evidence=reader.inventory_current_dispatch_snapshot_evidence(root,include_legacy=include_legacy)
 qualification(reader)
 need(type(evidence) is dict and evidence.get('accepted_projection_complete_eof') is True and
      evidence.get('original_last_record_selection') is True and evidence.get('dispatch_fields_backfilled') is False,
      'eligible_reader_complete_EOF_and_original_dispatch_required')
 return states,evidence


STAGES=frozenset(('PROJECTION_LOCK_SOURCE','SQLITE_SOURCE','PROJECTION_LOCK','QUERY_PROCESS',
                 'QUERY_SOURCE','SANDBOX_INSTALL','SQLITE_OPEN','SQLITE_READONLY_QUERY','TASK_PROJECTION',
                 'LEGACY_LEDGER','CANONICAL_LEDGER','QUARANTINE_INDEX'))
QUERY_CODES=frozenset(('QUERY_TIMEOUT','QUERY_LAUNCH_UNPROVEN','QUERY_REPLY_BOUND','QUERY_REPLY_INVALID',
                      'QUERY_NONZERO','QUERY_STDERR_PRESENT','LOCK_BUSY','FILE_ABSENT','ACCESS_DENIED',
                      'JSON_INVALID','OS_UNPROVEN','READER_UNMAPPED'))
SCAN_NUMERIC=('source_number','physical_rows','bytes_scanned','cache_hits','cache_misses',
              'retained_identity_count','retirement_identity_count','current_state_bytes','cache_retained_bytes')


def failure(error):
 """No raw strings, path, argv or token; bounded source-owned first failure."""
 reader=sys.modules.get(NAME)
 if reader is None or type(error) is not vars(reader).get('RoutedFailure'):return None
 try:qualification(reader)
 except (ValueError,OSError,TypeError,KeyError,AttributeError):return None
 stage=error.stage if error.stage in STAGES else 'READER_STAGE_UNPROVEN'
 allowed=reader.READ_CODES|QUERY_CODES
 predicate=error.predicate if error.predicate in allowed else 'READER_UNMAPPED'
 value=dict(schema='bounded_current_reader_first_failure_r8_r2',stage=stage,predicate=predicate,
            reader_source_sha256=PINS[NAME+'.py'],raw_content_exported=False,first_failure_preserved=True)
 context=error.scan_context
 if type(context) is dict:
  value['scan_context']={key:context[key] if type(context.get(key)) is int and context[key]>=0 else None for key in SCAN_NUMERIC}
  value['scan_context'].update(phase=context.get('phase') if context.get('phase') in ('BEFORE_ROW','TERMINAL_SOURCE_CHECK') else 'UNPROVEN',
                               complete_eof=context.get('complete_eof') is True,raw_content_exported=False)
 process=error.process
 if type(process) is dict:
  value['query_process']={key:process[key] if type(process.get(key)) is bool else None for key in ('timeout','stderr_present','stdout_bounded')}
  value['query_process']['returncode']=process.get('returncode') if type(process.get('returncode')) is int else None
  child=process.get('child_failure')
  if type(child) is dict and child.get('stage') in reader.CHILD_STAGES and child.get('predicate') in reader.CHILD_CODES:
   value['query_process']['child_failure']={key:child.get(key) for key in ('schema','stage','predicate','exception_class','raw_error_exported')}
 return value
