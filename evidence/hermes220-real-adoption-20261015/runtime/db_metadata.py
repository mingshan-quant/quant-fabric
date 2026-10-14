"""Main readonly current-WAL metadata only. No SessionDB, checkpoint or payload scan."""
import hashlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path
import sqlite3
import stat
import sys
import time
from datetime import datetime, timezone

DB=Path('/opt/quant-fabric/09_configs/hermes/state.db')
HERE=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep/repair-r4')

def collect(path=DB,seconds=2):
    start=time.monotonic();deadline=start+seconds
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1:raise ValueError('plain_existing_live_DB_required')
    output={'utc':datetime.now(timezone.utc).isoformat(),'path':str(path),'WAL_aware':True,'query_only':True,
            'DB_identity':[before.st_dev,before.st_ino],'payload_rows_exported':False}
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)
    def remaining():
        if time.monotonic()>=deadline:raise TimeoutError('readonly_DB_whole_deadline')
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA busy_timeout=1000')
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),500)
        db.execute('BEGIN')
        output['schema_versions']=[r[0] for r in db.execute('SELECT version FROM schema_version LIMIT 2')]
        output['journal_mode']=db.execute('PRAGMA journal_mode').fetchone()[0]
        rows=db.execute("SELECT key,value FROM state_meta WHERE key IN ('fts_storage_version','fts_stale','fts_cjk_stale','fts_rebuild_deferral') LIMIT 8").fetchall()
        output['fts_meta']={k:{'type':type(v).__name__,'length':len(str(v)),
                                  'sha256':hashlib.sha256(str(v).encode()).hexdigest()} for k,v in rows}
        output['leases']={}
        for table,index in [('session_turn_leases','idx_session_turn_leases_expires'),('compression_locks','idx_compression_locks_expires')]:
            remaining()
            rows=db.execute('SELECT holder,acquired_at,expires_at FROM '+table+' INDEXED BY '+index+' ORDER BY expires_at LIMIT 65').fetchall()
            projected=[]
            for holder,acquired,expires in rows[:64]:
                if not all(isinstance(x,(int,float)) and math.isfinite(x) for x in (acquired,expires)):
                    raise ValueError('lease_timestamp_not_finite')
                row={'holder_sha256':hashlib.sha256(str(holder).encode()).hexdigest(),
                     'acquired_at':acquired,'expires_at':expires}
                hint=re.match(r'^pid=(\d+)(?::pidns=(\d+))?(?=:|$)',str(holder))
                if hint:
                    row['pid_hint']=int(hint[1])
                    row['pid_namespace_hint']=int(hint[2]) if hint[2] is not None else None
                projected.append(row)
            output['leases'][table]={'complete':len(rows)<65,'rows':projected,'TTL_is_not_release_proof':True}
        remaining()
        db.rollback()
    finally:db.close()
    after=path.lstat()
    if (after.st_dev,after.st_ino)!=(before.st_dev,before.st_ino):raise ValueError('live_DB_identity_changed')
    remaining()
    output.update(elapsed_seconds=time.monotonic()-start,current_compatibility_only_not_drain_proof=True,
                  checkpoint_integrity_reconcile_or_cleanup=False,production_acceptance_signed=False)
    return output

# Fixed-file loading is deliberate: -I -S does not expose the script directory.
CONTROL_SHA = 'ab4cc81be5d743c223dceb324728d26cb67e975aad4ad8a81042e46c9c31905f'
CLI_UID = 0
CLI_PLATFORM = 'linux'

def _load_control():
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError('required_isolated_I_S_B')
    if sys.platform != CLI_PLATFORM or os.getuid() != CLI_UID or Path(__file__).resolve().parent != HERE:
        raise ValueError('exact_Main_staged_linux_root_required')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in HERE.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = child
            item = os.fstat(fd)
            if item.st_uid not in (0, CLI_UID) or item.st_mode & 0o022:
                raise ValueError('unsafe_pinned_module_directory')
        signature = lambda s: (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        try: pre = os.stat('control_support.py', dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            if exc.errno != 2: raise
            raise ModuleNotFoundError('pinned module unavailable', name='control_support') from exc
        if not (stat.S_ISREG(pre.st_mode) and pre.st_nlink == 1 and pre.st_uid == CLI_UID
                and not pre.st_mode & 0o022 and pre.st_size <= 65536):
            raise ValueError('pinned_control_owned_regular_bound_required')
        try: node = os.open('control_support.py', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError as exc:
            if exc.errno != 2: raise
            raise ModuleNotFoundError('pinned module unavailable', name='control_support') from exc
        try:
            before = os.fstat(node)
            if not (stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_uid == CLI_UID
                    and not before.st_mode & 0o022 and before.st_size <= 65536):
                raise ValueError('pinned_control_owned_regular_bound_required')
            if signature(before) != signature(pre):
                raise ValueError('pinned_control_identity_changed')
            raw = os.read(node, 65537)
            if (len(raw) != before.st_size or signature(os.fstat(node)) != signature(before) or
                signature(os.stat('control_support.py', dir_fd=fd, follow_symlinks=False)) != signature(before)):
                raise ValueError('pinned_control_identity_changed')
        finally: os.close(node)
    finally: os.close(fd)
    if hashlib.sha256(raw).hexdigest() != CONTROL_SHA:
        raise ValueError('pinned_control_SHA_changed')
    name = '_hermes220_cutover_control_r3'
    spec = importlib.util.spec_from_file_location(name, HERE / 'control_support.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try: exec(compile(raw, str(HERE / 'control_support.py'), 'exec'), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None); raise
    if module.HERE != HERE:
        raise ValueError('pinned_control_HERE_mismatch')
    return module

def _cli_failure(error, stage):
    value = {'status':'FAILED_KEEP_STATE_NO_RETRY','stage':stage,
             'exception_class':type(error).__name__[:64],'finite_code':'operation_failed',
             'raw_traceback_exported':False,'production_acceptance_signed':False}
    codes = {'required_isolated_I_S_B','exact_Main_staged_linux_root_required','unsafe_pinned_module_directory',
             'pinned_control_owned_regular_bound_required','pinned_control_identity_changed',
             'pinned_control_SHA_changed','pinned_control_HERE_mismatch','unsupported_metadata_CLI_args',
             'readonly_DB_stdout_bound','readonly_service_stdout_bound',
             'bounded_readonly_service_properties_required','exact_service_metadata_property_binding',
             'plain_unit_file_path_required','plain_unit_fragment_required'}
    if isinstance(error, ValueError) and str(error) in codes: value['finite_code'] = str(error)
    if isinstance(error, ModuleNotFoundError):
        missing = error.name
        value['missing_module'] = missing if isinstance(missing,str) and len(missing)<=128 and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*',missing) else 'UNVERIFIABLE_NAME'
    for key in ('errno','sqlite_errorcode'):
        item = getattr(error,key,None)
        if type(item) is int: value[key] = item
    frames=[]; trace=error.__traceback__; traversed=0
    while trace is not None and traversed<64:
        filename=Path(trace.tb_frame.f_code.co_filename).name
        if filename in {'db_metadata.py','service_metadata.py','control_support.py','cgroup_v1.py'}:
            frames.append({'file':filename,'line':trace.tb_lineno})
        trace=trace.tb_next; traversed+=1
    value['source_frames']=frames[-4:]
    print(json.dumps(value),flush=True)
    return 2

def main():
    stage='load-control'
    try:
        if len(sys.argv)!=1:raise ValueError('unsupported_metadata_CLI_args')
        control=_load_control()
        stage='collect-db'
        with control.directory(DB.parent):pass
        result=collect()
        encoded=json.dumps(result)
        if len(encoded.encode())>16384:raise ValueError('readonly_DB_stdout_bound')
        print(encoded,flush=True)
        return 0
    except BaseException as error:return _cli_failure(error,stage)

if __name__=='__main__':raise SystemExit(main())
