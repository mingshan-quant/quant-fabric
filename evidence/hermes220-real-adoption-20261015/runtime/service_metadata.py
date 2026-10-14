"""Main readonly unit/fragment fingerprint, excluding environment values and argv."""
import json
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

HERE=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261014/hermes022-official-compatibility-r1/newcutoverprep/repair-r4')
SYSTEMCTL='/usr/bin/systemctl'

def collect(control):
    SERVICE,identity,need=control.SERVICE,control.identity,control.need
    properties=('Id','FragmentPath','DropInPaths','User','WorkingDirectory','Restart','RestartUSec',
                'TimeoutStopUSec','KillMode','KillSignal','MemoryAccounting','MemoryLimit','TasksMax')
    run=subprocess.run([SYSTEMCTL,'show',SERVICE,'--no-pager','--property='+','.join(properties)],
                       stdin=subprocess.DEVNULL,capture_output=True,timeout=4,
                       env={'PATH':'/usr/bin:/bin','LC_ALL':'C'})
    need(run.returncode==0 and len(run.stdout)+len(run.stderr)<=8192,'bounded_readonly_service_properties_required')
    rows=run.stdout.decode().splitlines()
    values=dict(row.split('=',1) for row in rows)
    need(len(values)==len(rows) and set(values)==set(properties) and values['Id']==SERVICE,
         'exact_service_metadata_property_binding')
    paths=[values['FragmentPath'],*values['DropInPaths'].split()]
    files={}
    for path in paths:
        need(path.startswith('/') and '..' not in Path(path).parts,'plain_unit_file_path_required')
        files[path]=identity(Path(path),bound=16384)
        need(files[path].get('exists') and 'target' not in files[path],'plain_unit_fragment_required')
    return {'unit':values,'unit_files':files,'argv_and_environment_values_exported':False,
            'read_only':True,'current_snapshot_not_prior_contract_signature':True}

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
        stage='collect-service'
        encoded=json.dumps(collect(control))
        if len(encoded.encode())>16384:raise ValueError('readonly_service_stdout_bound')
        print(encoded,flush=True)
        return 0
    except BaseException as error:return _cli_failure(error,stage)

if __name__=='__main__':raise SystemExit(main())
