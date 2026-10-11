from pathlib import Path
import hashlib
R=Path(__file__).resolve().parents[2]; old=R/'candidate/runtime'; out=old/'d_hub_commitment_cut_r2'
sha=lambda b:hashlib.sha256(b).hexdigest()
(out/'qf_d_hub_commitment_cut_v1.py').write_bytes((old/'qf_d_hub_commitment_cut_v1.py').read_bytes())
(out/'deterministic_snapshot_sandbox.py').write_bytes((old/'deterministic_snapshot_sandbox.py').read_bytes())
query=(old/'deterministic_snapshot_query.py').read_text()
query=query.replace("def main():\n", '''STAGE = 'QUERY_SOURCE'
QUERY_CODES = frozenset(('snapshot_query_source_bound', 'snapshot_query_physical_file',
    'snapshot_query_database_unknown', 'snapshot_query_WAL_index_unknown',
    'snapshot_query_database_changed', 'snapshot_query_root',
    'snapshot_query_compiled_source_identity', 'snapshot_linux_x86_64_required'))
SQLITE_CODES = {1:'SQLITE_ERROR', 2:'SQLITE_INTERNAL', 3:'SQLITE_PERM', 5:'SQLITE_BUSY',
    6:'SQLITE_LOCKED', 7:'SQLITE_NOMEM', 8:'SQLITE_READONLY', 9:'SQLITE_INTERRUPT',
    10:'SQLITE_IOERR', 11:'SQLITE_CORRUPT', 13:'SQLITE_FULL', 14:'SQLITE_CANTOPEN',
    15:'SQLITE_PROTOCOL', 17:'SQLITE_SCHEMA', 21:'SQLITE_MISUSE', 26:'SQLITE_NOTADB'}

def failure(error):
    code = error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if isinstance(code,str) and code in QUERY_CODES: predicate=code
    elif isinstance(error, sqlite3.Error):
        numeric=getattr(error,'sqlite_errorcode',None)
        predicate=SQLITE_CODES.get(numeric & 255 if type(numeric) is int else None,'SQLITE_OTHER')
    elif isinstance(error, FileNotFoundError): predicate='FILE_ABSENT'
    elif isinstance(error, PermissionError): predicate='ACCESS_DENIED'
    elif isinstance(error, OSError): predicate='SECCOMP_INSTALL_REFUSED' if STAGE=='SANDBOX_INSTALL' else 'OS_UNPROVEN'
    else: predicate='QUERY_UNMAPPED'
    return dict(schema='bounded_Hub_query_failure_v2', stage=STAGE, predicate=predicate,
        exception_class=('SQLITE' if isinstance(error,sqlite3.Error) else
            'ValueError' if isinstance(error,ValueError) else 'OSError'), raw_error_exported=False)

def main():
    global STAGE
''')
query=query.replace("    guard=install()", "    STAGE='SANDBOX_INSTALL'\n    guard=install()\n    STAGE='SQLITE_READONLY_QUERY'")
query=query.replace("        print('{\"status\":\"SNAPSHOT_UNKNOWN_NO_WRITE_NO_RETRY\"}');raise SystemExit(2)", "        print(json.dumps(failure(sys.exc_info()[1]),sort_keys=True));raise SystemExit(2)")
# Exact query stages, no new query or SQL.
query=query.replace("    conn=sqlite3.connect(uri", "    global STAGE\n    STAGE='SQLITE_OPEN'\n    conn=sqlite3.connect(uri")
query=query.replace("        conn.execute('PRAGMA query_only=ON')", "        STAGE='SQLITE_READONLY_QUERY'\n        conn.execute('PRAGMA query_only=ON')")
qpath=out/'deterministic_snapshot_query_diagnostic_v2.py';qpath.write_text(query)
reader=(old/'deterministic_preengine_snapshot.py').read_text()
reader=reader.replace('deterministic_snapshot_query.py','deterministic_snapshot_query_diagnostic_v2.py').replace('50fd542ea3ae7d10256cce936407d7358962e769a85080545aa385c0ac5f171b',sha(qpath.read_bytes()))
addition='''
READ_CODES = frozenset(('preengine_snapshot_helper_bound_or_alias',
    'preengine_snapshot_unapproved_helper_source', 'preengine_snapshot_node_projection_unknown',
    'preengine_snapshot_node_projection_changed', 'preengine_snapshot_node_authority_unknown',
    'preengine_snapshot_physical_file', 'preengine_snapshot_ledger_bound',
    'preengine_snapshot_row_bound_or_incomplete', 'preengine_snapshot_row_object',
    'preengine_snapshot_ledger_changed', 'preengine_snapshot_helper_source_drift',
    'preengine_snapshot_query_identity', 'preengine_snapshot_root',
    'preengine_snapshot_task_projection_unknown', 'preengine_snapshot_task_id',
    'preengine_snapshot_database_changed'))
CHILD_STAGES = frozenset(('QUERY_SOURCE','SANDBOX_INSTALL','SQLITE_OPEN','SQLITE_READONLY_QUERY'))
CHILD_CODES = frozenset(('snapshot_query_source_bound','snapshot_query_physical_file',
    'snapshot_query_database_unknown','snapshot_query_WAL_index_unknown',
    'snapshot_query_database_changed','snapshot_query_root','snapshot_query_compiled_source_identity',
    'snapshot_linux_x86_64_required','SQLITE_ERROR','SQLITE_INTERNAL','SQLITE_PERM','SQLITE_BUSY',
    'SQLITE_LOCKED','SQLITE_NOMEM','SQLITE_READONLY','SQLITE_INTERRUPT','SQLITE_IOERR',
    'SQLITE_CORRUPT','SQLITE_FULL','SQLITE_CANTOPEN','SQLITE_PROTOCOL','SQLITE_SCHEMA',
    'SQLITE_MISUSE','SQLITE_NOTADB','SQLITE_OTHER','FILE_ABSENT','ACCESS_DENIED',
    'SECCOMP_INSTALL_REFUSED','OS_UNPROVEN','QUERY_UNMAPPED'))
class RoutedFailure(ValueError):
    def __init__(self, stage, predicate, process=None):
        super().__init__('bounded_Hub_original_reader_failure_v2')
        self.stage=stage;self.predicate=predicate;self.process=process

def classify(error):
    code=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if isinstance(code,str) and code in READ_CODES:return code
    if isinstance(error,BlockingIOError):return 'LOCK_BUSY'
    if isinstance(error,FileNotFoundError):return 'FILE_ABSENT'
    if isinstance(error,PermissionError):return 'ACCESS_DENIED'
    if isinstance(error,json.JSONDecodeError):return 'JSON_INVALID'
    if isinstance(error,OSError):return 'OS_UNPROVEN'
    return 'READER_UNMAPPED'

'''
reader=reader.replace('def helper_bytes(path):',addition+'def helper_bytes(path):')
oldblock="""    except subprocess.SubprocessError as error:
        raise ValueError('preengine_snapshot_bounded_query_unknown') from error
    if result.returncode!=0 or result.stderr or len(result.stdout)>4096:
        raise ValueError('preengine_snapshot_bounded_query_unknown')
    value=json.loads(result.stdout)
"""
newblock="""    except subprocess.TimeoutExpired as error:
        raise RoutedFailure('QUERY_PROCESS','QUERY_TIMEOUT',dict(returncode=None,timeout=True,
            stderr_present=None,stdout_bounded=False,child_failure=None)) from error
    except (subprocess.SubprocessError, OSError) as error:
        raise RoutedFailure('QUERY_PROCESS','QUERY_LAUNCH_UNPROVEN') from error
    process=dict(returncode=result.returncode if type(result.returncode) is int else None,
        timeout=False,stderr_present=bool(result.stderr),stdout_bounded=len(result.stdout)<=4096,
        child_failure=None)
    if len(result.stdout)>4096:
        raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_BOUND',process)
    try:value=json.loads(result.stdout)
    except (ValueError,TypeError):
        raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_INVALID',process)
    if result.returncode!=0 or result.stderr:
        if (type(value) is dict and set(value)=={'schema','stage','predicate','exception_class','raw_error_exported'}
            and value.get('schema')=='bounded_Hub_query_failure_v2'
            and type(value.get('stage')) is str and value.get('stage') in CHILD_STAGES
            and type(value.get('predicate')) is str and value.get('predicate') in CHILD_CODES
            and type(value.get('exception_class')) is str and value.get('exception_class') in {'SQLITE','ValueError','OSError'}
            and value.get('raw_error_exported') is False):process['child_failure']=value
        raise RoutedFailure('QUERY_PROCESS','QUERY_NONZERO' if result.returncode!=0
            else 'QUERY_STDERR_PRESENT',process)
    if type(value) is not dict:raise RoutedFailure('QUERY_PROCESS','QUERY_REPLY_INVALID',process)
"""
assert oldblock in reader;reader=reader.replace(oldblock,newblock)
reader=reader.replace("        fcntl.flock(handle.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)","        try:fcntl.flock(handle.fileno(),fcntl.LOCK_SH|fcntl.LOCK_NB)\n        except OSError as error:raise RoutedFailure('PROJECTION_LOCK',classify(error)) from error")
reader=reader.replace("            for row in rows(path):", "            try:original_rows=rows(path)\n            except (ValueError,OSError,TypeError) as error:\n                raise RoutedFailure('LEGACY_LEDGER' if path==root/'02_tasks/tasks.jsonl' else 'CANONICAL_LEDGER',classify(error)) from error\n            for row in original_rows:")
reader=reader.replace('import stat\n','import stat\nimport time\nimport os\n')
reader=reader.replace("'preengine_snapshot_database_changed'))", "'preengine_snapshot_database_changed','STREAM_HISTORY_SCAN_BOUND',\n    'STREAM_CURRENT_STATE_BOUND','STREAM_SCAN_TIME_BOUND'))")
fold=(R/'metadata/d-hub-commitment-cut-r2/stream-fold-source.txt').read_text()
reader=reader.replace('def task_snapshot(root, *, include_legacy=False):',fold+'\ndef task_snapshot(root, *, include_legacy=False):')
begin=reader.index('        states={}\n        for path in paths:')
end=reader.index("        if value['source_files']",begin)
reader=reader[:begin]+'''        states={};state_sizes={}
        for path in paths:
            try:fold_current_stream(path,states,state_sizes)
            except (ValueError,OSError,TypeError) as error:
                raise RoutedFailure('LEGACY_LEDGER' if path==root/'02_tasks/tasks.jsonl'
                    else 'CANONICAL_LEDGER',classify(error)) from error
'''+reader[end:]
reader=reader.replace("    lock=regular(directory/'v8_canonical_core.project.lock')\n    database=regular(directory/'v8_canonical_core.sqlite3')", "    try:lock=regular(directory/'v8_canonical_core.project.lock')\n    except (ValueError,OSError) as error:raise RoutedFailure('PROJECTION_LOCK_SOURCE',classify(error)) from error\n    try:database=regular(directory/'v8_canonical_core.sqlite3')\n    except (ValueError,OSError) as error:raise RoutedFailure('SQLITE_SOURCE',classify(error)) from error")
reader=reader.replace("            raise ValueError('preengine_snapshot_task_projection_unknown')", "            raise RoutedFailure('TASK_PROJECTION','preengine_snapshot_task_projection_unknown')")
rpath=out/'deterministic_preengine_snapshot_diagnostic_v2.py';rpath.write_text(reader)
collector=(old/'collect_D_Hub_commitment_cut_r1.py').read_text()
collector=collector.replace('def collect(generation, worker_source_sha256, retained_task_ids=()):','''STAGE = 'COLLECTOR_SOURCE'
DIAGNOSTIC_READER_SHA = 'READER_PIN_VALUE'
DIAGNOSTIC_PINS = {
    'deterministic_preengine_snapshot_diagnostic_v2.py': DIAGNOSTIC_READER_SHA,
    'deterministic_snapshot_query_diagnostic_v2.py':'QUERY_PIN_VALUE',
    'deterministic_snapshot_sandbox.py':PINS['deterministic_snapshot_sandbox.py'],
}
ORIGINAL_MODULE = None

def collect(generation, worker_source_sha256, retained_task_ids=()):
    global STAGE, ORIGINAL_MODULE''').replace('READER_PIN_VALUE',sha(rpath.read_bytes())).replace('QUERY_PIN_VALUE',sha(qpath.read_bytes()))
collector=collector.replace("    sources = {name:","    STAGE='INSTALLED_ORIGINAL_SOURCE'\n    sources = {name:")
oldcompile="""    module = types.ModuleType('_fixed_original_D_Hub_snapshot')
    module.__file__ = str(RUNTIME/READER)
    exec(compile(sources[READER], module.__file__, 'exec'), vars(module))"""
newcompile="""    stage_dir=Path(__file__).absolute().parent
    STAGE='DIAGNOSTIC_SOURCE'
    diagnostic_sources={name:regular(stage_dir/name,524288) for name in DIAGNOSTIC_PINS}
    cut.need(all(hashlib.sha256(raw).hexdigest()==DIAGNOSTIC_PINS[name]
        for name,raw in diagnostic_sources.items()),'DIAGNOSTIC_SOURCE_CHANGED')
    module = types.ModuleType('_fixed_diagnostic_D_Hub_snapshot_v2')
    ORIGINAL_MODULE=module
    module.__file__ = str(stage_dir/'deterministic_preengine_snapshot_diagnostic_v2.py')
    exec(compile(diagnostic_sources[Path(module.__file__).name], module.__file__, 'exec'), vars(module))"""
assert oldcompile in collector;collector=collector.replace(oldcompile,newcompile)
collector=collector.replace("    lock_path = ROOT", "    STAGE='CLAIM_LOCK_SOURCE'\n    lock_path = ROOT")
collector=collector.replace("        fcntl.flock(handle.fileno(),", "        STAGE='CLAIM_LOCK'\n        fcntl.flock(handle.fileno(),")
collector=collector.replace("        states = module.task_snapshot", "        STAGE='TASK_SNAPSHOT'\n        states = module.task_snapshot")
collector=collector.replace("        node = module.node_snapshot", "        STAGE='NODE_PROJECTION'\n        node = module.node_snapshot")
collector=collector.replace("        result = cut.project", "        STAGE='COMMITMENT_PROJECT'\n        result = cut.project")
collector=collector.replace("        cut.need(module.task_snapshot", "        STAGE='TERMINAL_SNAPSHOT'\n        cut.need(module.task_snapshot")
collector=collector.replace("        cut.need(all(regular(RUNTIME", "        STAGE='TERMINAL_SOURCE'\n        cut.need(all(regular(stage_dir/name,524288)==raw for name,raw in diagnostic_sources.items()),'DIAGNOSTIC_SOURCE_CHANGED')\n        cut.need(all(regular(RUNTIME")
collector=collector.replace("        result['projection_source_sha256']", "        result['diagnostic_source_files_sha256']=dict(DIAGNOSTIC_PINS)\n        result['projection_source_sha256']")
collector=collector.replace('reader_source_sha256=READER_SHA,','reader_source_sha256=DIAGNOSTIC_READER_SHA,')
collector=collector.replace("        result['original_task_claim_lock_held']", "        result['task_read_route']='COMPLETE_EOF_STREAMED_LATEST_STATE_FOLD_V2'\n        result['task_read_bounds']=dict(history_bytes_per_ledger=module.MAX_HISTORY_SCAN_BYTES,\n            retained_current_state_bytes=module.MAX_CURRENT_STATE_BYTES,\n            row_bytes=module.MAX_ROW_BYTES,rows_per_ledger=module.MAX_ROWS,\n            scan_seconds_per_ledger=module.MAX_LEDGER_SCAN_SECONDS,\n            terminal_complete_rescan=True,legacy_then_canonical=True)\n        result['original_task_claim_lock_held']")
collector=collector.replace("        payload = cut.encoded", "        STAGE='REPLY_ENCODING'\n        payload = cut.encoded")
collector=collector.replace("        terminal = datetime.now", "        STAGE='TERMINAL_CLOCK'\n        terminal = datetime.now")
start=collector.index('    except (ValueError, OSError, KeyError, TypeError, ImportError, AttributeError) as error:')
end=collector.index("    sys.stdout.buffer.write(result", start)
oldexcept=collector[start:end]
allowed=oldexcept[oldexcept.index('        allowed ='):oldexcept.index('        print(json.dumps')]
newexcept='''    except (ValueError, OSError, KeyError, TypeError, ImportError, AttributeError) as error:
        code = error.args[0] if type(error) is ValueError and len(error.args) == 1 else None
'''+allowed+'''        allowed.add('DIAGNOSTIC_SOURCE_CHANGED')
        if not isinstance(code,str):code=None
        process=None;stage=STAGE
        if ORIGINAL_MODULE is not None and isinstance(error,getattr(ORIGINAL_MODULE,'RoutedFailure',())):
            stage=error.stage;code=error.predicate;process=error.process
        elif ORIGINAL_MODULE is not None and hasattr(ORIGINAL_MODULE,'classify') and code not in allowed:
            code=ORIGINAL_MODULE.classify(error)
        elif isinstance(error,BlockingIOError):code='LOCK_BUSY'
        elif isinstance(error,FileNotFoundError):code='FILE_ABSENT'
        elif isinstance(error,PermissionError):code='ACCESS_DENIED'
        elif isinstance(error,OSError):code='OS_UNPROVEN'
        if code not in allowed and (ORIGINAL_MODULE is None or code not in
            ORIGINAL_MODULE.READ_CODES | {'LOCK_BUSY','FILE_ABSENT','ACCESS_DENIED','JSON_INVALID',
                'OS_UNPROVEN','READER_UNMAPPED','QUERY_TIMEOUT','QUERY_LAUNCH_UNPROVEN',
                'QUERY_REPLY_BOUND','QUERY_REPLY_INVALID','QUERY_NONZERO','QUERY_STDERR_PRESENT'}):code='READER_UNMAPPED'
        reply=dict(schema=cut.SCHEMA,status='UNKNOWN_NO_WRITE_NO_RETRY',predicate=code,
            diagnostic_schema='bounded_Hub_commitment_first_failure_v2',stage=stage,
            first_failure_preserved=True,query_process=process,
            source_dependencies_sha256=dict(PINS),diagnostic_sources_sha256=dict(DIAGNOSTIC_PINS),
            external_pending_growth_bytes=None,external_pending_peak_bytes=None,
            full_external_pending_coverage=False,arbitrary_error_text_exported=False,
            admission_issued=False,execution_eligible=False,automatic_retry=False)
        sys.stdout.buffer.write(cut.encoded(reply)+b'\\n')
        return 2
'''
collector=collector[:start]+newexcept+collector[end:]
(out/'collect_D_Hub_commitment_cut_r2.py').write_text(collector)
for p in sorted(out.glob('*.py')):
 compile(p.read_bytes(),str(p),'exec');print(p.name,len(p.read_bytes()),sha(p.read_bytes()))
