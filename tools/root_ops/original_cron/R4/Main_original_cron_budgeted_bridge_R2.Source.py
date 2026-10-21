"""Fixed protected wrapper for the single original cron/R4 business entry.

No scheduler, caller command, phase wait, grant writer or retry implementation.
The original entry owns admission, one-task ingestion and canonical status.
Unknown output preserves streams/intent and blocks later child calls.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import resource
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT=Path('/opt/quant-fabric')
PYTHON_REL='06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
PYTHON_SHA='c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
RUNBASE='11_packages/research_supply/run-source-51788370f91bd93a8aa464787e331574fe01937cf34bd19588adc999b933906d'
PROFILE_SHA='728f40156de256464fc389fe731d2b9b16a78757ab2d1b040806e28d98be1200'
BOOTSTRAP_SHA='ddcc171f35c53513182e6dd0693204af29cafefbb32ec0b5ff6d2bd73c0fad17'


def _r9_need(ok, code):
    if not ok:
        raise ValueError('fixed_r9_tick:' + code)


def _r9_bounded_child(proc, deadline):
    """Bound both pipes of this newly owned, unreaped Popen/session only.

    Never poll/reap while pipes are open: the leader PID remains allocated,
    including as a zombie, so its verified session/group cannot be a reused PID.
    An overflow probe retains at most cap bytes and reads at most one extra byte.
    """
    import selectors, signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    pid=proc.pid
    _r9_need(type(pid) is int and pid>0 and proc.returncode is None and
             os.getpgid(pid)==pid and os.getsid(pid)==pid,'NEW_CHILD_SESSION_REQUIRED')
    owned_session=(pid,pid)
    selector=selectors.DefaultSelector();buffers={'stdout':bytearray(),'stderr':bytearray()}
    caps={'stdout':32768,'stderr':16384};reason=None;killed=False
    try:
        for name in ('stdout','stderr'):
            stream=getattr(proc,name)
            _r9_need(stream is not None,'NEW_CHILD_PIPE_REQUIRED')
            os.set_blocking(stream.fileno(),False)
            selector.register(stream,selectors.EVENT_READ,name)
        while selector.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0:
                reason='CHILD_WALL_LIMIT';break
            for entry,_ in selector.select(min(.25,remaining)):
                name=entry.data;left=caps[name]-len(buffers[name])
                try:chunk=os.read(entry.fd,min(4096,left+1))
                except BlockingIOError:continue
                if not chunk:
                    selector.unregister(entry.fileobj);entry.fileobj.close();continue
                buffers[name].extend(chunk[:left])
                if len(chunk)>left:
                    reason='CHILD_'+name.upper()+'_LIMIT';break
            if reason is not None:break
        if reason is None:
            while proc.returncode is None:
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    reason='CHILD_WALL_LIMIT';break
                try:proc.wait(timeout=min(.1,remaining))
                except subprocess.TimeoutExpired:pass
        if reason is not None:
            # No caller supplied PID, no service or old process lookup. Only this
            # function's un-reaped session leader may identify the kill group.
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:
                # Some Unix kernels hide a zombie leader from getpgid/getsid.
                # We have never reaped it while its pipes remain open; this
                # Popen still owns the allocated PID and initially verified group.
                current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass  # The owned group already ended.
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason or 'CHILD_RETURNED',
                    terminated_own_session=killed,owned_pid=pid)
    except Exception:
        reason='CHILD_CAPTURE_EXCEPTION_UNKNOWN'
        try:
            _r9_need(proc.pid==pid and proc.returncode is None,'OWN_CHILD_SESSION_CHANGED')
            try:current_session=(os.getpgid(pid),os.getsid(pid))
            except ProcessLookupError:current_session=owned_session
            _r9_need(current_session==owned_session,'OWN_CHILD_SESSION_CHANGED')
            try:os.killpg(pid,signal.SIGKILL);killed=True
            except ProcessLookupError:pass
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:reason='CHILD_KILL_NOT_REAPED_UNKNOWN'
        except Exception:reason='CHILD_IDENTITY_OR_KILL_UNKNOWN'
        return dict(stdout=bytes(buffers['stdout']),stderr=bytes(buffers['stderr']),
                    returncode=proc.returncode,status=reason,
                    terminated_own_session=killed,owned_pid=pid)
    finally:
        for entry in list(selector.get_map().values()):
            selector.unregister(entry.fileobj);entry.fileobj.close()
        selector.close()


def _r9_spawn_bounded(args, limits):
    """Custody from successful new Popen through every local exception/cleanup.

    The original durable intent is written before calling this function. There
    is no persistence or other fallible callback between spawn and this guard.
    """
    import signal
    _r9_need(signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'DEFAULT_CHILD_REAPER_REQUIRED')
    proc=None;owned_pid=None;deadline=time.monotonic()+90
    captured=dict(stdout=b'',stderr=b'',returncode=None,
                  status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,owned_pid=None)
    try:
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,preexec_fn=limits,start_new_session=True,
                              cwd=ROOT,env={'PATH':'/usr/bin:/bin','PYTHONNOUSERSITE':'1'})
        owned_pid=proc.pid;captured['owned_pid']=owned_pid
        captured=_r9_bounded_child(proc,deadline)
    except Exception:
        captured=dict(stdout=b'',stderr=b'',returncode=None,
                      status='CHILD_CUSTODY_EXCEPTION_UNKNOWN',terminated_own_session=False,
                      owned_pid=owned_pid)
    finally:
        if proc is not None:
            if proc.returncode is None and not (captured or {}).get('terminated_own_session'):
                try:
                    _r9_need(proc.pid==owned_pid and type(owned_pid) is int and owned_pid>0 and
                             signal.getsignal(signal.SIGCHLD)==signal.SIG_DFL,'OWN_CHILD_SESSION_CHANGED')
                    try:session=(os.getpgid(owned_pid),os.getsid(owned_pid))
                    except ProcessLookupError:session=(owned_pid,owned_pid)
                    _r9_need(session==(owned_pid,owned_pid),'OWN_CHILD_SESSION_CHANGED')
                    try:os.killpg(owned_pid,signal.SIGKILL);captured['terminated_own_session']=True
                    except ProcessLookupError:pass
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:captured['status']='CHILD_KILL_NOT_REAPED_UNKNOWN'
                    captured['returncode']=proc.returncode
                except Exception:captured['status']='CHILD_IDENTITY_OR_KILL_UNKNOWN'
            for stream in (proc.stdout,proc.stderr):
                if stream is not None and not stream.closed:stream.close()
    return captured


def protected_path(relative, directory=False):
    relative = Path(relative)
    _r9_need(not relative.is_absolute() and '..' not in relative.parts, 'FIXED_RELATIVE_PATH')
    path = ROOT/relative
    _r9_need(path.resolve(strict=True) == path, 'PHYSICAL_PATH')
    for item in (path, *path.parents):
        st = item.lstat()
        _r9_need(st.st_uid == 0 and not stat.S_ISLNK(st.st_mode) and not st.st_mode & 0o022,
                 'ROOT_PATH_PROTECTION')
        if item != path or directory:
            _r9_need(stat.S_ISDIR(st.st_mode), 'DIRECTORY_REQUIRED')
    return path


def read_whole(relative, cap, expected):
    path = protected_path(relative)
    fd = os.open(path, os.O_RDONLY|os.O_NOFOLLOW)
    shape = lambda s: (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    try:
        before = os.fstat(fd)
        _r9_need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and
                 0 < before.st_size <= cap, 'SOURCE_SHAPE')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(cap+1)
        _r9_need(len(raw) == before.st_size and shape(os.fstat(fd)) == shape(before) ==
                 shape(path.lstat()) and hashlib.sha256(raw).hexdigest() == expected, 'SOURCE_WHOLE')
        return raw
    finally:
        os.close(fd)


def limits():
    resource.setrlimit(resource.RLIMIT_AS,(704643072,704643072))
    resource.setrlimit(resource.RLIMIT_CPU,(60,60))
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})


def persist(event, name, raw):
    protected_path(str(event.relative_to(ROOT)), directory=True)
    fd = os.open(event/name, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        _r9_need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1 and
                 stat.S_IMODE(st.st_mode) == 0o600, 'PRIVATE_FILE_PROTECTION')
        with os.fdopen(fd,'wb',closefd=False) as stream:
            stream.write(raw); stream.flush(); os.fsync(fd)
    finally:
        os.close(fd)
    fd = os.open(event,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)
    return {'path':str((event/name).relative_to(ROOT)),'bytes':len(raw),
            'sha256':hashlib.sha256(raw).hexdigest()}


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()

WRAPPER_REL = '04_reports/r19-original-cron-budgeted-bridge-r4/Main_original_cron_budgeted_bridge_R2.py'
PRIVATE_REL = '04_reports/r19-original-cron-budgeted-bridge-r4/private-attempts'
BUDGET_REL = 'MAIN_K_PUBLISHED_RECOVERY_FINITE_MEASUREMENT_BUDGET_R3.json'
BUDGET_SHA = '5c52bf51c71da6787454da860b8b1f20cc7d1f059dfaede133f0d6f934a2c0f9'
ENTRY_REL = '04_reports/r19-owned-governed-thin-bridge-source-r4/observer_owned_governed_entry.py'
ENTRY_SHA = '131c75b8b7acbd44c932b29ed08efaa0cb05893214fb5e192ea4efe614fe5580'
OWNER_REL = '04_reports/r19-owned-governed-thin-bridge-source-r4/RUN-owner-scope.json'
OWNER_SHA = 'c52b6961981f3add134236f5f0feaaf2aab94a5c011c5e168d8b17ebd75fac4e'
SOURCE_REFS = {
    'issuer_entry': {'path':RUNBASE+'/runtime/research_deterministic_grant.py',
        'sha256':'cde44f264dedf57605fb36b083b98636e4ee3feed09b9677ec585653b53cff2f'},
    'run_profile': {'path':RUNBASE+'/profile.json','sha256':PROFILE_SHA},
    'observer_candidate_bridge': {'path':ENTRY_REL,'sha256':ENTRY_SHA},
    'Native_Source': {'path':'04_reports/r19-native10-k-published-recovery-forward-Source-r3/publication.json',
        'sha256':'374d1432c1ba16fd08956b03d24c6637dbc79d3eb62c36c9d615ce837db8656d'},
    'main_API': {'path':'06_services/cloud-hub-api/main.py',
        'sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'},
}


def fixed_argv():
    return [str(ROOT/PYTHON_REL),'-I','-B','-S',
        str(ROOT/RUNBASE/'runtime/research_run_bootstrap.py'),'--root',str(ROOT),
        '--profile',str(ROOT/RUNBASE/'profile.json'),'--profile-sha256',PROFILE_SHA,
        '--owner-scope',str(ROOT/OWNER_REL),'--owner-scope-sha256',OWNER_SHA,
        '--entry',str(ROOT/ENTRY_REL),'--entry-sha256',ENTRY_SHA]


def validate_budget(value):
    _r9_need(value['schema']=='Main_k_published_recovery_finite_measurement_budget_v1' and
        value['status']=='MEASURED_FINITE_BOUNDS_NOT_RUNTIME_ACCEPTANCE' and
        value['source_refs']==SOURCE_REFS and
        value['Root_child']=={'AS_bytes':704643072,'CPU_seconds':60,'concurrency':1,
            'conservative_full_tree_bytes':1073741824,'stderr_max_bytes':16384,
            'stdout_max_bytes':32768,'wall_seconds':90} and
        value['Root_preflight']=={'RAM_after_full_tree_min_fraction':0.25,
            'available_inodes_min':256,'disk_free_min_bytes':138412032,'fresh_IMDS':True} and
        value['canonical_query']=={'AS_bytes':268435456,'CPU_seconds':2,
            'complete_two_EOF_required':True,'original_BPF_unchanged':True,'wall_seconds':10} and
        value['limits']=={'actual_execution_ceiling':3,'cumulative_reserved_executions':6,
            'epoch_window_seconds':1800,'new_cpu_seconds':540,'new_executions':3,
            'new_output_bytes':402653184,'new_persistent_bytes':805306368,'new_wall_seconds':900,
            'old_actual_worker_seconds':None,'old_reserved_executions':3,
            'old_reserved_worker_seconds':900,'paid_API_calls':0,'parallel':1} and
        value['no_refund'] is True and value['old_unknown_not_refunded'] is True and
        value['original_T_run_deadlines_fees_unchanged'] is True and
        value['worker']['per_leaf_ram_cap_bytes']==2147483648 and
        value['worker']['per_leaf_temporary_cap_bytes']==536870912 and
        value['worker']['bound_runtime']=='77710446d5e44de69aab8a02d17e999c' and
        value['measurement_sourcecheck']['entry_sha256']==ENTRY_SHA and
        value['measurement_sourcecheck']['Root_result']['status']==
            'SOURCECHECK_RETURNED_QUALIFIED_NOT_RUNTIME_GO', 'EXACT_MAIN_BUSINESS_BUDGET')


def preflight():
    _r9_need(os.geteuid()==0 and sys.version_info[:3]==(3,11,15),'ROOT_NATIVE_31115')
    _r9_need(Path(__file__)==ROOT/WRAPPER_REL,'FIXED_WRAPPER_PATH')
    protected_path(WRAPPER_REL)
    budget=json.loads(read_whole(BUDGET_REL,16384,BUDGET_SHA));validate_budget(budget)
    read_whole(PYTHON_REL,67108864,PYTHON_SHA)
    read_whole(RUNBASE+'/runtime/research_run_bootstrap.py',65536,BOOTSTRAP_SHA)
    for name,ref in SOURCE_REFS.items():
        cap={'issuer_entry':131072,'run_profile':131072,'observer_candidate_bridge':65536,
             'Native_Source':16384,'main_API':524288}[name]
        read_whole(ref['path'],cap,ref['sha256'])
    owner=json.loads(read_whole(OWNER_REL,16384,OWNER_SHA))
    _r9_need(owner=={'schema_version':'research_consumer_owner_scope_v1',
        'entrypoints':{'/opt/quant-fabric/'+ENTRY_REL:ENTRY_SHA},
        'import_modules':{'main':{'path':'/opt/quant-fabric/06_services/cloud-hub-api/main.py',
            'sha256':SOURCE_REFS['main_API']['sha256']}}},'EXACT_NARROW_OWNER')
    from urllib.request import build_opener,ProxyHandler
    opener=build_opener(ProxyHandler({}));metadata={}
    for field in ('instance-id','region-id','eipv4'):
        with opener.open('http://100.100.100.200/latest/meta-data/'+field,timeout=2)as response:
            raw=response.read(257)
        _r9_need(0<len(raw)<=256,'IMDS_BOUND');metadata[field]=raw.decode('ascii').strip()
    _r9_need(metadata=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr',
        'region-id':'cn-hongkong','eipv4':'47.239.19.85'},'FIXED_CURRENT_HOST')
    disk=os.statvfs(ROOT)
    _r9_need(disk.f_bavail*disk.f_frsize>=138412032 and disk.f_favail>=256,'DISK_INODE_HEADROOM')
    memory={}
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.split(':')[0]in{'MemTotal','MemAvailable'}:
            memory[line.split(':')[0]]=int(line.split()[1])*1024
    _r9_need(memory['MemAvailable']-1073741824>=memory['MemTotal']//4,'HEADROOM_25_PERCENT')
    _r9_need(hasattr(os,'sched_getaffinity')and os.sched_getaffinity(0),'LINUX_AFFINITY_REQUIRED')
    return {'metadata':metadata,'disk_free_bytes':disk.f_bavail*disk.f_frsize,
            'available_inodes':disk.f_favail,'memory':memory}


def read_record(relative):
    path=protected_path(relative)
    before=path.lstat();shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    _r9_need(stat.S_ISREG(before.st_mode)and before.st_nlink==1 and before.st_size<=16384,
             'PRIVATE_RECORD_SHAPE')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        _r9_need(shape(os.fstat(fd))==shape(before),'PRIVATE_RECORD_CHANGED')
        with os.fdopen(fd,'rb',closefd=False)as stream:raw=stream.read(16385)
        _r9_need(len(raw)==before.st_size and shape(os.fstat(fd))==shape(before)==shape(path.lstat()),
                 'PRIVATE_RECORD_CHANGED')
    finally:os.close(fd)
    value=json.loads(raw);_r9_need(type(value)is dict,'PRIVATE_RECORD_OBJECT')
    return value,hashlib.sha256(raw).hexdigest()


def write_head(base,value,previous_sha):
    target=base/'HEAD.json'
    if previous_sha is None:
        _r9_need(not target.exists(),'HEAD_CHANGED');persist(base,'HEAD.json',encoded(value));return
    _,current=read_record(str(target.relative_to(ROOT)))
    _r9_need(current==previous_sha,'HEAD_CHANGED')
    name='.HEAD-'+str(os.getpid())+'.tmp'
    persist(base,name,encoded(value));os.replace(base/name,target)
    fd=os.open(base,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)


def original_result(raw):
    value=json.loads(raw);_r9_need(type(value)is dict,'ORIGINAL_RESULT_OBJECT')
    status=value.get('status')
    waits={'WAIT_ACTIVE_HOT_LANE','WAIT_FINAL_ORIGINAL_WORKER_RESOURCE_GATE',
           'STATUS_FIRST_NO_CURRENT_ADMISSIBLE_TASK'}
    if status in waits:
        _r9_need(set(value)=={'status','task_write'}and value['task_write']is False,'KNOWN_WAIT_SHAPE')
    elif status=='WAIT_CURRENT_QUALIFIED_SCOPE_OR_POLICY':
        _r9_need(set(value)=={'status','reason','task_write'}and value['task_write']is False and
                 type(value['reason'])is str and len(value['reason'])<=256,'KNOWN_SCOPE_WAIT_SHAPE')
    elif status=='STATUS_FIRST_ALREADY_PRESENT':
        _r9_need(set(value)=={'status','task_write','task_id','research_consumed'}and
            value['task_write']is False and value['research_consumed']is False,'KNOWN_PRESENT_SHAPE')
    elif status=='ORIGINAL_CANONICAL_TASK_INGESTED_NOT_CLAIMED_OR_CONSUMED':
        _r9_need(set(value)=={'status','task_write','task_id','research_consumed','evidence_path',
            'canonical_transaction'}and value['task_write']is True and
            value['research_consumed']is False and type(value['canonical_transaction'])is dict and
            type(value['evidence_path'])is str,'KNOWN_ORIGINAL_COMMIT_SHAPE')
    else:_r9_need(False,'UNKNOWN_ORIGINAL_STATUS')
    if 'task_id'in value:
        _r9_need(type(value['task_id'])is str and 0<len(value['task_id'])<=180,'ORIGINAL_TASK_ID_BOUND')
    return value


def read_dynamic_object(relative, cap):
    path=protected_path(relative)
    before=path.lstat();shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    _r9_need(stat.S_ISREG(before.st_mode)and before.st_nlink==1 and 0<before.st_size<=cap,
             'READINESS_OBJECT_SHAPE')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        _r9_need(shape(os.fstat(fd))==shape(before),'READINESS_OBJECT_CHANGED')
        with os.fdopen(fd,'rb',closefd=False)as stream:raw=stream.read(cap+1)
        _r9_need(len(raw)==before.st_size and shape(os.fstat(fd))==shape(before)==shape(path.lstat()),
                 'READINESS_OBJECT_CHANGED')
    finally:os.close(fd)
    def unique(items):
        value={}
        for key,item in items:
            _r9_need(key not in value,'READINESS_DUPLICATE_JSON');value[key]=item
        return value
    value=json.loads(raw,object_pairs_hook=unique,
        parse_constant=lambda _:(_r9_need(False,'READINESS_NONFINITE_JSON')))
    _r9_need(type(value)is dict,'READINESS_JSON_OBJECT')
    return value,hashlib.sha256(raw).hexdigest()


def readiness_ref(row, kind):
    _r9_need(type(row)is dict and type(row.get('path'))is str and
        type(row.get('sha256'))is str and len(row['sha256'])==64 and
        all(c in'0123456789abcdef'for c in row['sha256']),'READINESS_REF_SHAPE')
    _r9_need(row['path']==Path(row['path']).as_posix(),'READINESS_REF_CANONICAL')
    parts=Path(row['path']).parts
    _r9_need(len(parts)==(4 if kind=='policy'else 6) and
        parts[:2]==('11_packages','research_supply') and
        parts[2].startswith('economic-loop-c01-finite-det-') and len(parts[2])<=180 and
        all(c in'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_'for c in parts[2]),
        'READINESS_REF_LOCATION')
    _r9_need((kind=='policy'and parts[3]=='policy.json')or
             (kind=='program'and parts[3:]==('requests','001','active-program.json')),
             'READINESS_REF_LOCATION')
    return {'path':row['path'],'sha256':row['sha256']}


def current_registry_readiness():
    """Conservative no-child readiness hint; never an authority/consumer proof."""
    registry,first=read_dynamic_object('09_configs/research_programs_v1.json',16777216)
    pointer=registry.get('development_supply');programs=registry.get('programs')
    _r9_need(registry.get('schema_version')=='governed_research_program_registry_v1'and
             type(pointer)is dict and type(pointer.get('enabled'))is bool and
             type(programs)is list and all(type(row)is dict and type(row.get('enabled'))is bool
             for row in programs),'READINESS_REGISTRY_SHAPE')
    if pointer['enabled']is False:
        return {'ready':False,'status':'WAIT_CURRENT_SUPPLY_DISABLED_NO_CHILD'}
    policy_ref=readiness_ref(pointer,'policy')
    policy,policy_sha=read_dynamic_object(policy_ref['path'],131072)
    _r9_need(policy_sha==policy_ref['sha256'],'READINESS_POLICY_WHOLE')
    _r9_need(type(policy)is dict and policy.get('schema_version')=='deterministic_research_allocation_v1'
        and type(policy.get('epoch'))is int and 1<=policy['epoch']<=3,'READINESS_POLICY_SHAPE')
    active=[row for row in programs if row['enabled']is True]
    if not active:
        return {'ready':False,'status':'WAIT_CURRENT_PROGRAM_NOT_MATERIALIZED_NO_CHILD'}
    _r9_need(len(active)==1,'READINESS_AMBIGUOUS_ACTIVE_PROGRAM')
    program_ref=readiness_ref(active[0],'program')
    program,program_sha=read_dynamic_object(program_ref['path'],1048576)
    _r9_need(program_sha==program_ref['sha256'],'READINESS_PROGRAM_WHOLE')
    _r9_need(type(program)is dict and program.get('schema_version')=='governed_research_program_v1'
        and type(program.get('program_id'))is str and bool(program['program_id']) and
        type(program.get('deterministic_grant'))is dict,'READINESS_PROGRAM_SHAPE')
    binding=readiness_ref(program['deterministic_grant'],'policy')
    if binding!=policy_ref:
        return {'ready':False,'status':'WAIT_CURRENT_POLICY_PROGRAM_UNBOUND_NO_CHILD'}
    _r9_need(program_ref['path']==str(Path(policy_ref['path']).parent/'requests/001/active-program.json'),
             'READINESS_CURRENT_PROGRAM_LOCATION')
    _,last=read_dynamic_object('09_configs/research_programs_v1.json',16777216)
    _r9_need(first==last,'READINESS_REGISTRY_CHANGED')
    return {'ready':True,'status':'CURRENT_PROGRAM_HINT_ONLY_ORIGINAL_R4_RECHECK_REQUIRED',
            'registry_sha256':first,'policy':policy_ref,'program':program_ref}


def main():
    _r9_need(sys.argv[1:]in([],['--status']),'NO_CALLER_BUSINESS_ARGS')
    _r9_need(os.geteuid()==0,'ROOT_ONLY')
    parent=ROOT/Path(PRIVATE_REL).parent
    protected_path(str(parent.relative_to(ROOT)),directory=True)
    base=ROOT/PRIVATE_REL
    if not base.exists():base.mkdir(mode=0o700)
    protected_path(PRIVATE_REL,directory=True)
    fd=os.open(base/'wrapper.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        _r9_need(stat.S_ISREG(info.st_mode)and info.st_uid==0 and info.st_nlink==1 and
                 not info.st_mode&0o022,'PRIVATE_LOCK_PROTECTION')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({'status':'WAIT_EXISTING_WRAPPER_NO_CHILD'}));return 0
        head=None;head_sha=None
        if (base/'HEAD.json').exists():head,head_sha=read_record(PRIVATE_REL+'/HEAD.json')
        if sys.argv[1:]==['--status']:
            print(json.dumps({'status':'STATUS_ONLY_NO_CHILD','head':head},sort_keys=True));return 0
        if head is not None:
            _r9_need(head.get('budget_sha256')==BUDGET_SHA and type(head.get('attempt'))is int and
                     1<=head['attempt']<99999999,'HEAD_SCOPE')
            if head.get('outcome')!='ORIGINAL_KNOWN_RETURNED':
                print(json.dumps({'status':'HOLD_UNRESOLVED_PRIOR_STATUS_FIRST_NO_CHILD',
                    'attempt':head['attempt'],'task_write':None,'retry':False},sort_keys=True));return 2
        resources=preflight()
        try:readiness=current_registry_readiness()
        except (OSError,ValueError,TypeError,KeyError) as error:
            print(json.dumps({'status':'HOLD_READINESS_UNKNOWN_NO_CHILD',
                'error_class':type(error).__name__,'task_write':False},sort_keys=True));return 2
        if not readiness['ready']:
            print(json.dumps(dict(readiness,task_write=False),sort_keys=True));return 0
        attempt=1 if head is None else head['attempt']+1
        event=base/('attempt-'+str(attempt).zfill(8));event.mkdir(mode=0o700)
        item={'attempt':attempt,'outcome':'STARTED_NOT_RECONCILED','budget_sha256':BUDGET_SHA,
              'at':datetime.now(timezone.utc).isoformat(),'event':str(event.relative_to(ROOT))}
        persist(event,'INTENT.json',encoded(dict(item,argv=fixed_argv(),resources=resources,
            prior_head_sha256=head_sha,one_owned_child=True,readiness_hint=readiness)))
        write_head(base,item,head_sha)
        _,started_sha=read_record(PRIVATE_REL+'/HEAD.json')
        captured={'stdout':b'','stderr':b'','returncode':None,'owned_pid':None,
                  'status':'UNKNOWN_BEFORE_RETURN','terminated_own_session':False}
        try:captured=_r9_spawn_bounded(fixed_argv(),limits)
        except BaseException as error:captured['status']='PARENT_EXCEPTION_UNKNOWN_'+type(error).__name__
        refs={}
        for name,cap in(('stdout',32768),('stderr',16384)):
            raw=captured[name];_r9_need(type(raw)is bytes and len(raw)<=cap,'PRIVATE_CAPTURE_BOUND')
            refs[name]=persist(event,name+'.private',raw)
        value=None
        if captured['status']=='CHILD_RETURNED'and captured['returncode']==0:
            try:value=original_result(captured['stdout'])
            except (ValueError,TypeError):pass
        outcome='ORIGINAL_KNOWN_RETURNED'if value is not None else'HOLD_UNKNOWN_STATUS_FIRST'
        result=dict(item,outcome=outcome,capture_status=captured['status'],
            returncode=captured['returncode'],owned_pid=captured['owned_pid'],
            terminated_own_session=captured['terminated_own_session'],private_streams=refs,
            original_status=value['status']if value else None,
            task_write=value['task_write']if value else None,research_consumed=False if value else None,
            retry=False)
        persist(event,'RESULT.json',encoded(result))
        write_head(base,result,started_sha)
        print(json.dumps({k:result[k]for k in('attempt','outcome','original_status','task_write',
             'research_consumed','returncode','retry')},sort_keys=True))
        return 0 if value is not None else 2
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)


if __name__=='__main__':raise SystemExit(main())
