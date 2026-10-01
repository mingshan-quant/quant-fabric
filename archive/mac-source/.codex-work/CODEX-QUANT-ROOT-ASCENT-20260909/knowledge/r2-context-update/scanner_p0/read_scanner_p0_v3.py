#!/usr/bin/env python3
"""Revision 3: observe numeric binary ownership; never execute untrusted binary.

Main runs only after its recorded final-SSH cutoff + 15 minutes and 17:25 UTC.
Output is JSON on stdout; this script creates no files or persistent services.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import sqlite3
import stat
import subprocess
import time
import urllib.request

ROOT = Path('/opt/quant-fabric')
HOME = ROOT / '09_configs/hermes'
INSTALL_LINK = ROOT / '06_services/hermes/hermes-agent'
SESSION = '20260909_205429_a32ebe'
CALL_IDS = (92113, 92120)
START = datetime(2026, 9, 9, 12, 55, tzinfo=timezone.utc)
END = datetime(2026, 9, 9, 12, 58, tzinfo=timezone.utc)
NOT_BEFORE = datetime(2026, 9, 9, 17, 25, tzinfo=timezone.utc)
MAX_TAIL = 4 * 1024 * 1024
MAX_ROWS = 10000
MAX_LINE = 65536
MAX_OUTPUT = 65536
AUDIT_ROOTS = (HOME/'logs', HOME/'tirith', Path('/root/.local/share/tirith'),
               Path('/root/.local/state/tirith'), Path('/root/.config/tirith'), Path('/root/.tirith'))
BINARY_ROOTS = (HOME/'bin', Path('/usr/local/bin'), Path('/usr/bin'), Path('/root/.local/bin'))
ACTION_VALUES = {'allow', 'warn', 'block', 'deny', 'denied', 'error'}
STATUS_VALUES = {'ok', 'success', 'failed', 'error', 'blocked', 'denied', 'allow', 'warn',
                 'block', 'analysis_incomplete', 'parse_error', 'timeout', 'complete', 'incomplete'}
REQUIRE_CODES = frozenset({
    'AUDIT_CHANGED_DURING_READ', 'BINARY_CHANGED_DURING_PROBE', 'CALL_PARENT_NOT_FOUND',
    'CALL_SIZE_BOUND', 'COMMAND_SIZE_BOUND', 'CUTOFF_DATE_REQUIRES_MAIN_REVIEW',
    'DUPLICATE_JSON_KEY', 'EXACT_CALL_ROWS_NOT_FOUND', 'FILE_CHANGED_DURING_HASH',
    'FILE_GREW_DURING_HASH', 'FILE_HASH_SIZE_BOUND', 'FILE_TRUNCATED_DURING_HASH',
    'HASH_ARGUMENT_INVALID', 'HOST_IDENTITY_MISMATCH', 'INPUT_COUNT_BOUND',
    'INSTALL_TARGET_CHANGED', 'INVALID_TIMESTAMP', 'METADATA_ARGV_ONLY',
    'METADATA_OPERATION_ONLY', 'NOT_EXACT_TERMINAL_CALL', 'NOT_ROOT_OWNED_REGULAR_FILE',
    'NO_EXACT_COMMAND_HASHES_NO_AUDIT_READ', 'PATH_OUTSIDE_ALLOWLIST',
    'QUIET_WINDOW_NOT_FINISHED', 'STATE_DB_CHANGED_NO_FINGERPRINT_PROOF',
    'TIMESTAMP_TIMEZONE_REQUIRED', 'UNTRUSTED_BINARY_METADATA',
    'WAL_APPEARED_NO_FINGERPRINT_PROOF', 'WRONG_HOST_OR_USER', 'NOT_REGULAR_BINARY_FILE',
})
STAGES = frozenset({'entry', 'arguments', 'quiet_window', 'host_identity',
                   'binary_preimage', 'metadata_version_provenance', 'metadata_help',
                   'metadata_check_help', 'binary_readback', 'install_path',
                   'wrapper_tirith_hash', 'wrapper_approval_hash', 'existing_calls',
                   'audit_read', 'output'})
STAGE = 'entry'


class ProbeFailure(ValueError):
    def __init__(self, reason):
        self.code = reason if isinstance(reason,str) and reason in REQUIRE_CODES else None
        super().__init__('collector requirement failed')


def set_stage(value):
    global STAGE
    STAGE = value if isinstance(value,str) and value in STAGES else 'entry'


def diagnostic_code(exc):
    return exc.code if isinstance(exc,ProbeFailure) and exc.code in REQUIRE_CODES else None


def failure_record(exc):
    safe_types = {'ProbeFailure','ValueError','TypeError','OSError','FileNotFoundError',
                  'PermissionError','TimeoutExpired','JSONDecodeError','OperationalError',
                  'RuntimeError','OverflowError','UnicodeError'}
    name = type(exc).__name__
    return {'status':'SCANNER_P0_READ_ABORTED','collector_revision':3,
            'error_type':name if name in safe_types else 'Exception',
            'diagnostic_code':diagnostic_code(exc),
            'stage':STAGE if STAGE in STAGES else 'entry', 'raw_error_withheld':True,
            'subject_failure_established':False,
            'denied_commands_executed_or_resubmitted':False}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ProbeFailure(reason)


def strict_json(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, 'DUPLICATE_JSON_KEY')
            value[key] = item
        return value
    def constant(_value):
        raise ValueError('NONFINITE_JSON')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def iso_time(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, timezone.utc)
    require(isinstance(value, str) and len(value) <= 40, 'INVALID_TIMESTAMP')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(parsed.tzinfo is not None, 'TIMESTAMP_TIMEZONE_REQUIRED')
    return parsed.astimezone(timezone.utc)


def gate(cutoff, now):
    cutoff = iso_time(cutoff)
    require(cutoff.date() == NOT_BEFORE.date(), 'CUTOFF_DATE_REQUIRES_MAIN_REVIEW')
    require(now >= max(NOT_BEFORE, cutoff + timedelta(minutes=15)), 'QUIET_WINDOW_NOT_FINISHED')


def host_identity():
    require(socket.gethostname() == 'cloud-hub-01' and os.getuid() == 0, 'WRONG_HOST_OR_USER')
    expected = {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, wanted in expected.items():
        with opener.open('http://100.100.100.200/latest/meta-data/'+name, timeout=2) as response:
            require(response.read(256).decode().strip() == wanted, 'HOST_IDENTITY_MISMATCH')
    return expected


def plain_file(path, roots, executable=False):
    path = Path(path).absolute()
    resolved = path.resolve(strict=True)
    require(any(resolved.is_relative_to(root.resolve()) for root in roots), 'PATH_OUTSIDE_ALLOWLIST')
    fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    info = os.fstat(fd)
    try:
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0, 'NOT_ROOT_OWNED_REGULAR_FILE')
        if executable:
            require(resolved.name == 'tirith' and info.st_mode & 0o111 and not info.st_mode & 0o022,
                    'UNTRUSTED_BINARY_METADATA')
        return fd, resolved, info
    except BaseException:
        os.close(fd)
        raise


def file_hash(path, roots, executable=False):
    fd, resolved, before = plain_file(path, roots, executable)
    with os.fdopen(fd, 'rb') as stream:
        require(before.st_size <= 64 * 1024 * 1024, 'FILE_HASH_SIZE_BOUND')
        digest = hashlib.sha256()
        remaining = before.st_size
        while remaining:
            chunk = stream.read(min(65536,remaining))
            require(chunk, 'FILE_TRUNCATED_DURING_HASH')
            digest.update(chunk)
            remaining -= len(chunk)
        require(not stream.read(1), 'FILE_GREW_DURING_HASH')
        after = os.fstat(stream.fileno())
    require((before.st_size,before.st_mtime_ns,before.st_ino) ==
            (after.st_size,after.st_mtime_ns,after.st_ino), 'FILE_CHANGED_DURING_HASH')
    return {'path':str(resolved), 'sha256':digest.hexdigest(), 'bytes':before.st_size,
            'uid':before.st_uid, 'mode':oct(stat.S_IMODE(before.st_mode))}


def metadata_argv(binary, operation):
    options = {'version_provenance': ['version','--provenance'],
               'help': ['--help'], 'check_help': ['check','--help']}
    require(operation in options, 'METADATA_OPERATION_ONLY')
    return [str(binary), *options[operation]]


def binary_observation(path):
    # Reading this one allowlisted binary does not grant execution trust.
    resolved = Path(path).absolute().resolve(strict=True)
    require(any(resolved.is_relative_to(root.resolve()) for root in BINARY_ROOTS),
            'PATH_OUTSIDE_ALLOWLIST')
    fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode), 'NOT_REGULAR_BINARY_FILE')
        require(before.st_size <= 64 * 1024 * 1024, 'FILE_HASH_SIZE_BOUND')
        digest = hashlib.sha256()
        remaining = before.st_size
        while remaining:
            chunk = stream.read(min(65536, remaining))
            require(chunk, 'FILE_TRUNCATED_DURING_HASH')
            digest.update(chunk)
            remaining -= len(chunk)
        require(not stream.read(1), 'FILE_GREW_DURING_HASH')
        after = os.fstat(stream.fileno())
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns',
              'st_uid', 'st_gid', 'st_mode')
    require(tuple(getattr(before, k) for k in fields) ==
            tuple(getattr(after, k) for k in fields), 'FILE_CHANGED_DURING_HASH')
    reasons = []
    if before.st_uid != 0:
        reasons.append('NOT_ROOT_OWNED')
    if before.st_mode & 0o022:
        reasons.append('GROUP_OR_WORLD_WRITABLE')
    if not before.st_mode & 0o111:
        reasons.append('NOT_EXECUTABLE')
    if resolved.name != 'tirith':
        reasons.append('UNEXPECTED_BASENAME')
    return {'path':str(resolved), 'sha256':digest.hexdigest(), 'bytes':before.st_size,
            'uid':before.st_uid, 'gid':before.st_gid,
            'mode':oct(stat.S_IMODE(before.st_mode)),
            'ownership_classification':'ROOT_OWNED' if before.st_uid == 0 else 'NON_ROOT_OWNED',
            'metadata_execution_allowed':not reasons, 'metadata_skip_reasons':reasons}


def binary_metadata(binary):
    if not binary['metadata_execution_allowed']:
        return {'status':'SKIP_METADATA_EXECUTION',
                'reasons':binary['metadata_skip_reasons'], 'probes':[]}
    probes = []
    for op in ('version_provenance', 'help', 'check_help'):
        set_stage('binary_preimage')
        # Preserve the original root-owner/mode gate immediately before each probe.
        trusted = file_hash(binary['path'], BINARY_ROOTS, True)
        require(all(binary[k] == v for k, v in trusted.items()), 'BINARY_CHANGED_DURING_PROBE')
        require(binary_observation(binary['path']) == binary, 'BINARY_CHANGED_DURING_PROBE')
        set_stage('metadata_' + op)
        probes.append(summarize_metadata(op, metadata_process(metadata_argv(binary['path'], op))))
    return {'status':'METADATA_ONLY_PROBES_COMPLETED', 'reasons':[], 'probes':probes}


def metadata_process(argv):
    # No command operand, shell, credentials, native Hermes import or auto-install.
    require(argv[1:] in (['version','--provenance'], ['--help'], ['check','--help']),
            'METADATA_ARGV_ONLY')
    env = {'PATH':'/usr/bin:/bin', 'HOME':'/root', 'LANG':'C', 'LC_ALL':'C', 'NO_COLOR':'1'}
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, cwd='/', env=env, start_new_session=True)
    result = {'stdout':bytearray(), 'stderr':bytearray()}
    deadline = time.monotonic()+3
    limit = None
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ, 'stdout')
        selector.register(process.stderr, selectors.EVENT_READ, 'stderr')
        try:
            while selector.get_map():
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    limit = 'TIMEOUT'; break
                for key, _ in selector.select(min(remaining, 0.1)):
                    chunk = os.read(key.fileobj.fileno(), 8192)
                    if not chunk:
                        selector.unregister(key.fileobj); continue
                    if len(result[key.data])+len(chunk) > MAX_OUTPUT:
                        limit = 'OUTPUT_BOUND'; break
                    result[key.data].extend(chunk)
                if limit:
                    break
        finally:
            if not limit:
                try:
                    process.wait(timeout=max(0.1,deadline-time.monotonic()))
                except subprocess.TimeoutExpired:
                    limit = 'TIMEOUT'
            if limit:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait(timeout=2)
            process.stdout.close(); process.stderr.close()
    return {k:bytes(v) for k,v in result.items()} | {'returncode':process.returncode,'limit':limit}


def summarize_metadata(operation, result):
    stdout, stderr = result['stdout'], result['stderr']
    text = stdout.decode('utf-8','replace')
    err = stderr.decode('utf-8','replace').lower()
    versions = sorted(set(re.findall(r'(?m)^\s*(?:tirith\s+)?v?(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)\s*$',text)))[:3]
    flags = [flag for flag in ('--json','--non-interactive','--shell','--provenance','--help','--version')
             if re.search(r'(?<![\w-])'+re.escape(flag)+r'(?![\w-])', text)]
    category = 'EMPTY' if not stderr else 'UNCLASSIFIED_STDERR'
    if any(phrase in err for phrase in ('unexpected argument','unrecognized option','unknown argument','invalid value')):
        category = 'CLI_ARGUMENT_ERROR_TEXT'
    return {'operation':operation, 'returncode':result['returncode'], 'limit':result['limit'],
            'version_tokens':versions, 'recognized_help_flags':flags,
            'mentions_posix':bool(re.search(r'\bposix\b',text)),
            'mentions_provenance':bool(re.search(r'(?i)\bprovenance\b',text)),
            'stderr_category':category, 'stdout_bytes':len(stdout), 'stderr_bytes':len(stderr),
            'stdout_sha256':sha(stdout), 'stderr_sha256':sha(stderr)}


def fingerprint_call(call):
    function = call.get('function', {})
    args = function.get('arguments', {})
    if isinstance(args, str):
        require(len(args) <= MAX_LINE, 'CALL_SIZE_BOUND')
        args = strict_json(args)
    require(function.get('name') == 'terminal' and isinstance(args, dict), 'NOT_EXACT_TERMINAL_CALL')
    command = args.get('command')
    require(isinstance(command, str) and len(command.encode()) <= MAX_LINE, 'COMMAND_SIZE_BOUND')
    return sha(command.encode('utf-8'))


def existing_call_fingerprints():
    path = HOME/'state.db'
    if Path(str(path)+'-wal').exists() and Path(str(path)+'-wal').stat().st_size:
        return {'status':'UNKNOWN_WAL_PRESENT_NO_IMMUTABLE_READ', 'calls':[]}
    fd, resolved, before = plain_file(path, (HOME,))
    os.close(fd)
    deadline = time.monotonic()+3
    connection = sqlite3.connect(resolved.as_uri()+'?mode=ro&immutable=1', uri=True, timeout=1)
    connection.row_factory = sqlite3.Row
    connection.set_progress_handler(lambda:int(time.monotonic()>deadline), 1000)
    try:
        columns = {row['name'] for row in connection.execute('PRAGMA table_info(messages)')}
        timestamp_column = next((name for name in ('timestamp','created_at') if name in columns),None)
        time_select = ','+timestamp_column+' AS event_time' if timestamp_column else ',NULL AS event_time'
        rows = list(connection.execute('SELECT id,tool_call_id,tool_name'+time_select+' FROM messages '
                    'WHERE session_id=? AND role=\'tool\' AND id IN (?,?)', (SESSION,*CALL_IDS)))
        require({r['id'] for r in rows} == set(CALL_IDS), 'EXACT_CALL_ROWS_NOT_FOUND')
        matches = {}
        for row in connection.execute('SELECT id,tool_calls FROM messages WHERE session_id=? '
                'AND role=\'assistant\' AND id<? AND tool_calls IS NOT NULL '
                'AND length(tool_calls)<=65536 ORDER BY id DESC LIMIT 64', (SESSION,max(CALL_IDS))):
            for call in strict_json(row['tool_calls']):
                if isinstance(call,dict):
                    matches[call.get('id')] = (row['id'],call)
        output = []
        for row in rows:
            require(row['tool_name'] == 'terminal' and row['tool_call_id'] in matches, 'CALL_PARENT_NOT_FOUND')
            parent, call = matches[row['tool_call_id']]
            try:
                stamp = iso_time(row['event_time'])
            except (ValueError,TypeError,OverflowError,OSError):
                stamp = None
            output.append({'result_message_id':row['id'], 'call_message_id':parent,
                           'result_timestamp':stamp.isoformat() if stamp else None,
                           'result_within_requested_window':START <= stamp < END if stamp else None,
                           'command_sha256':fingerprint_call(call)})
    finally:
        connection.close()
    after = resolved.stat()
    require((before.st_size,before.st_mtime_ns,before.st_ino) ==
            (after.st_size,after.st_mtime_ns,after.st_ino), 'STATE_DB_CHANGED_NO_FINGERPRINT_PROOF')
    require(not Path(str(path)+'-wal').exists() or not Path(str(path)+'-wal').stat().st_size,
            'WAL_APPEARED_NO_FINGERPRINT_PROOF')
    return {'status':'EXACT_EXISTING_CALLS_HASHED_NOT_REPLAYED', 'calls':output}


def event_projection(row, wanted):
    if not isinstance(row,dict):
        return None
    stamp = next((row[k] for k in ('timestamp','time','ts','created_at') if k in row), None)
    try:
        stamp = iso_time(stamp)
    except (ValueError,TypeError,OverflowError,OSError):
        return None
    if not START <= stamp < END:
        return None
    fingerprint = row.get('command_sha256',row.get('command_hash'))
    if isinstance(fingerprint,str) and fingerprint.startswith('sha256:'):
        fingerprint = fingerprint[7:]
    if not isinstance(fingerprint,str) or not re.fullmatch('[0-9a-f]{64}',fingerprint):
        command = row.get('command')
        if not isinstance(command,str) or len(command.encode()) > MAX_LINE:
            return None
        fingerprint = sha(command.encode())
    if fingerprint not in wanted:
        return None
    rule_ids = row.get('rule_ids',[])
    rule_ids = rule_ids if isinstance(rule_ids,list) else []
    findings = row.get('findings',[])
    if isinstance(findings,list):
        rule_ids = rule_ids + [r.get('rule_id') for r in findings[:50] if isinstance(r,dict)]
    if 'rule_id' in row:
        rule_ids = rule_ids + [row['rule_id']]
    clean_ids = sorted({r for r in rule_ids if isinstance(r,str) and
                        re.fullmatch('[a-z][a-z0-9_]{0,63}',r) and
                        not r.startswith(('sk_','api_key','access_token','refresh_token','client_secret'))})[:50]
    output = {'timestamp':stamp.isoformat(),'command_sha256':fingerprint,'rule_ids':clean_ids}
    for key, allowed in (('action',ACTION_VALUES),('status',STATUS_VALUES)):
        value = row.get(key)
        if isinstance(value,str) and value.lower() in allowed:
            output[key] = value.lower()
    return output


def audit_tail(path, wanted):
    require(wanted, 'NO_EXACT_COMMAND_HASHES_NO_AUDIT_READ')
    fd, resolved, before = plain_file(path, AUDIT_ROOTS)
    with os.fdopen(fd,'rb') as stream:
        offset = max(0,before.st_size-MAX_TAIL)
        stream.seek(offset)
        raw = stream.read(MAX_TAIL)
        after = os.fstat(stream.fileno())
    require((before.st_size,before.st_mtime_ns,before.st_ino) ==
            (after.st_size,after.st_mtime_ns,after.st_ino), 'AUDIT_CHANGED_DURING_READ')
    lines = raw.split(b'\n')
    if offset:
        lines = lines[1:]
    row_limit = len(lines) > MAX_ROWS
    lines = lines[-MAX_ROWS:]
    matched, malformed = [], 0
    for line in lines:
        if not line.strip():
            continue
        if len(line)>MAX_LINE:
            malformed += 1; continue
        try:
            row = strict_json(line)
        except (ValueError,UnicodeError,RecursionError):
            malformed += 1; continue
        projected = event_projection(row,wanted)
        if projected:
            matched.append(projected)
            if len(matched) == 100:
                break
    return {'path':str(resolved), 'bytes_read':len(raw), 'file_bytes':before.st_size,
            'tail_only':bool(offset), 'row_limit_hit':row_limit, 'rows_examined_max':len(lines),
            'malformed_or_oversize_rows':malformed, 'match_limit_hit':len(matched)==100,
            'events':matched, 'absence_is_not_proof':True,
            'coverage':'BOUNDED_JSONL_TOP_LEVEL_SCHEMA_ONLY'}


def main():
    set_stage('arguments')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--main-final-ssh-cutoff',required=True)
    parser.add_argument('--binary',type=Path,required=True)
    parser.add_argument('--audit-log',type=Path,action='append',default=[])
    parser.add_argument('--command-sha256',action='append',default=[])
    args = parser.parse_args()
    set_stage('quiet_window')
    gate(args.main_final_ssh_cutoff,datetime.now(timezone.utc))
    set_stage('arguments')
    require(len(args.audit_log)<=2 and len(args.command_sha256)<=2,'INPUT_COUNT_BOUND')
    require(all(re.fullmatch('[0-9a-f]{64}',v) for v in args.command_sha256),'HASH_ARGUMENT_INVALID')
    signal.alarm(40)
    set_stage('host_identity')
    identity = host_identity()
    set_stage('binary_preimage')
    binary = binary_observation(args.binary)
    metadata = binary_metadata(binary)
    set_stage('binary_readback')
    require(binary_observation(args.binary)==binary,'BINARY_CHANGED_DURING_PROBE')
    set_stage('install_path')
    install = INSTALL_LINK.resolve(strict=True)
    require(install.parent == ROOT/'06_services/hermes','INSTALL_TARGET_CHANGED')
    sources = []
    for relative, marker in (('tools/tirith_security.py','wrapper_tirith_hash'),
                             ('tools/approval.py','wrapper_approval_hash')):
        set_stage(marker)
        sources.append(file_hash(install/relative,(install,)))
    set_stage('existing_calls')
    try:
        calls = existing_call_fingerprints()
    except (ValueError,sqlite3.Error,OSError) as exc:
        calls = {'status':'UNKNOWN_CALL_READ_FAILED_OR_CHANGED', 'calls':[],
                 'diagnostic_code':diagnostic_code(exc)}
    wanted = {row['command_sha256'] for row in calls['calls']} | set(args.command_sha256)
    audits = []
    for path in args.audit_log:
        set_stage('audit_read')
        try:
            audits.append(audit_tail(path,wanted))
        except (ValueError,OSError) as exc:
            audits.append({'status':'UNKNOWN_AUDIT_UNAVAILABLE_OR_UNSAFE','events':[],
                           'diagnostic_code':diagnostic_code(exc)})
    set_stage('output')
    output = {'collector_revision':3,'observed_at_utc':datetime.now(timezone.utc).isoformat(),'host':identity,
              'main_supplied_final_ssh_cutoff':args.main_final_ssh_cutoff,
              'binary':binary,'binary_selection':'MAIN_EXPLICIT_PATH_NOT_GATEWAY_CACHE_ATTESTATION',
              'metadata_execution':{'status':metadata['status'],'reasons':metadata['reasons']},
              'metadata_probes':metadata['probes'],'installed_wrapper_sources':sources,
              'existing_call_fingerprints':calls,'main_supplied_hashes':args.command_sha256,
              'audit_window_utc':[START.isoformat(),END.isoformat()], 'audit':audits,
              'audit_path_not_supplied':not args.audit_log,
              'classification':'EVIDENCE_ONLY_NO_POLICY_VERDICT_OVERRIDE',
              'subject_failure_established':False,
              'denied_commands_executed_or_resubmitted':False,'check_command_operand_invocations':0,
              'auto_install_update_config_or_daemon_actions':0,'script_file_writes':0,
              'limitations':['Current numeric ownership or a collector abort does not establish historical scanner failure.',
                             'Untrusted binary bytes are hashed only; no version/help/check process is launched.',
                             'Current version/help do not prove the historical binary version.',
                             'A generic block or analysis_incomplete alone does not close P0.',
                             'No matching bounded audit row does not prove no event existed.',
                             'No raw stdout/stderr, other commands, message text or credentials are exported.']}
    print(json.dumps(output,sort_keys=True,indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps(failure_record(exc)))
        raise SystemExit(2)
