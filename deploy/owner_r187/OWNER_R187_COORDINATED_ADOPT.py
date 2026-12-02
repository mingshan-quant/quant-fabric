"""One-time Owner invocation, not an autonomous Main activation command.

--precheck reads exactly the same Mini/Hub sources and originals without signing,
pausing, deployment or financial adoption. No args is the final Owner operation.
"""
from pathlib import Path
from contextlib import ExitStack, contextmanager
import fcntl,stat
from datetime import datetime,timedelta,timezone
import hashlib,json,os,re,select,shlex,subprocess,sys,time
SOURCES=Path(__file__).resolve().parent
OUT=Path('/Users/macmini/.local/state/quant-fabric/R51-20261029/working/owner-live-20261106/OWNER_DIRECT_P0_20261108/R106_BOOT_RECOVERY_READBACK')
PINS={'R187_MINI_OWNER_SWITCH_DRAFT.py': '6f3e337a055b0297d3754ab1826f3fd3b97fa3f145dfd7dceff14182182f8707', 'R187_ORIGINAL_FORWARD_RECEIPT_READ.py': 'da2e37ec80b02bebab02e354dfe5fdf583dbb65f2d55c8f197ab3d941a8bd7cf'}
HUB_DRIVER_SHA256='f2824659d5bb70b70dcada62227d97a4b6e84bd729d5e6293311d4f893cad634'
HUB_RESUME_DRIVER_SHA256='8b8c66fc3da1761dcb8241473e28947e372a488b79e329adcec07051b861064d'
HUB_RESUME_DRIVER_NAME='R187_OWNER_HUB_RESUME.py'
MINI_REPAIR_SOURCE='8326901647634a2e8e0ff9b5197802d9ad5dc168'
PINS['R187_MINI_SOURCE_REPAIR.py']='a16077458f9d1006277fdc8bb0034f3213f06f24a7bd4e494c5e67c4a67b90aa'
SOURCE='df6a8593828941eb58a8693c9ca04b83b562b893'
WORK='/var/lib/quant-fabric-r51-engineering/candidates/r187-failed-selected-r359'
OLD_RUN='live-8dca95d18e72df5902097e1eaaa79ef8'
MODEL_CONFIG_SHA256='0775c1ce758df4ffd7ae64b93ab6ec850b2079bed5dbe19d0e75c0434aa52f71'
# Filled only when the existing release builder has produced a verified cold
# main/tag candidate. None retains the original read-only WAIT behavior.
HEALTHY_REFRESH_PLAN_SHA256=None
PUBLICATION_RETURN_RESERVE_SECONDS=30
# Rendered only for a specific ordinary Mini maintenance operation; not a new queue.
MINI_SOURCE_MAINTENANCE=None
MINI_BACKUP_LOCK=Path('/Users/macmini/.local/state/quant-fabric/backups/research01/backup.lock')
REMOTE=WORK+'/R187_OWNER_HUB_COORDINATE.py'
SSH=['/usr/bin/ssh','-F','/Users/macmini/.config/quant-fabric/ssh_config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','qf-hub-root']
sha=lambda b:hashlib.sha256(b).hexdigest()

@contextmanager
def mini_maintenance_fence():
    """Serialize the real Owner entry against ordinary source maintenance's EX.

    Reuse the original Mini backup inode; never create it or upgrade a lock.
    Unknown maintenance completion stays unknown after its process releases EX.
    """
    path=MINI_BACKUP_LOCK
    if path.resolve()!=path:raise RuntimeError('MINI_MAINTENANCE_LOCK_ALIAS')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1
            or stat.S_IMODE(st.st_mode)!=0o600):raise RuntimeError('MINI_MAINTENANCE_LOCK_IDENTITY')
        try:fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('MINI_MAINTENANCE_BUSY_NO_FINANCIAL_EFFECT') from None
        if (st.st_dev,st.st_ino)!=(path.stat().st_dev,path.stat().st_ino):
            raise RuntimeError('MINI_MAINTENANCE_LOCK_CHANGED')
        boundary=MINI_SOURCE_MAINTENANCE
        if boundary is not None:
            if set(boundary)!={'intent','result','profile_sha256','old_id','new_id'}:
                raise RuntimeError('MINI_MAINTENANCE_BOUNDARY_IDENTITY')
            intent=Path(boundary['intent'])
            if os.path.lexists(intent):
                def read(p,*,digest_only=False):
                    if p.resolve()!=p:raise RuntimeError('MINI_MAINTENANCE_RECEIPT_ALIAS')
                    s=p.stat()
                    if (not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_nlink!=1
                        or not digest_only and s.st_size>8192):
                        raise RuntimeError('MINI_MAINTENANCE_RECEIPT_IDENTITY')
                    if not digest_only:return p.read_bytes()
                    digest=hashlib.sha256()
                    with p.open('rb')as stream:
                        while chunk:=stream.read(262144):digest.update(chunk)
                    after=p.stat()
                    if (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
                        raise RuntimeError('MINI_MAINTENANCE_RECEIPT_CHANGED')
                    return digest.hexdigest()
                intent_sha=read(intent,digest_only=True)
                try:done=json.loads(read(Path(boundary['result'])))
                except FileNotFoundError:raise RuntimeError('MINI_MAINTENANCE_UNRESOLVED_INSPECT') from None
                if (done.get('profile_sha256')!=boundary['profile_sha256']
                    or done.get('execution_intent_sha256')!=intent_sha
                    or done.get('state')!='MINI_SOURCE_MAINTAINED_HOST_KEY_ENTRY_REUSED'
                    or any(done.get(k)!=boundary[k] for k in ('old_id','new_id'))):
                    raise RuntimeError('MINI_MAINTENANCE_UNRESOLVED_INSPECT')
        yield
    finally:os.close(fd)

def original(name):
    p=SOURCES/name;raw=p.read_bytes()
    if sha(raw)!=PINS[name]:raise RuntimeError('FIXED_LOCAL_SOURCE_CHANGED:'+name)
    namespace={'__file__':str(p),'__name__':'r187_owner_import'}
    exec(compile(raw,str(p),'exec'),namespace)
    return namespace

def remote_argv(mode,*,expected_before_post_meta_sha256=None,flat_wait=False,first_publication=False,
                observing_ready_sha256=None):
    if len(HUB_DRIVER_SHA256)!=64:raise RuntimeError('ROOT_DRIVER_UNBOUND_NOT_READY')
    if mode not in ('--precheck','--adopt','--resume-precheck','--resume'):raise RuntimeError('FIXED_MODE_ONLY')
    current=mode.startswith('--resume') and expected_before_post_meta_sha256 is not None
    path,pin=(WORK+'/'+HUB_RESUME_DRIVER_NAME,HUB_RESUME_DRIVER_SHA256)if mode.startswith('--resume') and not current else(REMOTE,HUB_DRIVER_SHA256)
    initial={}
    if flat_wait:
        if mode!='--precheck':raise RuntimeError('FLAT_WAIT_READONLY_ONLY')
        initial['_OWNER_WAIT_FLAT_READONLY']=True
    if expected_before_post_meta_sha256 is not None:
        if (mode!='--adopt' and not (current and HEALTHY_REFRESH_PLAN_SHA256 is not None)
                or not re.fullmatch('[0-9a-f]{64}',expected_before_post_meta_sha256)):
            raise RuntimeError('CURRENT_PRECHECK_HASH_REQUIRED')
        initial['_EXPECTED_BEFORE_POST_META_SHA256']=expected_before_post_meta_sha256
    if first_publication:
        if mode!='--resume' or not current:
            raise RuntimeError('CURRENT_FIRST_PUBLICATION_MODE_REQUIRED')
        initial['_EXPECTED_FIRST_PUBLICATION']=True
    if observing_ready_sha256 is not None:
        if (mode!='--resume' or not current or first_publication or
                not re.fullmatch('[0-9a-f]{64}',observing_ready_sha256)):
            raise RuntimeError('REGISTERED_ORIGINAL_RESUME_READY_PIN_REQUIRED')
        initial['_EXPECTED_OBSERVING_READY_SHA256']=observing_ready_sha256
    namespace=dict(initial,__file__=path,__name__='__main__')
    code=(
        f'import hashlib,sys\nfrom pathlib import Path\np={path!r}\n'
        f'raw=Path(p).read_bytes()\nif hashlib.sha256(raw).hexdigest()!={pin!r}:\n'
        "    raise RuntimeError('FIXED_HUB_DRIVER_CHANGED')\n"
        f'sys.argv=[p,{mode!r}]\nexec(compile(raw,p,"exec"),{namespace!r})'
    )
    return SSH+['/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -c '+shlex.quote(code)]


def wait_for_flat(*,budget_seconds=7200,interval_seconds=30,clock=time.monotonic,sleep=time.sleep):
    """Only the current Owner foreground invocation waits; no intent or lock.

    The final adopt still performs its own fresh strict precheck under the
    original maintenance fence. A failure after that point never loops here.
    """
    if HEALTHY_REFRESH_PLAN_SHA256 is None:return
    source=Path(__file__);identity=sha(source.read_bytes());start=clock();last=None
    counts={'status_open_trades','status_open_orders','local_open_trades',
            'local_open_orders','venue_positions','venue_open_orders','known_order_intents'}
    while True:
        if sha(source.read_bytes())!=identity:raise RuntimeError('FLAT_WAIT_CALLER_CHANGED')
        plan=SOURCES/'R187_MINI_HEALTHY_REFRESH_PLAN.json'
        if sha(plan.read_bytes())!=HEALTHY_REFRESH_PLAN_SHA256:raise RuntimeError('FLAT_WAIT_PLAN_CHANGED')
        remaining=budget_seconds-(clock()-start)
        if remaining<=0:raise RuntimeError('FLAT_WAIT_EXPIRED_NO_FINANCIAL_EFFECT')
        response=subprocess.run(remote_argv('--precheck',flat_wait=True),capture_output=True,timeout=min(60,remaining))
        if response.returncode:
            error=RuntimeError('FLAT_WAIT_READONLY_FAILED_INSPECT')
            # Keep response identity, never arbitrary remote text or credentials.
            error.readonly_failure=dict(returncode=response.returncode,
                stdout_bytes=len(response.stdout),stdout_sha256=sha(response.stdout),
                stderr_bytes=len(response.stderr),stderr_sha256=sha(response.stderr))
            raise error
        if clock()-start>=budget_seconds:raise RuntimeError('FLAT_WAIT_EXPIRED_NO_FINANCIAL_EFFECT')
        if sha(source.read_bytes())!=identity:raise RuntimeError('FLAT_WAIT_CALLER_CHANGED')
        if sha(plan.read_bytes())!=HEALTHY_REFRESH_PLAN_SHA256:raise RuntimeError('FLAT_WAIT_PLAN_CHANGED')
        value=json.loads(response.stdout);reading=value.get('wait_counts')
        if (value.get('financial_write')is not False or value.get('parent_stopped')is not False
                or type(reading)is not dict or set(reading)!=counts
                or any(type(n)is not int or n<0 for n in reading.values())):
            raise RuntimeError('FLAT_WAIT_READONLY_RESPONSE_INVALID')
        if value.get('state')=='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION':
            if any(reading.values()):raise RuntimeError('FLAT_WAIT_FALSE_READY')
            return
        if value.get('state')!='BEFORE_POST_READONLY_WAIT_FLAT_NO_HOLD_NO_SIGN_NO_ADOPTION'or not any(reading.values()):
            raise RuntimeError('FLAT_WAIT_UNKNOWN_STATE_INSPECT')
        if reading!=last:
            print(json.dumps(dict(state='WAIT_FLAT_OWNER_FOREGROUND',counts=reading,
                maximum_wait_seconds=budget_seconds,cancel='Ctrl-C',financial_write=False)),flush=True);last=reading
        remaining=budget_seconds-(clock()-start)
        if remaining<=0:raise RuntimeError('FLAT_WAIT_EXPIRED_NO_FINANCIAL_EFFECT')
        sleep(min(interval_seconds,remaining))


def record(name,body,*,folder=None):
    folder=OUT if folder is None else folder
    p=folder/name;raw=(json.dumps(body,ensure_ascii=False,sort_keys=True)+chr(10)).encode()
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(folder,os.O_RDONLY);os.fsync(fd);os.close(fd)

def precheck():
    mini=original('R187_MINI_OWNER_SWITCH_DRAFT.py');pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    refresh=healthy_refresh_plan()
    m=refresh['preflight']if refresh is not None else mini['mini_preflight']()
    if m['state']!='READONLY_MINI_PREFLIGHT_PASSED_NOT_SWITCHED':raise RuntimeError('MINI_READONLY_PREFLIGHT_BLOCKED:'+m['state'])
    r=subprocess.run(remote_argv('--precheck'),capture_output=True,timeout=60)
    if r.returncode:raise RuntimeError('HUB_READONLY_PRECHECK_FAILED:'+r.stderr.decode('utf-8','replace'))
    h=json.loads(r.stdout)
    if h['state']!='BEFORE_POST_READONLY_PREFLIGHT_PASSED_NO_HOLD_NO_SIGN_NO_ADOPTION':raise RuntimeError('HUB_PREFLIGHT_STATE')
    policy=h['target_policy']
    if refresh is not None and 'registered_rule' in refresh:
        rule=refresh['registered_rule']
        if (not re.fullmatch(r'[0-9a-f]{64}',h.get('current_predecessor_plan_sha256') or '')
                or (refresh['commission_read']['reader_source_commit'] != h['public']['source_commit'])
                or rule['policy'] != policy or policy.get('algorithm') != 'REGISTERED_RETURN_RULE_MINIMUM_V1'):
            raise RuntimeError('REGISTERED_TARGET_POLICY_OR_READER_CHANGED')
        identity={'target_rule_plan_sha256':policy['rule_probe']['plan_sha256']}
        m.update(identity)
    else:
        model_raw=(OUT/'R187_MINI_FIXED_CANDIDATE/forward-model-public-config.json').read_bytes()
        if sha(model_raw)!=MODEL_CONFIG_SHA256:raise RuntimeError('FIXED_MODEL_CONFIG_CHANGED')
        model=json.loads(model_raw)['qf_freqai']
        if (policy['algorithm']!='FORECAST_HORIZON_EXPOSURE_V1' or
            policy['horizon_minutes']!=model['trade_horizon'] or
            policy['prediction_column']!=f"&-return_{model['trade_horizon']}m"):
            raise RuntimeError('MODEL_AND_TARGET_POLICY_MISMATCH')
        m['target_model_sha256']=MODEL_CONFIG_SHA256
        identity={'model_config_sha256':MODEL_CONFIG_SHA256}
    before=pub['read_original_forward_rows'](m['old_container_id'],[])
    result={'state':'SAME_ENVIRONMENT_BOTH_NODES_READONLY_PREFLIGHT_PASSED','mini':m,'hub':h,
        'target_policy':policy,**identity,'forward_outbox_before':before}
    if refresh is not None:
        refresh_fee_identity(refresh,h['public'].get('current_execution_commission',{}))
        result['healthy_refresh']=refresh
    return result

def unsigned_ready():
    """The same frozen Core, fresh paper originals, no network/key/production writes."""
    folder=OUT/'R258_ENTRYPOINT_REPAIR'
    command_raw=(folder/'UNSIGNED_MAIN_COMMAND.json').read_bytes()
    payload=(folder/'UNSIGNED_MAIN.tar').read_bytes()
    if sha(command_raw)!='7f8f4d64ede389be67e908f77d8e5033136e11dfd735c3d730e6bff00b35810a' or sha(payload)!='17b8970d57dc2ea30e571fea4548bde56c75d048ef80e2f8670fdc24102a0813':
        raise RuntimeError('UNSIGNED_PROBE_ORIGINAL_CHANGED')
    argv=json.loads(command_raw)['argv']
    r=subprocess.run(argv,input=payload,capture_output=True,timeout=120)
    if r.returncode:
        raise RuntimeError('FRESH_UNSIGNED_PREPARE_NOT_READY:'+r.stderr.decode('utf-8','replace')[-2000:])
    rows=[json.loads(x)for x in r.stdout.splitlines()if x.strip()];result=rows[-1]
    if (result['state']!='MAPPED_38_FILE_CORE_PATH_PREPARED_UNSIGNED' or result['source_commit']!=MINI_REPAIR_SOURCE
        or result['signer_present']is not False or result['outbox_exists']or result['packages_exists']or result['live_changes']!=0):
        raise RuntimeError('UNSIGNED_PREPARE_RESULT_UNKNOWN')
    return result


def healthy_refresh_profile():
    p=SOURCES/'R187_MINI_HEALTHY_REFRESH_PLAN.json'
    if p.is_symlink()or p.resolve()!=p or not p.is_file()or not 0<p.stat().st_size<=10000:
        raise RuntimeError('FIXED_REFRESH_PLAN_REQUIRED')
    raw=p.read_bytes()
    if sha(raw)!=HEALTHY_REFRESH_PLAN_SHA256:raise RuntimeError('FIXED_REFRESH_PLAN_CHANGED')
    return json.loads(raw)


def healthy_refresh_plan():
    if HEALTHY_REFRESH_PLAN_SHA256 is None:return None
    profile=healthy_refresh_profile()
    switch=original('R187_MINI_OWNER_SWITCH_DRAFT.py')
    result=original('R187_MINI_SOURCE_REPAIR.py')['healthy_refresh_precheck'](switch,profile)
    return dict(result,plan_sha256=HEALTHY_REFRESH_PLAN_SHA256)


def refresh_fee_identity(refresh,fee):
    if 'registered_rule' in refresh:
        rule=refresh['registered_rule']
        start,end=(datetime.fromisoformat(rule[k].replace('Z','+00:00')) for k in ('start','end'))
        if not start <= datetime.now(timezone.utc) < end:
            raise RuntimeError('HEALTHY_REFRESH_REGISTERED_WINDOW_EXPIRED_OR_NOT_STARTED')
    scope=refresh['commission_read']
    if (fee.get('producer_id')!=refresh['producer_id']
        or fee.get('account_scope')!=scope['account_scope']
        or fee.get('reader_source_commit')!=scope['reader_source_commit']
        or not set(refresh['pairs'])<=set(fee.get('obtained_pairs',[]))):
        raise RuntimeError('HEALTHY_REFRESH_FEE_SCOPE_CHANGED')


def physical_original(path):
    if path.resolve()!=path or not path.is_file():
        raise RuntimeError('REGISTERED_PIT_PHYSICAL_ORIGINAL_REQUIRED')
    st=path.stat()
    if st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o022:
        raise RuntimeError('REGISTERED_PIT_ORIGINAL_OWNERSHIP_CHANGED')
    return path


@contextmanager
def custody_lock(path):
    with physical_original(path).open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not os.path.samestat(os.fstat(lock.fileno()),path.stat()):
            raise RuntimeError('REGISTERED_PIT_LOCK_CHANGED')
        yield


def custody_originals(switch,old,old_id,root,*,running_paper=None):
    directory=old/'runtime-state'
    files={name:physical_original(directory/name).read_bytes()
           for name in ('HOST_STATE.json','PIT_LAST_COLLECT.json')}
    state=json.loads(files['HOST_STATE.json']);receipt=json.loads(files['PIT_LAST_COLLECT.json'])
    pit=state['pit_archive'];last=pit['last']
    manifest=hashlib.sha256()
    with physical_original(root/'manifest.json').open('rb') as file:
        for chunk in iter(lambda:file.read(262144),b''):manifest.update(chunk)
    if (state['container_id']!=old_id or state.get('state')=='HOLD_INSPECT_NO_RESTART'
        or pit['phase']!='DRAINED' or pit.get('unobserved_child') is not False
        or not pit['attempt']==last['attempt']==receipt['attempt'] or receipt['exit_code']!=0
        or not last['after']['sha256']==receipt['result']['manifest_after_sha256']==manifest.hexdigest()):
        raise RuntimeError('REGISTERED_PIT_UNRESOLVED_OR_MANIFEST_CHANGED')
    for slot,row in state.items():
        if re.fullmatch(r'native_history(?:_[0-9]+)?',slot) and any(
                row.get(k) for k in ('phase','request_sha256','container_id')):
            raise RuntimeError('REGISTERED_HISTORY_CHILD_UNRESOLVED')
        if slot in ('native_paper','native_paper_following') and (row.get('view') or row.get('container_id')):
            if slot=='native_paper' and running_paper is not None:
                running_paper(row)
                continue
            terminal=row.get('terminal') or {};view=row['view']
            if (row['phase']!='FINISHED' or terminal.get('state')!='EXPIRED_FLAT'
                or not all(terminal.get(k) and terminal[k]==view.get(k) for k in ('package_sha256','prepared_sha256'))):
                raise RuntimeError('REGISTERED_PAPER_TERMINAL_UNKNOWN')
            child=switch['inspect'](row['container_id'])['State']
            if child['Status']!='exited' or child['Pid']!=0 or child['ExitCode']!=0:
                raise RuntimeError('REGISTERED_PAPER_CHILD_UNRESOLVED')
    return files


def readonly_paper_monitor(switch,host,container,cfg,state):
    path=physical_original(host/'resident_host.py')
    raw=path.read_bytes()
    if sha(raw)!=cfg['host_tool_sha256']:raise RuntimeError('REGISTERED_PIT_HOST_SOURCE_CHANGED')
    original={'__name__':'r187_read_original_paper','__file__':str(path)}
    exec(compile(raw,str(path),'exec'),original)
    parent=switch['inspect'](container)
    def command(argv,*,timeout):
        if (argv[:4]!=['exec','--user','1000:1000',container]
                and argv!=['image','inspect',original['IMAGE'],'--format','{{json .Config}}']):
            raise RuntimeError('REGISTERED_PIT_PAPER_READER_SCOPE')
        return subprocess.CompletedProcess(argv,0,switch['call'](switch['DOCKER']+argv,timeout=timeout))
    def readonly(_):raise RuntimeError('REGISTERED_PIT_PAPER_READER_SCOPE')
    return original['paper_monitor'](cfg,parent,command,switch['inspect'],state,readonly)


def original_paper_terminals(switch,old,old_id,cfg,state,*,skip_primary=False):
    """Use the running incumbent's pinned, read-only expiry proof before its stop."""
    monitor=readonly_paper_monitor(switch,old,old_id,cfg,state)
    results={}
    for slot in ('native_paper','native_paper_following'):
        if slot=='native_paper' and skip_primary:
            continue
        row=state.get(slot,{})
        if row.get('view') or row.get('container_id'):
            if monitor is None or monitor.expiry_proof(row['view'])!=row['terminal']:
                raise RuntimeError('REGISTERED_PIT_PAPER_ORIGINAL_CHANGED')
            results[slot]=(row['container_id'],row['view'],row['terminal'])
    return results


def running_paper_handoff(switch,old,new,old_id,new_id,cfg,next_cfg,package):
    """Bind one registered paper to its existing child and the new Host's exact contract."""
    state=json.loads(physical_original(old/'runtime-state/HOST_STATE.json').read_bytes())
    previous=readonly_paper_monitor(switch,old,old_id,cfg,state)
    candidate=readonly_paper_monitor(switch,new,new_id,next_cfg,{})
    if previous is None or candidate is None or previous.spec!=candidate.spec:
        raise RuntimeError('REGISTERED_RUNNING_PAPER_POLICY_CHANGED')

    def verify(row):
        view=row.get('view') or {}
        if (row.get('phase')!='RUNNING' or row.get('observation')!='EXACT_CUSTODY_RUNNING'
            or row.get('config_sha')!=previous.config_sha or view.get('package_sha256')!=package
            or view.get('paper_engine')!='2026.11' or not view.get('generated_return_replay_sha256')
            or not re.fullmatch('[0-9a-f]{64}',row.get('container_id',''))):
            raise RuntimeError('REGISTERED_RUNNING_PAPER_IDENTITY_CHANGED')
        return (view,candidate.verify_running_child(view,row['container_id']))

    row=state.get('native_paper',{})
    expected=verify(row)
    view,_=expected
    raw=previous.checked(['exec','--user','1000:1000',old_id,'/usr/local/bin/python3.14','-I','-B','-c',
                          previous.reader,'/qf/runtime',previous.forward,view['checkpoint_id']])
    original=json.loads(raw)
    if isinstance(original,dict) and 'risk_log_request' in original:
        original=original.get('selected')
    if original!=view:
        raise RuntimeError('REGISTERED_RUNNING_PAPER_SELECTION_CHANGED')
    return dict(verify=verify,original=expected,next_config_sha=candidate.config_sha)


def transfer_registered_custody(switch,old,new,old_id,new_id,root,volume,terminals,*,active_paper=None):
    running=switch['call'](switch['DOCKER']+['ps','--no-trunc','--filter','volume='+volume,
                                         '--format','{{.ID}}']).decode().splitlines()
    if any(m.get('Name')==volume and m['RW'] for cid in running for m in switch['inspect'](cid)['Mounts']):
        raise RuntimeError('REGISTERED_PIT_DATA_WRITER_PRESENT')
    before=switch['inspect'](old_id)['State'];after=switch['inspect'](new_id)['State']
    if (before['Status']!='exited' or before['Pid']!=0 or before['ExitCode']!=0
        or after['Status']!='created' or after['Pid']!=0):
        raise RuntimeError('REGISTERED_PIT_STOPPED_BOUNDARY_CHANGED')
    with custody_lock(old/'runtime-state/HOST.lock'):
        verify_paper=active_paper['verify'] if active_paper is not None else None
        files=custody_originals(switch,old,old_id,root,running_paper=verify_paper)
        state=json.loads(files['HOST_STATE.json'])
        observed={k:(row['container_id'],row['view'],row['terminal'])
                  for k,row in state.items() if k in ('native_paper','native_paper_following')
                  and not (active_paper is not None and k=='native_paper')
                  and (row.get('view') or row.get('container_id'))}
        if observed!=terminals:raise RuntimeError('REGISTERED_PIT_PAPER_ORIGINAL_CHANGED')
        if active_paper is not None:
            original=state.get('native_paper',{})
            if verify_paper(original)!=active_paper['original']:
                raise RuntimeError('REGISTERED_RUNNING_PAPER_CHANGED')
            original['config_sha']=active_paper['next_config_sha']
            files['HOST_STATE.json']=json.dumps(state,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        stage=new/'.runtime-state-ft11';target=new/'runtime-state'
        if os.path.lexists(target):raise RuntimeError('REGISTERED_PIT_TARGET_ALREADY_EXISTS_INSPECT')
        stage.mkdir(mode=0o700)
        for name,raw in files.items():
            fd=os.open(stage/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
        def sync(directory):
            fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        sync(stage);os.rename(stage,target);sync(new)
        if any(physical_original(target/name).read_bytes()!=raw for name,raw in files.items()):
            raise RuntimeError('REGISTERED_PIT_TARGET_READBACK_CHANGED')
        return {name:sha(raw) for name,raw in files.items()}


def switch_observing_publisher(switch,refresh,ready,emit):
    profile=refresh['profile'];old,new,old_id,new_id,_,_,_=switch['_switch_bindings'](profile)
    raws=[physical_original(path/'RESIDENT_FIXED.json').read_bytes() for path in (old,new)]
    if [sha(raw) for raw in raws]!=[profile['old_config_sha256'],profile['new_config_sha256']]:
        raise RuntimeError('REGISTERED_PIT_CONFIG_CHANGED')
    cfg,next_cfg=map(json.loads,raws)
    root=Path(cfg['pit_archive']['root'])
    if next_cfg['pit_archive']['root']!=str(root):
        raise RuntimeError('REGISTERED_PIT_DATA_ROOT_CHANGED')
    volume=cfg['mount_contract']['/qf/runtime/state']
    if not volume[1] or next_cfg['mount_contract']['/qf/runtime/state']!=volume:
        raise RuntimeError('REGISTERED_PIT_DATA_VOLUME_CHANGED')
    with ExitStack() as pit_fence:
        pit_fence.enter_context(custody_lock(root/'.acquire.lock'))
        frame=json.loads(ready)
        active_paper=None
        if frame['entries_closed'] is False:
            active_paper=running_paper_handoff(switch,old,new,old_id,new_id,cfg,next_cfg,
                                               frame['original']['package_sha256'])
        verify=active_paper['verify'] if active_paper is not None else None
        files=custody_originals(switch,old,old_id,root,running_paper=verify)
        terminals=original_paper_terminals(switch,old,old_id,cfg,json.loads(files['HOST_STATE.json']),
                                          skip_primary=active_paper is not None)
        def stopped(line):
            emit(line)
            if json.loads(line)['phase']=='OLD_CORE_STOPPED':
                pins=transfer_registered_custody(switch,old,new,old_id,new_id,root,volume[0],terminals,
                                                 active_paper=active_paper)
                emit(json.dumps({'phase':'REGISTERED_PIT_CUSTODY_TRANSFERRED','originals':pins}))
                pit_fence.close()
        return switch['mini_switch'](refresh['preflight'],refresh=profile,
            hub_paused_original=ready,confirmed_hub_pause_sha256=sha(ready),emit=stopped)


def registered_observing_frame(hold,refresh,check):
    """Validate the distinct pre-POST phase against this Mini and Root precheck."""
    original=hold.get('original')
    hub=check['hub'];public=hub['public']
    active=hold.get('entries_closed') is False
    child=original.get('child') if isinstance(original,dict) else None
    active_child=(isinstance(child,dict) and set(child)=={'invocation','main_pid','process_start_ticks'}
                  and re.fullmatch('[0-9a-f]{32}',child.get('invocation',''))
                  and type(child.get('main_pid')) is int and child['main_pid']>0
                  and type(child.get('process_start_ticks')) is int and child['process_start_ticks']>0)
    if (not isinstance(original,dict) or hold.get('state')!='HUB_OBSERVING_READY_FOR_REGISTERED_MINI'
        or hold.get('parent_stopped') is not False or hold.get('start_fence_armed') is not False
        or hold.get('entries_closed') not in (True,False) or type(hold.get('entries_closed')) is not bool
        or (active and refresh.get('candidate_fee_stage') is not True)
        or (active and (not active_child or original!=hub.get('observing_predecessor')))
        or hold.get('meta_sha256')!=hub['meta_sha256']
        or hold.get('source_commit')!=public['source_commit']
        or hold.get('receiver_source_commit')!=public['api_loaded_source_required_later']
        or hold.get('old_run_id')!=public['old_run'] or original.get('run_id')!=public['old_run']
        or original.get('package_sha256')!=public['old_package_sha256']
        or hold.get('rule_plan_sha256')!=refresh['registered_rule']['policy']['rule_probe']['plan_sha256']
        or not re.fullmatch('[0-9a-f]{32}',original.get('parent_invocation',''))
        or type(original.get('parent_pid')) is not int or original['parent_pid']<=0
        or not isinstance(original.get('child'),dict)
        or (not active and not original['child'].get('generation'))):
        raise RuntimeError('REGISTERED_OBSERVING_PREDECESSOR_FRAME_CHANGED')


def confirmed_refresh_fee(refresh,hold,*,budget_seconds=0):
    """Bind the Root-published quote to this cold Mini's existing GET reader."""
    fee=hold.get('current_execution_commission',{})
    refresh_fee_identity(refresh,fee)
    if fee.get('state')!='CURRENT_EXECUTION_FEE_PUBLISHED'or fee.get('cache_published')is not True:
        raise RuntimeError('HEALTHY_REFRESH_FEE_NOT_PUBLISHED')
    until=datetime.fromisoformat(fee['valid_until'].replace('Z','+00:00'))
    if until.tzinfo is None or datetime.now(timezone.utc)+timedelta(seconds=budget_seconds)>=until:
        raise RuntimeError('HEALTHY_REFRESH_FEE_EXPIRES_BEFORE_PUBLICATION_BUDGET')


def publication_deadline(hold, *, current):
    # Preserve the older protocol's allowance when recovering a legacy hold.
    budget = 570
    if current:
        try:
            until = datetime.fromisoformat(hold['publication_until'])
            expiry = datetime.fromisoformat(hold['current_execution_commission']['valid_until'].replace('Z', '+00:00'))
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise RuntimeError('CURRENT_HUB_PUBLICATION_WINDOW_INVALID') from error
        if until.tzinfo is None or expiry.tzinfo is None or until >= expiry:
            raise RuntimeError('CURRENT_HUB_PUBLICATION_WINDOW_INVALID')
        remaining = (until - datetime.now(timezone.utc)).total_seconds()
        budget = min(budget, remaining - PUBLICATION_RETURN_RESERVE_SECONDS)
        if budget <= 0:
            raise RuntimeError('CURRENT_HUB_PUBLICATION_WINDOW_EXHAUSTED')
    return time.monotonic() + budget


def published_resume_precheck():
    """The first publication/selection already happened; only read its successor."""
    original_receipt=(OUT/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').read_bytes()
    try:
        prior=json.loads(original_receipt)
        valid=(type(prior)is dict and type(prior.get('digest'))is str
            and re.fullmatch('[0-9a-f]{64}',prior['digest'])and prior.get('status')=='VERIFIED'
            and prior.get('receipt_id')=='package-'+prior['digest']and prior.get('producer_id')=='research-01')
    except (ValueError,TypeError):valid=False
    if not valid:raise RuntimeError('LATER_LOCAL_STAGE_EXISTS_INSPECT_NO_REPLAY')
    r=subprocess.run(remote_argv('--resume-precheck'),capture_output=True,timeout=65)
    if r.returncode:raise RuntimeError('FAILED_SELECTED_PRECHECK_BLOCKED:'+r.stderr.decode('utf-8','replace')[-2000:])
    h=json.loads(r.stdout)
    if h['state']=='ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY':return h
    if (h['state']!='FAILED_SELECTED_READONLY_READY_FOR_EXISTING_MINI'
            or h['old_package_sha256']!=prior['digest']):
        raise RuntimeError('ORIGINAL_PUBLICATION_SELECTION_MISMATCH')
    mini=original('R187_MINI_SOURCE_REPAIR.py');pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    excluded=sorted(set(h['consumed_digests'])|{prior['digest']})
    failed_intent=OUT/'R187_FAILED_SELECTED_SUCCESSOR/OWNER_R187_RESUME_INTENT.json'
    if 'PARTIAL_BINDING'in mini and failed_intent.exists():
        if sha(failed_intent.read_bytes())!=mini['PARTIAL_BINDING']['intent_sha256']:
            raise RuntimeError('PARTIAL_ORIGINAL_LOCAL_INTENT_CHANGED_INSPECT')
        m=mini['partial_refresh_precheck'](original('R187_MINI_OWNER_SWITCH_DRAFT.py'),pub,excluded)
        refresh_fee_identity(m,h.get('current_execution_commission',{}))
        policy=h['target_policy']
        if (m['commission_read']['reader_source_commit']!=h['source_commit']
            or policy.get('algorithm')!='FORECAST_HORIZON_EXPOSURE_V1'
            or policy.get('horizon_minutes')!=m['trade_horizon']
            or policy.get('prediction_column')!=f"&-return_{m['trade_horizon']}m"):
            raise RuntimeError('PARTIAL_TARGET_POLICY_OR_READER_CHANGED')
        return {'state':'SAME_ENVIRONMENT_PARTIAL_PUBLISHER_READONLY_READY','mini':m,'hub':h,
            'resume_existing_publisher':True,'consumed_digests':excluded,
            'current_forward_rows':{'rows':m['forward_rows']},'partial_refresh':m,
            'original_receipt_sha256':sha(original_receipt),'financial_write':False}
    m=mini['running_precheck']()
    rows=pub['read_original_forward_rows'](m['new_container_id'],excluded)
    valid=[x for x in rows['rows']if x['status']=='VERIFIED'and not x['expired']]
    refresh=None if valid else healthy_refresh_plan()
    if refresh is not None:
        refresh_fee_identity(refresh,h.get('current_execution_commission',{}))
        policy=h['target_policy']
        if (refresh['commission_read']['reader_source_commit']!=h['source_commit']
            or policy.get('algorithm')!='FORECAST_HORIZON_EXPOSURE_V1'
            or policy.get('horizon_minutes')!=refresh['trade_horizon']
            or policy.get('prediction_column')!=f"&-return_{refresh['trade_horizon']}m"):
            raise RuntimeError('HEALTHY_REFRESH_TARGET_POLICY_OR_READER_CHANGED')
    answer={'state':'SAME_ENVIRONMENT_EXISTING_PUBLISHER_READONLY_READY'if valid else
            'SAME_ENVIRONMENT_HEALTHY_REFRESH_READONLY_READY'if refresh else'WAIT_EXISTING_PUBLISHER_RECEIPT',
        'mini':m,'hub':h,'resume_existing_publisher':True,'consumed_digests':excluded,
        'current_forward_rows':rows,'original_receipt_sha256':sha(original_receipt),'financial_write':False}
    if refresh is not None:answer['healthy_refresh']=refresh
    return answer


CHECK_STOPPED_FORWARD_OUTBOX=r'''from pathlib import Path
import json,re,sys
expected=set(json.load(sys.stdin))
for p in Path('/outbox').iterdir():
    if not p.match('research-01-forward-*.queued'):
        continue
    if p.is_symlink() or not p.is_file():
        raise ValueError('CURRENT_PRE_READY_ORIGINAL_OUTBOX_UNREADABLE')
    digest=json.loads(p.read_bytes())['manifest_sha256']
    if not re.fullmatch('[0-9a-f]{64}',digest) or digest not in expected:
        raise ValueError('CURRENT_PRE_READY_ORIGINAL_OUTBOX_CHANGED_INSPECT')
print('ORIGINAL_FORWARD_OUTBOX_UNCHANGED')
'''


def check_stopped_forward_outbox(switch,profile,original_digests):
    # Bind the read to the stopped writer, then verify both pinned configurations.
    old,new,old_id,new_id,new_pin,_,old_pin=switch['_switch_bindings'](profile)

    def pinned_config(path,expected):
        raw=(path/'RESIDENT_FIXED.json').read_bytes()
        if sha(raw)!=expected:
            raise RuntimeError('CURRENT_PRE_READY_OUTBOX_CONFIG_CHANGED_INSPECT')
        return json.loads(raw)

    before,after=pinned_config(old,old_pin),pinned_config(new,new_pin)

    def stopped_stamp(container):
        state=container['State']
        restart=container['HostConfig'].get('RestartPolicy')
        stamp=state.get('StartedAt'),state.get('FinishedAt'),container.get('RestartCount')
        if (state['Status']!='exited' or state['Running'] or state['ExitCode']!=0
                or restart!={'Name':'no','MaximumRetryCount':0}
                or not all(type(value) is str and value for value in stamp[:2])
                or type(stamp[2]) is not int or stamp[2]<0):
            raise RuntimeError('CURRENT_PRE_READY_OUTBOX_WRITER_CHANGED_INSPECT')
        return stamp

    stopped=switch['inspect'](old_id)
    stamp=stopped_stamp(stopped)
    if switch['inspect'](new_id)['State']['Status']!='created':
        raise RuntimeError('CURRENT_PRE_READY_OUTBOX_WRITER_CHANGED_INSPECT')
    target='/qf/runtime/outbox'
    mounts=[m for m in stopped['HostConfig']['Mounts'] if m.get('Target')==target]
    actual=[m for m in stopped['Mounts'] if m.get('Destination')==target]
    if len(mounts)!=1 or len(actual)!=1:
        raise RuntimeError('CURRENT_PRE_READY_OUTBOX_MOUNT_CHANGED_INSPECT')
    config=mounts[0]
    name,subpath=config.get('Source'),config.get('VolumeOptions',{}).get('Subpath')
    if (name!=switch['DATA_VOLUME'] or config.get('Type')!='volume'
            or actual[0].get('Type')!='volume' or actual[0].get('Name')!=name
            or actual[0].get('RW') is not True
            or not isinstance(subpath,str) or not re.fullmatch('[a-zA-Z0-9._/-]+',subpath)
            or subpath.startswith('/') or '..' in Path(subpath).parts
            or any(cfg['mount_contract'].get(target)!=[name,True]
                   or cfg['mount_subpaths'].get(target)!=subpath for cfg in (before,after))):
        raise RuntimeError('CURRENT_PRE_READY_OUTBOX_MOUNT_CHANGED_INSPECT')

    docker=switch['DOCKER']
    call=switch['call']
    rows=json.loads(call(docker+['volume','inspect',name]))
    if len(rows)!=1 or rows[0]['Name']!=name:
        raise RuntimeError('CURRENT_PRE_READY_OUTBOX_VOLUME_MISSING_INSPECT')
    mount='type=volume,src='+name+',dst=/outbox,volume-subpath='+subpath+',readonly'
    argv=docker+['run','--rm','-i','--pull','never','--network','none','--read-only',
        '--user','1000:1000','--cap-drop','ALL','--mount',mount,
        '--entrypoint',switch['PYTHON'],switch['IMAGE'],'-I','-B','-c',CHECK_STOPPED_FORWARD_OUTBOX]
    out=call(argv,switch['wire'](sorted(original_digests)),20)
    if out.strip()!=b'ORIGINAL_FORWARD_OUTBOX_UNCHANGED':
        raise RuntimeError('CURRENT_PRE_READY_ORIGINAL_OUTBOX_UNREADABLE')
    if (stopped_stamp(switch['inspect'](old_id))!=stamp
            or switch['inspect'](new_id)['State']['Status']!='created'):
        raise RuntimeError('CURRENT_PRE_READY_OUTBOX_WRITER_CHANGED_INSPECT')


def current_first_publication_precheck(intent,hub):
    """Recheck the original cold target and prove that Mini never saw READY."""
    for name in ('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json','OWNER_R187_COORDINATED_RESULT.json',
                 'OWNER_R187_CURRENT_RESUME_INTENT.json'):
        if os.path.lexists(OUT/name):
            raise RuntimeError('LATER_LOCAL_PUBLICATION_INSPECT_NO_REPLAY')
    phases=OUT/'OWNER_R187_COORDINATED_PHASES.jsonl'
    if phases.resolve()!=phases or not phases.is_file() or not 0<phases.stat().st_size<=200000:
        raise RuntimeError('CURRENT_PRE_READY_LOCAL_PHASES_REQUIRED')
    rows=[json.loads(line) for line in phases.read_bytes().splitlines()]
    if not rows or any(row.get('state')!='UNKNOWN_INSPECT_NO_REPLAY'
            or row.get('last_phase') not in ('HUB_HOLD_REQUESTED','HUB_HELD_RESUME_REQUESTED')
            for row in rows):
        raise RuntimeError('CURRENT_PRE_READY_LOCAL_POST_POSSIBLE_INSPECT')
    refresh=healthy_refresh_plan()
    original_refresh=intent['healthy_refresh']
    if (refresh is None or any(refresh[k]!=original_refresh[k] for k in
            ('plan_sha256','new_container_id','config_sha256','source_commit'))
            or refresh.get('host_started') is not False):
        raise RuntimeError('CURRENT_RESUME_MINI_PLAN_CHANGED')
    refresh_fee_identity(refresh,hub['current_execution_commission'])
    previous={row['digest'] for row in intent['forward_outbox_before']['rows']}
    old_id=intent['mini']['old_container_id']
    if old_id!=refresh['profile']['old_container_id']:
        raise RuntimeError('CURRENT_RESUME_ORIGINAL_PUBLISHER_CHANGED')
    rows=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')['read_original_forward_rows'](old_id,previous)
    if rows['rows']:
        raise RuntimeError('CURRENT_PRE_READY_ORIGINAL_OUTBOX_CHANGED_INSPECT')
    return dict(intent,state='CURRENT_HELD_FIRST_PUBLICATION_READONLY_READY',
                healthy_refresh=refresh,financial_write=False)


def observing_receipt_source(intent,hub,profile):
    """Bind a closed original wait to this already-switched Mini and Root's READY."""
    refresh=intent['healthy_refresh']
    phases=physical_original(OUT/'OWNER_R187_COORDINATED_PHASES.jsonl')
    if phases.stat().st_size>200000:
        raise RuntimeError('REGISTERED_ORIGINAL_PHASES_BOUND')
    events=[json.loads(line) for line in phases.read_bytes().splitlines()]
    ready=hub['ready']
    # Root's original event writer uses sorted, compact JSON without a newline.
    ready_raw=json.dumps(ready,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if (len(events)<3 or events[0]!=ready or sha(ready_raw)!=hub['original_ready_sha256']
            or sum(row.get('phase')=='MINI_SWITCHED' for row in events)!=1
            or any('last_phase' in row or 'state' in row for row in events[1:-1])
            or events[-2].get('phase')!='MINI_SWITCHED'
            or events[-1].get('state')!='UNKNOWN_INSPECT_NO_REPLAY'
            or events[-1].get('last_phase')!='MINI_SWITCHED_WAIT_ORIGINAL_RECEIPT'
            or any(os.path.lexists(OUT/name) for name in
                   ('OWNER_R187_CURRENT_RESUME_INTENT.json','OWNER_R187_COORDINATED_RESULT.json'))):
        raise RuntimeError('REGISTERED_ORIGINAL_WAIT_OR_READY_CHANGED')
    registered_observing_frame(ready,refresh,intent)
    fee=ready['current_execution_commission']
    refresh_fee_identity(refresh,fee)
    if (fee.get('state')!='CURRENT_EXECUTION_FEE_PUBLISHED' or fee.get('cache_published') is not True
            or not re.fullmatch('[0-9a-f]{64}',fee['sha256'])):
        raise RuntimeError('REGISTERED_ORIGINAL_PUBLISHED_FEE_REQUIRED')
    switch=original('R187_MINI_OWNER_SWITCH_DRAFT.py')
    _,new,old_id,new_id,new_cfg,_,_=switch['_switch_bindings'](profile)
    config=physical_original(new/'RESIDENT_FIXED.json').read_bytes()
    fixed=json.loads(config)
    if (refresh['profile']!=profile or old_id!=intent['mini']['old_container_id']
            or not (new_id==intent['mini']['new_container_id']==refresh['new_container_id'])
            or not (new_cfg==sha(config)==refresh['config_sha256'])
            or fixed['forward_prepare']['sha256']!=refresh['paper_forward_config_sha256']
            or not (fixed['source_commit']==events[-2]['loaded']['source_commit']==refresh['source_commit'])
            or switch['inspect'](old_id)['State']['Running']is not False
            or switch['inspect'](new_id)['State']['Running']is not True):
        raise RuntimeError('REGISTERED_SWITCHED_PUBLISHER_CHANGED')
    return fee['sha256']


def current_resume_precheck(intent):
    """Find an original receipt or verify a known interruption before the first publication."""
    hub=intent['hub'];mini=intent['healthy_refresh']
    pin=hub['meta_sha256'];plan=hub['current_predecessor_plan_sha256']
    profile=healthy_refresh_profile()
    if (mini['plan_sha256']!=HEALTHY_REFRESH_PLAN_SHA256
            or mini['new_container_id']!=profile['new_container_id']):
        raise RuntimeError('CURRENT_RESUME_MINI_PLAN_CHANGED')
    r=subprocess.run(remote_argv('--resume-precheck',expected_before_post_meta_sha256=pin),
                     capture_output=True,timeout=65)
    if r.returncode:raise RuntimeError('CURRENT_HELD_RECOVERY_PRECHECK_FAILED:'+r.stderr.decode('utf-8','replace')[-2000:])
    h=json.loads(r.stdout)
    if h['state']=='ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY':return h
    observing=h['state']=='ORIGINAL_OBSERVING_VERIFIED_RECEIPT_READONLY'
    if (not observing and h['state'] not in ('ORIGINAL_OWNER_HOLD_RECOVERED_READONLY',
                          'ORIGINAL_OWNER_HOLD_AWAITS_FIRST_PUBLICATION_READONLY')
            or h.get('financial_write')is not False
            or h.get('before_post_meta_sha256')!=pin or h.get('current_predecessor_plan_sha256')!=plan
            or (h['old_run'],h['source_commit'])!=(hub['public']['old_run'],hub['public']['source_commit'])):
        raise RuntimeError('CURRENT_HUB_HOLD_NOT_RECOVERED')
    if h['state']=='ORIGINAL_OWNER_HOLD_AWAITS_FIRST_PUBLICATION_READONLY':
        return current_first_publication_precheck(intent,h)
    original_path=OUT/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json'
    previous={r['digest'] for r in intent['forward_outbox_before']['rows']}
    publisher=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    paper_config = mini.get('paper_forward_config_sha256')
    options = {'paper_config_sha256': paper_config} if paper_config is not None else {}
    if observing:
        options['expected_fee_sha256']=observing_receipt_source(intent,h,profile)
    rows=publisher['read_original_forward_rows'](mini['new_container_id'],previous,**options)['rows']
    viable=[row for row in rows if row['status']=='VERIFIED' and not row['expired']
            and row['digest'] not in previous]
    if os.path.lexists(original_path):
        saved=json.loads((physical_original(original_path) if observing else original_path).read_bytes())
        viable=[row for row in viable if row==saved]
    if len(viable)!=1:raise RuntimeError('CURRENT_ORIGINAL_FORWARD_RECEIPT_AMBIGUOUS_OR_MISSING_INSPECT')
    receipt=viable[0]
    packet={k:receipt[k] for k in ('digest','receipt_id','archive_sha256','expires_at')}
    if observing:
        ready=h['ready']
        parsed=lambda v:datetime.fromisoformat(v.replace('Z','+00:00'))
        if (packet!=h['packet'] or receipt['paper_selection_id']!=mini['registered_rule']['prereg_sha256']
                or not parsed(ready['atUTC'])<=parsed(receipt['received_at'])<parsed(ready['publication_until'])):
            raise RuntimeError('REGISTERED_ORIGINAL_TIMELY_RECEIPT_MISMATCH')
        return {'state':'CURRENT_OBSERVING_ORIGINAL_RECEIPT_READONLY_READY',
                'original_ready_sha256':h['original_ready_sha256'],'meta_sha256':pin,
                'packet':packet,'original_receipt':receipt,'financial_write':False}
    return {'state':'CURRENT_HELD_ORIGINAL_RECEIPT_READONLY_READY','meta_sha256':pin,
            'packet':packet,'original_receipt':receipt,'financial_write':False}


def resume_current_hold(check):
    record('OWNER_R187_CURRENT_RESUME_INTENT.json',check)
    if not (OUT/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').exists():
        record('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json',check['original_receipt'])
    observing=check['state']=='CURRENT_OBSERVING_ORIGINAL_RECEIPT_READONLY_READY'
    pins={'observing_ready_sha256':check['original_ready_sha256']} if observing else {}
    r=subprocess.run(remote_argv('--resume',expected_before_post_meta_sha256=check['meta_sha256'],**pins),
        input=(json.dumps(check['packet'])+'\n').encode(),capture_output=True,timeout=900)
    if r.returncode:raise RuntimeError('CURRENT_HUB_RESUME_UNKNOWN_INSPECT:'+r.stderr.decode('utf-8','replace')[-2000:])
    frames=[json.loads(line)for line in r.stdout.splitlines()]
    if len(frames)==1 and frames[0]['state']=='ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY':
        if observing and (frames[0].get('packet')!=check['packet']
                or frames[0].get('original_ready_sha256')!=check['original_ready_sha256']):
            raise RuntimeError('REGISTERED_ORIGINAL_APPLIED_IDENTITY_UNKNOWN_INSPECT')
        print(json.dumps(frames[0],ensure_ascii=False))
        return frames[0]
    if len(frames)!=2 or frames[1]['state']!='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM':
        raise RuntimeError('CURRENT_HUB_RESUME_FRAME_UNKNOWN_INSPECT')
    if observing:
        if (frames[0].get('state')!='ORIGINAL_VERIFIED_RECEIPT_HELD'
                or frames[0].get('packet')!=check['packet']
                or frames[0].get('original_ready_sha256')!=check['original_ready_sha256']):
            raise RuntimeError('REGISTERED_ORIGINAL_RESUME_FRAME_UNKNOWN_INSPECT')
    elif frames[0]['state']!='HUB_HELD_READY_FOR_MINI':
        raise RuntimeError('CURRENT_HUB_RESUME_FRAME_UNKNOWN_INSPECT')
    record('OWNER_R187_COORDINATED_RESULT.json',frames[1])
    print(json.dumps(frames[1],ensure_ascii=False))
    return frames[1]


def resume_precheck():
    intent=(OUT/'OWNER_R187_COORDINATED_INTENT.json').read_bytes()
    if HEALTHY_REFRESH_PLAN_SHA256 is not None:
        value=json.loads(intent)
        if value.get('hub',{}).get('current_predecessor_plan_sha256') is not None:
            return current_resume_precheck(value)
    if sha(intent)!='2d8a668f4c2e679265c43d4c452b79c17d51ae12562f4657eee661669cbaba09':
        raise RuntimeError('ORIGINAL_OWNER_INTENT_CHANGED')
    if (OUT/'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json').exists():return published_resume_precheck()
    for name in ('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json','OWNER_R187_COORDINATED_RESULT.json'):
        if (OUT/name).exists():raise RuntimeError('LATER_LOCAL_STAGE_EXISTS_INSPECT_NO_REPLAY')
    mini=original('R187_MINI_SOURCE_REPAIR.py');pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    existing=(OUT/'OWNER_R187_RESUME_INTENT.json').exists()
    if not existing:raise RuntimeError('ORIGINAL_RESUME_INTENT_REQUIRED_INSPECT')
    m=mini['failed_start_precheck']()
    r=subprocess.run(remote_argv('--resume-precheck'),capture_output=True,timeout=65)
    if r.returncode:raise RuntimeError('HUB_HELD_RECOVERY_PRECHECK_FAILED:'+r.stderr.decode('utf-8','replace')[-2000:])
    h=json.loads(r.stdout)
    if h['state']!='ORIGINAL_OWNER_HOLD_RECOVERED_READONLY':raise RuntimeError('ORIGINAL_HUB_HOLD_NOT_RECOVERED')
    unsigned=unsigned_ready()
    before=(json.loads((OUT/'OWNER_R187_RESUME_INTENT.json').read_bytes())['forward_outbox_before']
            if existing else pub['read_original_forward_rows'](m['old_container_id'],[]))
    return {'state':'SAME_ENVIRONMENT_UNFINISHED_STAGES_READONLY_READY','mini':m,'hub':h,
            'forward_outbox_before':before,'unsigned':unsigned,'original_intent_preserved':True,
            'resume_existing':existing,
            'completed_Hub_hold_API_and_initial_model_policy_not_repeated':True}


def adopt(*,continuation=False):
    published=False;reuse_publisher_intent=False;pre_ready_resume=False
    if continuation:
        check=resume_precheck()
        if check['state']=='ORIGINAL_SELECTION_ALREADY_APPLIED_READONLY':
            print(json.dumps(check,ensure_ascii=False));return check
        if check['state'] in ('CURRENT_HELD_ORIGINAL_RECEIPT_READONLY_READY',
                              'CURRENT_OBSERVING_ORIGINAL_RECEIPT_READONLY_READY'):
            return resume_current_hold(check)
        pre_ready_resume=check['state']=='CURRENT_HELD_FIRST_PUBLICATION_READONLY_READY'
        published=check.get('resume_existing_publisher')is True
        if published:
            if check['state']not in('SAME_ENVIRONMENT_EXISTING_PUBLISHER_READONLY_READY',
                                   'SAME_ENVIRONMENT_HEALTHY_REFRESH_READONLY_READY',
                                   'SAME_ENVIRONMENT_PARTIAL_PUBLISHER_READONLY_READY'):
                raise RuntimeError('ORIGINAL_FORWARD_RECEIPT_NOT_READY_INSPECT')
            folder=OUT/'R187_FAILED_SELECTED_SUCCESSOR';folder.mkdir(mode=0o700,exist_ok=True)
            intent=folder/'OWNER_R187_RESUME_INTENT.json'
            if check.get('partial_refresh')is not None:
                # Preserve the completed attempt. A new partial attempt is one
                # explicit operation; unknown progress must be inspected first.
                if any((folder/name).exists()for name in ('OWNER_R187_PARTIAL_RESUME_INTENT.json',
                        'OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json','OWNER_R187_COORDINATED_RESULT.json')):
                    raise RuntimeError('PARTIAL_ATTEMPT_ALREADY_EXISTS_INSPECT_NO_REPLAY')
                record('OWNER_R187_PARTIAL_RESUME_INTENT.json',check,folder=folder)
                reuse_publisher_intent=True
            elif intent.exists():
                # The fresh Root precheck above proves no Root intent/fence was
                # created. A local SSH launch failure may reuse its same intent;
                # any already-sent/unknown packet remains inspect-only.
                if any((folder/name).exists()for name in('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json',
                        'OWNER_R187_COORDINATED_RESULT.json')):
                    raise RuntimeError('LATER_LOCAL_PUBLICATION_INSPECT_NO_REPLAY')
                before=json.loads(intent.read_bytes())
                def identity(value):
                    h=value['hub'];m=value['mini']
                    refresh=value.get('healthy_refresh')
                    return(value['original_receipt_sha256'],m['new_container_id'],m['config_sha256'],
                        h['old_run'],h['old_package_sha256'],h['source_commit'],h['receiver_source_commit'],
                        h['before_post_meta_sha256'],h['operator_sha256'],h['target_policy'],
                        None if refresh is None else refresh['plan_sha256'])
                if identity(before)!=identity(check):raise RuntimeError('LOCAL_SUCCESSOR_INTENT_CHANGED_INSPECT')
                reuse_publisher_intent=True
            else:record('OWNER_R187_RESUME_INTENT.json',check,folder=folder)
        elif not pre_ready_resume and not check.get('resume_existing'):
            record('OWNER_R187_RESUME_INTENT.json',check)
    else:
        if (OUT/'OWNER_R187_COORDINATED_INTENT.json').exists():raise RuntimeError('PRIOR_OWNER_INTENT_INSPECT_NO_REPLAY')
        check=precheck();record('OWNER_R187_COORDINATED_INTENT.json',check)
    mini=original('R187_MINI_SOURCE_REPAIR.py'if continuation else'R187_MINI_OWNER_SWITCH_DRAFT.py')
    pub=original('R187_ORIGINAL_FORWARD_RECEIPT_READ.py')
    folder=folder if published else OUT
    frames=folder/'OWNER_R187_COORDINATED_PHASES.jsonl'
    def emit(line):
        raw=(line+chr(10)).encode()
        fd=os.open(frames,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'ab')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    phase='HUB_HELD_RESUME_REQUESTED'if continuation else'HUB_HOLD_REQUESTED';process=None
    try:
        stderr_path=folder/('OWNER_R187_HUB_RESUME.stderr'if continuation else'OWNER_R187_HUB_COORDINATE.stderr')
        append=pre_ready_resume or check.get('resume_existing')or reuse_publisher_intent
        if append and not pre_ready_resume:
            emit(json.dumps({'phase':'CONTINUE_INSPECTED_FAILED_START',
                'stderr_prior_bytes':stderr_path.stat().st_size if stderr_path.exists()else 0}))
        if reuse_publisher_intent:
            emit(json.dumps({'phase':('CONTINUE_ORIGINAL_HELD_PARTIAL_ATTEMPT'if check.get('partial_refresh')is not None
                else'ROOT_CONFIRMED_NO_EFFECT_SAME_INTENT'),'precheck':check}))
        with stderr_path.open('ab'if append else'xb')as errorlog:
            kwargs=({'expected_before_post_meta_sha256':check['hub']['meta_sha256']}
                if (not continuation or pre_ready_resume) and
                    check['hub'].get('current_predecessor_plan_sha256') is not None else{})
            if pre_ready_resume:kwargs['first_publication']=True
            process=subprocess.Popen(remote_argv('--resume'if continuation else'--adopt',**kwargs),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=errorlog)
            # The original hold may use stop=120s and API=180s; do not cut
            # the engineering session off before those bounded steps finish.
            raw=bytearray();until=time.monotonic()+600
            while not raw.endswith(bytes([10])):
                remaining=until-time.monotonic()
                if remaining<=0:raise RuntimeError('HUB_HOLD_OUTPUT_UNKNOWN_INSPECT')
                readable,_,_=select.select([process.stdout],[],[],remaining)
                if not readable:raise RuntimeError('HUB_HOLD_OUTPUT_UNKNOWN_INSPECT')
                chunk=os.read(process.stdout.fileno(),min(4096,200001-len(raw)))
                if not chunk:raise RuntimeError('HUB_HOLD_EOF_INSPECT')
                raw.extend(chunk)
                if len(raw)>200000:raise RuntimeError('HUB_HOLD_OUTPUT_BOUND')
            raw=bytes(raw)
            if not raw.endswith(bytes([10]))or len(raw)>200000:raise RuntimeError('HUB_HOLD_OUTPUT_BOUND')
            hold=json.loads(raw)
            refresh=check.get('healthy_refresh')
            initial_refresh=refresh is not None and not published
            public=check['hub']['public']if initial_refresh else None
            state='HUB_HELD_READY_FOR_EXISTING_MINI'if published else'HUB_HELD_READY_FOR_MINI'
            source=public['source_commit']if initial_refresh else check['hub']['source_commit']if published else SOURCE
            oldrun=public['old_run']if initial_refresh else check['hub']['old_run']if published else OLD_RUN
            child='child_quiet'if published else'child_managing'
            receiver='intake_ready'if published else'api_candidate_loaded'
            observing=initial_refresh and not continuation and 'registered_rule' in refresh
            if observing:
                registered_observing_frame(hold,refresh,check)
            elif (hold['state']!=state or hold['source_commit']!=source or hold['old_run_id']!=oldrun
                or not all(hold[k]is True for k in ['parent_stopped',child,'entries_closed','start_fence_armed',receiver])
                or published and hold.get('receiver_source_commit')!=check['hub']['receiver_source_commit']
                or initial_refresh and hold.get('receiver_source_commit')!=public['api_loaded_source_required_later']
                or published and hold.get('child_managing')is not False):
                raise RuntimeError('HUB_HOLD_NOT_CONFIRMED_INSPECT')
            phase='HUB_OBSERVING_BEFORE_PUBLICATION' if observing else 'HUB_HOLD_CONFIRMED'
            emit(raw.decode().rstrip())
            current=(not continuation or pre_ready_resume) and (
                check['hub'].get('current_predecessor_plan_sha256') is not None)
            # Reserve time for the last original read and delivery before the Hub deadline.
            publication_until=publication_deadline(hold,current=current)
            partial=check.get('partial_refresh')
            if partial is not None:
                confirmed_refresh_fee(partial,hold,budget_seconds=max(0,publication_until-time.monotonic()))
                result=mini['partial_refresh_switch'](partial,b=original('R187_MINI_OWNER_SWITCH_DRAFT.py'),
                    pub=pub,consumed_digests=check['consumed_digests'],hub_paused_original=raw,
                    confirmed_hub_pause_sha256=sha(raw),emit=emit)
            elif refresh is not None:
                confirmed_refresh_fee(refresh,hold,budget_seconds=max(0,publication_until-time.monotonic()))
                switch=original('R187_MINI_OWNER_SWITCH_DRAFT.py')
                switch_report=emit
                if pre_ready_resume:
                    before={row['digest'] for row in check['forward_outbox_before']['rows']}

                    def switch_report(line):
                        emit(line)
                        if json.loads(line).get('phase')=='OLD_CORE_STOPPED':
                            check_stopped_forward_outbox(switch,refresh['profile'],before)
                if observing:
                    result=switch_observing_publisher(switch,refresh,raw,emit)
                else:
                    result=switch['mini_switch'](refresh['preflight'],refresh=refresh['profile'],
                        hub_paused_original=raw,confirmed_hub_pause_sha256=sha(raw),emit=switch_report)
            else:
                result=(check['mini']if published else mini['repair'](check['mini'],emit=emit)if continuation else
                    mini['mini_switch'](check['mini'],hub_paused_original=raw,confirmed_hub_pause_sha256=sha(raw),emit=emit))
            phase='EXISTING_MINI_WAIT_ORIGINAL_RECEIPT'if published else'MINI_SWITCHED_WAIT_ORIGINAL_RECEIPT'
            before=check['consumed_digests']if published else[r['digest']for r in check['forward_outbox_before']['rows']]
            remaining=publication_until-time.monotonic()
            if remaining<=0:raise RuntimeError('PUBLICATION_BUDGET_EXHAUSTED_INSPECT_ORIGINAL_OUTBOX')
            paper_config = (partial or refresh or {}).get('paper_forward_config_sha256')
            options = {'paper_config_sha256': paper_config} if paper_config is not None else {}
            receipt=pub['wait_original_unique_receipt'](
                result['new_container_id'],before,deadline_seconds=remaining,**options)
            record('OWNER_R187_ORIGINAL_FORWARD_RECEIPT.json',receipt,folder=folder)
            if current and time.monotonic()>=publication_until:
                raise RuntimeError('PUBLICATION_BUDGET_EXHAUSTED_INSPECT_ORIGINAL_OUTBOX')
            packet={k:receipt[k]for k in ['digest','receipt_id','archive_sha256','expires_at']}
            process.stdin.write((json.dumps(packet)+chr(10)).encode());process.stdin.flush();process.stdin.close();process.stdin=None
            phase='EXACT_PACKAGE_HUB_PREPARE_COMMIT_REQUESTED'
            answer,_=process.communicate(timeout=900)
            emit(answer.decode('utf-8','replace').rstrip())
            if process.returncode:raise RuntimeError('HUB_FINAL_RESULT_UNKNOWN_INSPECT')
            loaded=json.loads(answer)
            if loaded['state']!='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM':raise RuntimeError('NEW_LOAD_NOT_CONFIRMED')
            record('OWNER_R187_COORDINATED_RESULT.json',loaded,folder=folder);print(json.dumps(loaded,ensure_ascii=False))
    except BaseException as error:
        emit(json.dumps({'state':'UNKNOWN_INSPECT_NO_REPLAY','last_phase':phase,'error':type(error).__name__+':'+str(error)},ensure_ascii=False))
        if process is not None and process.poll()is None:
            # Close the one engineering session; the original durable Hub fence
            # handles interruption. Never restart R150 or undo account state here.
            process.terminate()
        raise

def record_foreground_exit(error,phase):
    """Best-effort evidence; preserve the original exception and never retry."""
    try:
        record('OWNER_R187_FOREGROUND_EXIT_'+str(time.time_ns())+'.json',dict(
            state='OWNER_FOREGROUND_EXIT_INSPECT_NO_REPLAY',phase=phase,
            observed_at=datetime.now(timezone.utc).isoformat(),
            caller_sha256=sha(Path(__file__).read_bytes()),exception=type(error).__name__,
            readonly_failure=getattr(error,'readonly_failure',None),
            financial_effect='UNKNOWN_INSPECT_ORIGINAL_PHASES'if phase=='ADOPT_STARTED'else'NONE_BEFORE_ADOPT'))
    except BaseException as receipt_error:
        try:
            print(json.dumps(dict(state='OWNER_FOREGROUND_EXIT_RECEIPT_NOT_WRITTEN',
                exception=type(receipt_error).__name__)),file=sys.stderr,flush=True)
        except BaseException:pass  # Even a closed stderr must not replace the original failure.


if __name__=='__main__':
    if sys.argv[1:]==['--precheck']:print(json.dumps(precheck(),ensure_ascii=False))
    elif sys.argv[1:]==['--resume-precheck']:print(json.dumps(resume_precheck(),ensure_ascii=False))
    elif sys.argv[1:]==['--resume']:
        with mini_maintenance_fence():adopt(continuation=True)
    elif not sys.argv[1:]:
        phase='WAIT_FLAT'
        try:
            wait_for_flat()
            phase='MAINTENANCE_FENCE'
            with mini_maintenance_fence():
                phase='ADOPT_STARTED'
                adopt()
        except BaseException as error:
            # A terminal exit is evidence, not permission to repeat an action.
            record_foreground_exit(error,phase)
            raise
    else:raise SystemExit('Use --precheck for readonly; no args is the explicit Owner adoption.')
