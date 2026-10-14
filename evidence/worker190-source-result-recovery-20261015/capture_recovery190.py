"""Original bounded canonical capture plus missing/empty-safe two-pin projection."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import types

CALLER = Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release190-source-carrier-r7-r6/main-transport-r1/caller-source190-actual-r1')
sys.path.insert(0, str(CALLER))
import support190 as s

PATHS = {r'C:\quant-fabric\freqtrade\freqtrade\.venv\Scripts\python.exe',
    r'C:\quant-fabric\freqtrade\freqtrade\freqtrade-stable\freqtrade\__init__.py'}
STATUSES = {'NOT_REQUESTED','OBSERVED_NOT_RUNTIME_ACCEPTANCE','UNKNOWN_RUNTIME_CHILD_STARTUP',
            'UNKNOWN_RUNTIME_CHILD_TIMEOUT','UNKNOWN_RUNTIME_CHILD_RESULT'}
CODES = {'aggregate_runtime_byte_bound','version_source_bound','version_literal_unknown',
    'ambiguous_runtime_version','native_source_reparse_rejected','native_source_hardlink_rejected',
    'native_source_byte_bound','native_source_open_changed','native_source_time_bound',
    'native_source_truncated','native_source_read_changed','UNCLASSIFIED_NO_ERROR_TEXT',
    'FILE_NOT_FOUND','ACCESS_DENIED','VERSION_PARSE_OR_LITERAL_UNPROVEN'}
CLASSES = {'ValueError','FileNotFoundError','PermissionError','OSError','SyntaxError',
           'TypeError','TimeoutError','KeyError','ZoneInfoNotFoundError'}

def runtime_projection(value):
    s.need(type(value) is dict and len(s.encode(value)) <= 8192, 'runtime_projection_bound')
    s.need(value.get('status') in STATUSES and type(value.get('records')) is list
           and len(value['records']) <= 2, 'runtime_projection_schema')
    out = {'status': value['status'], 'records': []}
    if 'child_reaped' in value:
        s.need(type(value['child_reaped']) is bool, 'child_reaped_boolean')
        out['child_reaped'] = value['child_reaped']
    seen = set()
    for row in value['records']:
        s.need(type(row) is dict and row.get('path') in PATHS and row['path'] not in seen, 'two_fixed_runtime_paths')
        seen.add(row['path']); entry = {'path': row['path']}
        if 'sha256' in row:
            s.need(type(row.get('bytes')) is int and 0 < row['bytes'] <= 33554432
                and type(row['sha256']) is str and re.fullmatch('[0-9a-f]{64}',row['sha256']), 'runtime_pin_type')
            s.need(row.get('source') == 'actual_native_read_only_bytes_not_runtime_execution', 'runtime_source_kind')
            entry.update(bytes=row['bytes'],sha256=row['sha256'],source=row['source'])
            if 'literal_versions' in row:
                versions = row['literal_versions']
                s.need(type(versions) is list and len(versions) <= 1 and all(type(v) is str and
                    re.fullmatch(r'[0-9]{4}[.][0-9]{1,2}[A-Za-z0-9.+-]{0,32}',v) for v in versions), 'version_literal_shape')
                entry['literal_versions'] = versions
        else:
            s.need(row.get('status') == 'UNKNOWN_NOT_INFERRED_FROM_FILENAME'
                and row.get('diagnostic_stage') in {'STAT','READ','PARSE_VERSION'}, 'runtime_unknown_schema')
            entry.update(status=row['status'], diagnostic_stage=row['diagnostic_stage'],
                diagnostic_code=row.get('diagnostic_code') if row.get('diagnostic_code') in CODES else 'UNMAPPED',
                exception_class=row.get('exception_class') if row.get('exception_class') in CLASSES else 'OTHER',
                error_text_exported=False)
        out['records'].append(entry)
    return out

def collector(base, output, progress):
    module = s.load(base/'reuse/collector180.py', s.SEEDS['reuse/collector180.py'])
    module.TASK, module.SOURCE, module.GENERATION = s.TASK,s.SOURCE,s.GENERATION
    module.IDENTITY = dict(s.IDENTITY, runtime_instance_id=s.GENERATION)
    module.INPUT_SHA = s.sha(s.read(base/'INPUT.json'))
    source = s.pinned(base/'reuse/collector180.py', s.SEEDS['reuse/collector180.py'])
    tree = ast.parse(source)
    original = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'collect')
    hits = 0
    for node in ast.walk(original):
        if isinstance(node, ast.Constant) and node.value == 'INPUT.NOT_ISSUED.json':
            node.value = 'INPUT.json'; hits += 1
    s.need(hits == 1, 'exact_original_expected_task_filename_anchor')
    # Only one path literal changes. Original intent/pins/SQL/limits/result/fence are retained.
    namespace = dict(module.__dict__)
    exec(compile(ast.Module(body=[original], type_ignores=[]),
        str(base/'reuse/collector180.py'), 'exec'), namespace)
    module.collect = namespace['collect']
    prior_read = module.read_plain
    def tracked_read(path, limit):
        if path == base/'INPUT.json': progress['stage'] = 'EXPECTED_TASK_INPUT'
        elif path == base/'ingest.intent.json': progress['stage'] = 'INGEST_INTENT'
        elif path == base/'ingest.result.json': progress['stage'] = 'INGEST_RETURN'
        return prior_read(path, limit)
    module.read_plain = tracked_read
    module.collect.__globals__['read_plain'] = tracked_read
    native_sqlite = module.sqlite3
    def readonly_connect(*args, **kwargs):
        progress['stage'] = 'DATABASE_READ'
        s.need(len(args) == 1 and type(args[0]) is str and args[0].endswith('?mode=ro')
            and kwargs.get('uri') is True and kwargs.get('timeout') == 2,
            'original_readonly_database_contract')
        return native_sqlite.connect(*args, **kwargs)
    module.collect.__globals__['sqlite3'] = types.SimpleNamespace(connect=readonly_connect)
    old_metadata = module.metadata_report
    old_project = module.project
    def metadata(report):
        out = old_metadata(report)
        if type(out) is not dict: return out
        if 'original_recovery_runtime' not in report:
            out['original_recovery_runtime_presence'] = 'MISSING_NOT_EMPTY'
        else:
            out['original_recovery_runtime_presence'] = 'PRESENT'
            out['original_recovery_runtime'] = runtime_projection(report['original_recovery_runtime'])
        if 'Host_binding' in report:
            out['Host_binding_presence'] = 'PRESENT_OPAQUE_NOT_HOST_GO'
            out['Host_binding_sha256'] = s.sha(s.encode(report['Host_binding']))
        return out
    module.metadata_report = metadata
    def project(body):
        value = old_project(body)
        from projection190 import project as source_project
        contract = json.loads(s.read(base/'PROJECTION_CONTRACT.json'))
        if 'details' not in body:
            value['details_presence'] = 'MISSING_NOT_EMPTY'
        else:
            value['details'] = source_project(body['details'],contract)
        for field in ('reason','pattern_name'):
            if field in value:
                value[field+'_sha256'] = s.sha(s.encode(value.pop(field)))
        return value
    module.project = project
    def evidence_reader(unused):
        raw = s.pinned(base/'reuse/report_reader.py',s.SEEDS['reuse/report_reader.py'])
        nodes = [n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name=='read_small_report']
        s.need(len(nodes)==1,'original_evidence_reader_function')
        namespace = dict(c=types.SimpleNamespace(need=s.need,sha=s.sha),os=os,stat=stat)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'<original187_read_small_report>','exec'),namespace)
        return namespace['read_small_report']
    module.load_evidence_reader = evidence_reader
    # Original UTF-8 bytes stay in a0600 private capture; public stdout is the bounded projection.
    selected = module.selected_rows
    private_files = []
    def selected_rows(*args):
        rows, coverage = selected(*args)
        db,deadline=args[0],args[4]
        import time
        preserved=[]
        for row in rows:
            s.need(time.monotonic()<deadline,'capture_raw_deadline')
            raw=db.execute('SELECT payload_json FROM outbox INDEXED BY sqlite_autoindex_outbox_2 '
                'WHERE commit_seq=? AND ordinal=?',(row['commit_seq'],row['ordinal'])).fetchone()[0]
            value=raw.encode('utf-8')
            s.need(len(value)==row['payload_utf8_bytes'] and s.sha(value)==row['payload_utf8_sha256'],
                   'original_payload_utf8_identity')
            name='canonical-'+str(row['commit_seq'])+'-'+str(row['ordinal'])+'.utf8'
            progress['stage'] = 'PRIVATE_UTF8_WRITE'
            s.exclusive(output/name,value)
            private_files.append(name)
            preserved.append(dict(path=name,bytes=len(value),sha256=s.sha(value)))
        private = s.encode(dict(task_id=s.TASK, coverage=coverage, rows=rows,
            original_payload_files=preserved, parsed_body_is_not_original_bytes=True,
            no_redispatch_authorized=True))
        s.need(len(private)<=12582912,'private_capture_bound')
        progress['stage'] = 'PRIVATE_INDEX_WRITE'
        s.exclusive(output/'CANONICAL_PRIVATE.json',private)
        private_files.append('CANONICAL_PRIVATE.json')
        return rows,coverage
    module.selected_rows = selected_rows
    # The compiled function retains its original namespace; bind only the original wrappers.
    module.collect.__globals__.update(selected_rows=selected_rows, project=project,
        metadata_report=metadata, load_evidence_reader=evidence_reader)
    original_collect = module.collect
    def collect(*args, **kwargs):
        value = original_collect(*args, **kwargs)
        value.update(explicit_filesystem_writes=True, collector_owned_filesystem_writes=True,
            filesystem_write_scope=dict(owner='collector', directory=str(output),
                actual_private_files=list(private_files), create_only=True, file_mode='0600',
                public_projection_file='CAPTURE_PUBLIC.json', public_projection_created=False),
            production_database_writes=False, production_database_write_count=0,
            private_body_exported=False)
        return value
    module.collect = collect
    return module

ROOT = Path(__file__).resolve().parent
HUB = CALLER/'capture-repair-r1'
CALLER_REVIEW_SHA = '765a0a5f166dee325f1b8b082b2c80ed7a3a781fd453619158bbc23afab29ba0'
BINDING_SHA = '51a528ae443b2762266c0f7bdd5d5410fc743054a24bbd1aea53c58ab6a165cb'
INTENT_SHA = '6900f48cb1fee0aee4a57c34a72480d827f97e5cce320ec9de7b4b38daa5850c'
FLOOR = 7903
FAIL_RETURN_SHA = '4a1af34998b34f5401cffa164b7d7c9dd9e925621ebec91214b0f22c6fe1f8ec'
FAIL_STDERR_SHA = '4cd81463bb9813cffd3265ec9a0aa5a2f61e451958dd5f933cda07c61de0f051'
REVIEWER = '01a12469-ab95-7950-b017-861ed7189976'
VERDICT = 'QUALIFIED_EXACT_WORKER190_READONLY_CAPTURE_RECOVERY_ONCE'
PROGRESS = {'stage': 'REVIEW_BINDING_PREOUTPUT'}

def old_private_stat(base):
    names = os.listdir(base)
    s.need(len(names) <= 512, 'old_capture_directory_bound')
    result = []
    for name in names:
        match = re.fullmatch(r'canonical-([0-9]{1,20})-([0-9]{1,20})[.]utf8', name)
        if name not in ('CANONICAL_PRIVATE.json', 'CAPTURE_PUBLIC.json') and match is None:
            continue
        obj = (base/name).lstat()
        row = dict(kind='PRIVATE_UTF8' if match else name, bytes=obj.st_size,
            regular=stat.S_ISREG(obj.st_mode), nlink=obj.st_nlink,
            body_read=False, overwritten=False)
        if match: row.update(commit_seq=int(match[1]), ordinal=int(match[2]))
        result.append(row)
    return dict(matched_artifacts=len(result), artifacts=result,
        absence_scope='ONLY_KNOWN_OLD_COLLECTOR_NAMES_NOT_GLOBAL', bodies_read=False,
        recovery_blocked_by_old_private=False, new_sink_is_disjoint=True)

def safe_error(exc, stage):
    name = type(exc).__name__
    allowed = {'ValueError','FileNotFoundError','PermissionError','OSError','TypeError',
        'KeyError','TimeoutError','Refusal','OperationalError','DatabaseError','JSONDecodeError'}
    text = str(exc).encode('utf-8', errors='replace')
    known = {'fixed_file_identity','exact180_ingest_intent','floor_must_equal_actual_intent',
        'result_intent_identity','UNKNOWN_requires_explicit_readonly_reconcile',
        'same_task_payload_conflict','registration_transaction_required','capture_deadline',
        'outbox_index_contract','page_budget_incomplete_not_absence','canonical_byte_budget'}
    code = str(exc) if type(exc).__name__ == 'Refusal' and str(exc) in known else 'UNMAPPED_HASH_ONLY'
    if name == 'FileNotFoundError' and stage in {'INGEST_INTENT','EXPECTED_TASK_INPUT','INGEST_RETURN'}:
        code = 'FIXED_CAPTURE_MATERIAL_ABSENT'
    return dict(schema='bounded_capture_recovery_error_v1', stage=stage,
        exception_class=name if name in allowed else 'OTHER', fixed_code=code,
        error_bytes=len(text), error_sha256=s.sha(text), raw_error_exported=False,
        public_body_exported=False, automatic_retry=False)

def reviewed(repair_sha):
    contract_raw = s.read(ROOT/'CONTRACT.json', 131072)
    contract = json.loads(contract_raw)
    review = json.loads(s.pinned(ROOT/'REVIEW.json', repair_sha, 1048576))
    s.need(review.get('verdict') == VERDICT and review.get('reviewer_thread_id') == REVIEWER
        and review.get('author_participation') is False and review.get('blocking_findings') == [],
        'independent_capture_recovery_review')
    s.need(review.get('contract_sha256') == s.sha(contract_raw)
        and review.get('task_id') == s.TASK and review.get('generation') == s.GENERATION
        and review.get('intent_sha256') == INTENT_SHA and review.get('floor_exclusive') == FLOOR
        and review.get('caller_review_sha256') == CALLER_REVIEW_SHA
        and review.get('failed_capture_return_sha256') == FAIL_RETURN_SHA,
        'exact_capture_recovery_review_binding')
    for row in contract['files']:
        s.pinned(ROOT/row['path'], row['sha256'], 524288)
        s.need(review.get('files',{}).get(row['path']) == row['sha256'], 'reviewed_capture_file')
    for field in ('dispatch_authorized','dryrun_authorized','ingest_authorized',
        'private_body_export_authorized','Provider_authorized','grant_authorized','automatic_retry'):
        s.need(review.get(field) is False, 'read_only_capture_not_task_recovery')
    s.pinned(CALLER/'BINDING.json', BINDING_SHA)
    s.reviewed(CALLER, CALLER_REVIEW_SHA)
    old = json.loads(s.pinned(CALLER/'runlogs/capture-1/RETURN.json', FAIL_RETURN_SHA))
    s.need(old['returncode'] == 1 and old['owned_child_exit_proven'] is True
        and old['state'] == 'UNKNOWN_RECONCILE_NO_RETRY' and old['stored_stdout_bytes'] == 0
        and old['stderr']['observed_bytes'] == 2793
        and old['stderr']['observed_sha256'] == FAIL_STDERR_SHA, 'original_failed_capture_preserved')
    return contract

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review-sha256', required=True)
    args = parser.parse_args()
    s.need(ROOT == HUB and CALLER == s.HUB and os.environ.get('QF_ROOT') in (None,'',str(s.ROOT)),
        'fixed_Main_capture_recovery_root')
    os.umask(0o077)
    reviewed(args.review_sha256)
    output = ROOT/'output-1'
    PROGRESS['stage'] = 'OWNED_OUTPUT_SLOT'
    output.mkdir(mode=0o700, exist_ok=False)
    s.exclusive(output/'CAPTURE_INTENT.json', s.encode(dict(state='ONE_READ_ONLY_CAPTURE_NO_RETRY',
        task_id=s.TASK, generation=s.GENERATION, intent_sha256=INTENT_SHA,
        floor_exclusive=FLOOR, old_capture_return_sha256=FAIL_RETURN_SHA,
        no_task_or_ingest_or_Provider=True)))
    progress = PROGRESS
    progress['stage'] = 'CAPTURE_SETUP'
    def timeout(unused_signal, unused_frame): raise TimeoutError('bounded_capture_deadline')
    signal.signal(signal.SIGALRM, timeout); signal.setitimer(signal.ITIMER_REAL, 20)
    try:
        previous = old_private_stat(CALLER)
        value = collector(CALLER, output, progress).collect(INTENT_SHA, FLOOR, False,
            root=s.ROOT, caller_dir=CALLER, reader_base=CALLER)
        progress['stage'] = 'PUBLIC_PROJECTION'
        value['schema'] = 'worker190_recovered_source_bounded_capture_v1'
        value['expected190_identity'] = value.pop('expected180_identity')
        value['old_private_artifact_stat_only'] = previous
        value['old_capture_failure_preserved'] = dict(return_sha256=FAIL_RETURN_SHA,
            stderr_bytes=2793, stderr_sha256=FAIL_STDERR_SHA, raw_stderr_available=False)
        value['filesystem_write_scope']['public_projection_created'] = True
        raw = s.encode(value); s.need(len(raw) <= 2097152, 'capture_output_bound')
        s.exclusive(output/'CAPTURE_PUBLIC.json', raw)
        s.exclusive(output/'CAPTURE_TERMINAL.json', s.encode(dict(state='READ_ONLY_CAPTURE_RETURNED',
            stdout_bytes=len(raw), stdout_sha256=s.sha(raw), private_body_exported=False,
            task_retry_or_new_ingest=False)))
        print(raw.decode(), end=''); return 0
    except Exception as exc:
        failure = safe_error(exc, progress['stage'])
        s.exclusive(output/'CAPTURE_ERROR.json', s.encode(failure))
        s.exclusive(output/'CAPTURE_TERMINAL.json', s.encode(dict(state='UNKNOWN_READ_ONLY_CAPTURE_NO_RETRY',
            error=failure, old_failure_preserved=True, private_body_exported=False)))
        print(s.encode(failure).decode(), end=''); return 2
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)

if __name__ == '__main__':
    try:
        status = main()
    except Exception as exc:
        # Refusal before an authorized output slot still emits only finite public diagnostics.
        print(s.encode(safe_error(exc, PROGRESS['stage'])).decode(), end='')
        status = 2
    raise SystemExit(status)

