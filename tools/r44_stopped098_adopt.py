"""Main-only R44 fixed adoption helpers; inert import, no CLI and no remote IO.
Main must pin this module, authority_builder, forward prepare, and original
identity wrapper in a protected fixed-path driver. No call executes on import.
"""
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace
import hashlib,json,os,stat,subprocess

PARENT='qf-native-supervisor.service'
AUTH_NAMES=frozenset(('keyless_test_incident_target_profile.json',
 'keyless_test_incident_provider_descriptor_v1.json','keyless_test_incident_r3.json',
 'keyless_test_incident_provider_descriptor_v1.sha256','keyless_test_incident_r3.sha256'))
PROOF_NAMES=frozenset(('RESULT.json','PROBE_QUIESCENCE.json','NEW_NATIVE_CONFIG.json',
 'proof.network_effective.json','proof.namespace_filesystem.json','proof.quota_mount.json',
 'proof.runtime_physical_paths.json','proof.uid_permissions.json','proof.cgroup_limits.json'))
def need(ok,why):
    if not ok:raise ValueError(why)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def pin(raw):return {'bytes':len(raw),'sha256':sha(raw)}
def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'

def exclusive(path,raw,mode=0o600):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'wb')as f:
        os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def protected_directory(path,mode=None):
    p=Path(path);s=p.lstat()
    need(p.resolve(strict=True)==p and stat.S_ISDIR(s.st_mode)and s.st_uid==0
      and not s.st_mode&0o022 and(mode is None or stat.S_IMODE(s.st_mode)==mode),'PROTECTED_DIRECTORY')
    return p

def parent_argv(release):
    release=Path(release)
    need(release.parent==Path('/opt/quant-fabric/06_services/research-executor-v1/releases')
      and len(release.name)==40 and all(c in '0123456789abcdef'for c in release.name),'FIXED_PARENT_RELEASE')
    # Exact original stage05 flags/caps; only its obsolete PYTHONPATH is forwarded.
    return ['/usr/bin/systemd-run','--quiet','--unit='+PARENT,
      '--property=Type=simple','--property=Restart=no','--property=MemoryAccounting=yes',
      '--property=MemoryLimit=134217728','--property=MemoryMax=134217728','--property=MemorySwapMax=0',
      '--property=CPUAccounting=yes','--property=CPUQuota=25%','--property=TasksAccounting=yes',
      '--property=TasksMax=32','--property=NoNewPrivileges=yes','--property=ProtectHome=tmpfs',
      '--property=BindReadOnlyPaths=/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_PREPARE_TEST_ONCE_e1a8e484876a0c35147989d41d267f6c1ba29eb913fdd42ff210cd3dc5e86c14/NATIVE_PROFILE.json',
      '--property=LimitCORE=0','--property=UMask=0077','--property=StandardInput=null',
      '--','/usr/bin/env','-i','PATH=/usr/bin:/bin','LANG=C.UTF-8','PYTHONDONTWRITEBYTECODE=1',
      'PYTHONPATH='+str(release),'/opt/quant-fabric/06_services/freqtrade/venv/bin/python',
      '-B','-m','executor.freqtrade_native_supervisor','--supervise-fixed']

def existing_consumer(P,x):
    # Reuse original methods without __init__/Intake/schema initialization.
    return SimpleNamespace(directory=P.BASE,db=P.DB,
      connect=lambda:x.C.Consumer.connect(SimpleNamespace(db=P.DB)),
      _check_prepared=lambda r:x.C.Consumer._check_prepared(SimpleNamespace(directory=P.BASE,db=P.DB),r),
      _authoritative=lambda r:x.C.Consumer._authoritative(existing_consumer(P,x),r))

def prepared_row(P,x,statuses):
    rows=P.root_view(x)['tables']['runs']
    chosen=[r for r in rows if r['digest']==P.PACKAGE or r['run_id']==P.RUN]
    need(len(chosen)==1 and chosen[0]['digest']==P.PACKAGE and chosen[0]['run_id']==P.RUN
      and chosen[0]['status']in statuses,'STATUS_ONLY_UNKNOWN_OR_PARTIAL_TARGET')
    return chosen[0],x.P._json_sql(chosen[0]['record'])

def source_and_bundle(P,A,expected_spec_sha,identity_check,proof_pins,sdk_facts,signal_at):
    need(os.geteuid()==0 and callable(identity_check),'MAIN_ROOT_ORIGINAL_WRAPPER_REQUIRED')
    P.guard(identity_check,reserve_image=False);x=P.source(expected_spec_sha)
    need(set(proof_pins)==PROOF_NAMES and all(A.valid_pin(v)for v in proof_pins.values()),'EXACT_ACTUAL417_NINE_PINS')
    work=P.E/('R44_CLOSED_PROBE_ONCE_'+P.RUN[4:]);protected_directory(work,0o700)
    raw={n:P.read(work/n,expected=proof_pins[n])for n in PROOF_NAMES}
    result=P.parse(raw['RESULT.json']);cfg=P.parse(raw['NEW_NATIVE_CONFIG.json'])
    need(result['phase']=='REAL_COLD_SIX_PROOFS_ONLY_NOT_CONFIGURED_OR_STARTED'
      and result['package_sha256']==P.PACKAGE and result['run_id']==P.RUN
      and result['activation']is False and result['LIVE']is False
      and result['plan_sha256']==cfg['preflight']['plan_sha256']
      and result['proof_sha256']==cfg['limits']['local_preflight_sha256'],'ACTUAL_SUCCESSFUL417_NOT_PENDING')
    quiet=P.parse(raw['PROBE_QUIESCENCE.json'])
    need(quiet.get('LoadState')=='not-found'or(quiet.get('ActiveState')in('inactive','failed')
      and quiet.get('MainPID')=='0'and quiet.get('ControlPID','0')=='0'),'ACTUAL417_QUIESCENCE_RECEIPT')
    # Current kernel quiescence is sampled again, never inferred from receipt.
    probe='qf-r44-cold-'+P.RUN[4:]+'.service'
    q=subprocess.run(['/usr/bin/systemctl','show',probe,'--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'],
      capture_output=True,timeout=5,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
    need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'PROBE_STATUS_UNKNOWN')
    u=dict(line.split('=',1)for line in q.stdout.decode().splitlines()if'='in line)
    need((u.get('LoadState')=='not-found'or(u.get('ActiveState')in('inactive','failed')
      and u.get('MainPID')=='0'and u.get('ControlPID','0')=='0'))and not x.P._cgroup_members(probe),'STATUS_ONLY_PROBE_NOT_QUIET')
    row,record=prepared_row(P,x,('PREPARED','STARTING'))
    manifest,files=P.signed_package(x) # actual registered key, archive and exact signer payload
    diag=P.parse(files['evidence.json'])['diagnostic']
    window={'start':diag['window_start'],'end':diag['window_end'],
      'interval_seconds':diag['slot_minutes']*60,'signal_offset_seconds':60}
    for name,fingerprint in sdk_facts['sdk_files'].items():
        x.P.protected(Path(sdk_facts['sdk_root'])/name,2000000,pin=fingerprint)
    profile=P.read(P.WORK/'NATIVE_PROFILE.json',16384)
    bundle=A.build(baseline_raw=x.P.read_original_baseline(A.BASELINE_PIN['sha256']),
      reference_raw=x.P.fixed_copy(x.P.REFERENCE_NAME,A.REFERENCE_PIN),
      stop_raw=x.P.fixed_copy(x.P.RESULT_NAME,A.STOP_PIN),
      manifest_raw=P.read(x.release/'SOURCE_MANIFEST.json',expected=x.spec['release_manifest']),
      custody_raw=P.read(x.release/'SOURCE_CUSTODY_RECEIPT.json',expected=x.spec['source_custody_receipt']),
      record_raw=x.K.canonical(record),prepared_at=row['prepared_at'],profile_raw=profile,
      native_config_raw=raw['NEW_NATIVE_CONFIG.json'],archive_pin=P.ARCHIVE_PIN,
      sdk_facts=sdk_facts,signal_at=signal_at,strategy_window=window,
      proof_objects={n:P.parse(raw['proof.'+n+'.json'])for n in A.PROOFS},
      created_at=P.stamp(),ordinary_raw=P.read(x.release/'executor/account_native_ordinary.py',
        expected=x.spec['files']['executor/account_native_ordinary.py']))
    need(set(bundle['files'])==AUTH_NAMES,'ORIGINAL_FIVE_AUTHORITY_FILES_ONLY')
    return x,row,record,cfg,raw['NEW_NATIVE_CONFIG.json'],bundle

def installed(P,bundle,new_cfg):
    need(P.read(P.CONFIG)==new_cfg,'STATUS_ONLY_CONFIG_NOT_EXACT_NEW')
    control=protected_directory(Path(bundle['root_control']),0o555)
    for name,data in bundle['files'].items():need(P.read(control/name)==data,'STATUS_ONLY_AUTHORITY_CHANGED')
    return control

def initial_projection(P,x,row):
    reader=P.historical_reader(x);reader.old_quiet();reader.historical()
    P.original_projection(P.root_view(x),reader.ref['root_consumer_database'],prepared=row)
    reader.inventory_processes(set())
    need(x.P._unit(PARENT).get('LoadState')=='not-found'and not x.P._cgroup_members(PARENT),'STATUS_ONLY_PARENT_EXISTS')
    need(x.P._unit('qf-native-'+P.RUN+'.service').get('LoadState')=='not-found'
      and not x.P._cgroup_members('qf-native-'+P.RUN+'.service'),'STATUS_ONLY_TARGET_ALREADY_STARTED')

def install_once(P,x,row,bundle,new_cfg,work,identity_check):
    with P.locked():
        P.checks(x,identity_check,prepared=row);initial_projection(P,x,row)
        need(not os.path.lexists(work),'STATUS_ONLY_EXISTING_ADOPTION_WORK')
        control=protected_directory(Path(bundle['root_control']),0o555)
        need(all(not os.path.lexists(control/n)for n in AUTH_NAMES),'STATUS_ONLY_EXISTING_AUTHORITY')
        protected_directory(P.CONFIG.parent);old=P.read(P.CONFIG,expected=P.CFG_PIN)
        work.mkdir(mode=0o700)
        exclusive(work/'INSTALL.intent.json',encoded({'at':P.stamp(),'package_sha256':P.PACKAGE,
          'run_id':P.RUN,'old_native_config':pin(old),'new_native_config':pin(new_cfg),'authority':bundle['file_pins']}))
        for name,data in bundle['files'].items():
            exclusive(control/name,data)
            need(P.read(control/name)==data,'AUTHORITY_READBACK_FAILED_STATUS_ONLY')
        temp=P.CONFIG.parent/('native_runtime.r44.'+P.RUN[4:]+'.candidate.tmp')
        need(not os.path.lexists(temp),'STATUS_ONLY_EXISTING_CONFIG_TEMP')
        exclusive(temp,new_cfg)
        need(P.read(P.CONFIG,expected=P.CFG_PIN)==old,'STATUS_ONLY_EXACT_OLD_CONFIG_CAS_FAILED')
        os.replace(temp,P.CONFIG)
        fd=os.open(P.CONFIG.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
        installed(P,bundle,new_cfg)
        receipt={'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,
          'config':pin(new_cfg),'authority':bundle['file_pins'],'activation_files_installed':True,
          'child_started':False,'LIVE':False}
        exclusive(work/'INSTALL.receipt.json',encoded(receipt));return receipt
    # No P.locked is held when the next fixed driver invokes start_once.

def start_once(P,x,row,record,cfg,bundle,new_cfg,work,identity_check):
    installed(P,bundle,new_cfg);need(row['status']=='PREPARED','STATUS_ONLY_NO_START_RETRY')
    need(os.path.lexists(work/'INSTALL.receipt.json')and not os.path.lexists(work/'START.intent.json'),'STATUS_ONLY_START_ALREADY_ATTEMPTED')
    initial_projection(P,x,row)
    fresh=P.guard(identity_check,reserve_image=False)
    need(fresh['RAM']['MemAvailable']-cfg['limits']['memory_bytes']>=fresh['RAM']['MemTotal']//4,'ACTUAL_CHILD_RESERVE25')
    consumer=existing_consumer(P,x);native=x.N.NativeSupervisor(consumer,x.N.NativeLimits(**cfg['limits']))
    plan=native.plan(record);native._preflight(record,plan,cfg['preflight'])
    exclusive(work/'START.intent.json',encoded({'at':P.stamp(),'package_sha256':P.PACKAGE,
      'run_id':P.RUN,'record_sha256':sha(x.K.canonical(record)),'plan_sha256':plan['plan_sha256']}))
    # This original method alone takes single_bot.lock, calls incident.native_slot,
    # starts/verifies the closed child, and writes STARTING. No outer same lock.
    result=native.start_or_resume(record,local_preflight=cfg['preflight'])
    receipt={'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,
      'original_start_result':result,'loaded_verified':False,'LIVE':False}
    exclusive(work/'START.receipt.json',encoded(receipt));return receipt

def loaded_view(P,x,row,record,cfg,bundle,new_cfg,work):
    installed(P,bundle,new_cfg);need(row['status']=='STARTING','STATUS_ONLY_NOT_ORIGINAL_STARTING')
    need(os.path.lexists(work/'START.receipt.json'),'STATUS_ONLY_START_RECEIPT_MISSING')
    need(x.P._unit(PARENT).get('LoadState')=='not-found'and not x.P._cgroup_members(PARENT),'STATUS_ONLY_PARENT_ALREADY_EXISTS')
    consumer=existing_consumer(P,x)
    from executor.keyless_test_incident_v1 import load_optional
    incident=load_optional(consumer,record);need(incident is not None,'ORIGINAL_INCIDENT_NOT_LOADED')
    with x.P.readonly_db(P.DB,0,historical_quiet=True)as c:
        facts,_=incident.check(c,record,'view')
    gate=P.parse(P.read(P.BASE/P.PACKAGE/'control/entry_gate.json'))
    hb=P.parse(x.P.protected(P.BASE/P.PACKAGE/'state/guardian_heartbeat.json',50000,owner=65532))
    need(gate.get('new_entries_allowed')is False and hb.get('new_entries_allowed')is False,'CHILD_NOT_CLOSED')
    return {'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,
      'sampled_at':facts['sampled_at'],'target_record_config_loaded':facts['target_record_config_loaded'],
      'effective_source_commit':facts['effective_source_commit'],'sdk_pins_verified':facts['sdk_pins_verified'],
      'history_tables':facts['history_tables'],'closed':True,'LIVE':False}

def parent_once(P,x,row,record,cfg,bundle,new_cfg,work,identity_check):
    need(not os.path.lexists(work/'PARENT.intent.json'),'STATUS_ONLY_PARENT_ALREADY_ATTEMPTED')
    loaded=loaded_view(P,x,row,record,cfg,bundle,new_cfg,work)
    native=x.N.NativeSupervisor(existing_consumer(P,x),x.N.NativeLimits(**cfg['limits']))
    native._preflight(record,native.plan(record),cfg['preflight'])
    fresh=P.guard(identity_check,reserve_image=False)
    need(fresh['RAM']['MemAvailable']-134217728>=fresh['RAM']['MemTotal']//4,'ORIGINAL_PARENT_RESERVE25')
    argv=parent_argv(x.release)
    exclusive(work/'PARENT.intent.json',encoded({'at':P.stamp(),'loaded':loaded,'argv':argv,'config':pin(new_cfg)}))
    need(P.read(P.CONFIG)==new_cfg and x.P._unit(PARENT).get('LoadState')=='not-found','STATUS_ONLY_PARENT_CHANGED_BEFORE_START')
    q=subprocess.run(argv,capture_output=True,timeout=20,
      env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
    exclusive(work/'PARENT.stdout',q.stdout);exclusive(work/'PARENT.stderr',q.stderr)
    need(q.returncode==0,'STATUS_ONLY_PARENT_RESULT_UNKNOWN_NO_RETRY')
    u=x.P._unit(PARENT);pid=int(u.get('MainPID','0'));birth=x.P._birth(pid)
    need(u.get('ActiveState')=='active'and u.get('Restart')=='no'and u.get('Transient')=='yes'
      and pid>1 and pid in x.P._cgroup_members(PARENT),'PARENT_KERNEL_IDENTITY_UNKNOWN')
    command=x.P._proc_read(Path('/proc')/str(pid)/'cmdline').rstrip(b'\0').split(b'\0')
    need(command==[b'/opt/quant-fabric/06_services/freqtrade/venv/bin/python',b'-B',b'-m',
      b'executor.freqtrade_native_supervisor',b'--supervise-fixed'],'PARENT_ACTUAL_COMMAND_MISMATCH')
    environ=x.P._proc_read(Path('/proc')/str(pid)/'environ').split(b'\0')
    need(('PYTHONPATH='+str(x.release)).encode()in environ,'PARENT_ACTUAL_SOURCE_MISMATCH')
    # Read-only original kernel verifier with the original 128MiB/25%/32 caps.
    x.N.NativeSupervisor._cgroup(SimpleNamespace(limits=replace(native.limits,memory_bytes=134217728,
      cpu_millis=250,pids=32)),pid,'/system.slice/'+PARENT)
    need(x.P._birth(pid)==birth,'PARENT_PID_REUSED')
    receipt={'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,'observer':u,
      'pid':pid,'birth':birth,'source_commit':x.spec['source_commit'],'loaded_before_parent':loaded,
      'RUNNING_claimed':False,'completed_rounds_claimed':0,'LIVE':False}
    exclusive(work/'PARENT.receipt.json',encoded(receipt));return receipt

def run(mode,P,A,expected_spec_sha,identity_check,proof_pins,sdk_facts,signal_at):
    need(mode in('build','install','start','loaded','parent'),'FIXED_MODE_ONLY')
    x,row,record,cfg,new_cfg,bundle=source_and_bundle(P,A,expected_spec_sha,identity_check,proof_pins,sdk_facts,signal_at)
    work=P.E/('R44_NATIVE_ADOPTION_ONCE_'+P.RUN[4:])
    if mode=='build':return {'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,
      'authority':bundle['file_pins'],'native_config':pin(new_cfg),'installed':False,'LIVE':False}
    if mode=='install':return install_once(P,x,row,bundle,new_cfg,work,identity_check)
    protected_directory(work,0o700)
    if mode=='start':return start_once(P,x,row,record,cfg,bundle,new_cfg,work,identity_check)
    if mode=='loaded':return loaded_view(P,x,row,record,cfg,bundle,new_cfg,work)
    return parent_once(P,x,row,record,cfg,bundle,new_cfg,work,identity_check)


# Filled only after a real future signed TEST arrives. No caller/config target.
FORWARD_AFTER_STOPPED098_PACKAGE='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'

def _forward_cas_files(P,work,old,new,order):
    """Exact six-file CAS, original single_bot lock held by caller.
    Not an atomic six-file transaction. The parent and both children must be
    quiet; activation .sha256 files are published last. Any partial result is
    status-only and cannot authorize an automatic retry, start or rollback.
    """
    need(set(old)==set(new)==set(order)and len(order)==6,'FORWARD_EXACT_SIX_FILES')
    need(not os.path.lexists(work),'FORWARD_EXISTING_WORK_STATUS_ONLY')
    for path in order:need(P.read(path)==old[path],'FORWARD_EXACT_OLD_PREIMAGE')
    work.mkdir(mode=0o700)
    # Persist the archive directory entry before touching any authority file.
    # Syncing work alone cannot preserve its parent entry across a crash.
    fd=os.open(work.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    for i,path in enumerate(order):exclusive(work/('BEFORE.'+str(i)),old[path])
    exclusive(work/'INSTALL.intent.json',encoded({'at':P.stamp(),'before':{str(k):pin(v)for k,v in old.items()},
      'after':{str(k):pin(v)for k,v in new.items()},'complete_original_files_archived':True,
      'mode':'FIXED_STOPPED098_TO_ONE_FUTURE_TEST','child_started':False,'LIVE':False}))
    try:
        for i,path in enumerate(order):
            tmp=path.with_name(path.name+'.stopped098-forward.tmp')
            need(not os.path.lexists(tmp),'FORWARD_PARTIAL_TEMP_STATUS_ONLY');exclusive(tmp,new[path])
        for path in order:
            need(P.read(path)==old[path],'FORWARD_CHANGED_BEFORE_REPLACE')
            os.replace(path.with_name(path.name+'.stopped098-forward.tmp'),path)
            fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:os.fsync(fd)
            finally:os.close(fd)
            need(P.read(path)==new[path],'FORWARD_REPLACEMENT_READBACK')
    except BaseException as exc:
        if not os.path.lexists(work/'FAILURE.json'):
            exclusive(work/'FAILURE.json',encoded({'reason':type(exc).__name__,'disposition':'STATUS_ONLY_NO_RETRY_NO_START_NO_ROLLBACK'}))
        raise

def forward_install_after_stopped098(P,A,expected_spec_sha,identity_check,proof_pins,sdk_facts,signal_at):
    """Fixed future install entry; never calls legacy install_once.
    Original source_and_bundle reads actual six-proof objects and signed target;
    the outer Main wrapper pins this helper and all P/A/source inputs.
    """
    target=FORWARD_AFTER_STOPPED098_PACKAGE
    need(type(target)is str and len(target)==64 and all(v in '0123456789abcdef'for v in target)
      and target!= '098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1'
      and P.PACKAGE==target,'FORWARD_ACTUAL_NEW_TARGET_NOT_BOUND')
    x,row,record,cfg,new_cfg,bundle=source_and_bundle(P,A,expected_spec_sha,identity_check,proof_pins,sdk_facts,signal_at)
    need(row['status']=='PREPARED'and record['package_sha256']==target and record['run_id']==P.RUN,'FORWARD_PREPARED_FUTURE_ONLY')
    control=Path(bundle['root_control']);need(control==x.P.CONTROL==P.OLD_CONTROL,'FORWARD_FIXED_OLD_CONTROL')
    work=P.E/('R44_FORWARD_AFTER_STOPPED098_'+P.RUN[4:])
    doc='keyless_test_incident_r3.json';desc='keyless_test_incident_provider_descriptor_v1.json'
    profile='keyless_test_incident_target_profile.json'
    with P.locked():
        P.checks(x,identity_check,prepared=row);initial_projection(P,x,row)
        ref=x.P.stopped098_reference();need(ref is not None,'FORWARD_EXACT_STOP_REFERENCE_REQUIRED')
        x.P.stopped098_fresh_guard(ref)
        # No parent or prospective child has been launched; a stopped old child
        # is checked by the fixed reference guard, never by generic UNVERIFIED.
        for name in(PARENT,'qf-native-'+P.RUN+'.service'):
            u=x.P._unit(name);need(u.get('LoadState')=='not-found'and not x.P._cgroup_members(name),'FORWARD_NO_ACTIVE_PARENT_OR_NEW_CHILD')
        state=P.BASE/P.PACKAGE/'state'
        need(all(not os.path.lexists(state/n)for n in('loaded_runtime.json','trades.dryrun.sqlite','entry_attempts.sqlite3','account_request.json')),
          'FORWARD_NEW_TARGET_MUST_BE_NEVER_STARTED')
        protected_directory(control,0o555)
        need(set(ref['original_authority'])==set(bundle['files'])==set(bundle['file_pins'])==AUTH_NAMES,'FORWARD_EXACT_AUTHORITY_NAMES')
        old={control/n:P.read(control/n,expected=ref['original_authority'][n])for n in AUTH_NAMES}
        old[P.CONFIG]=P.read(P.CONFIG,expected=ref['original_native_config'])
        need(all(pin(v)==bundle['file_pins'][n]for n,v in bundle['files'].items()),'FORWARD_NEW_SOURCE_PINS')
        document=P.parse(bundle['files'][doc]);descriptor=P.parse(bundle['files'][desc])
        need(document['target_record']==record and document['target_prepared_at']==row['prepared_at']
          and document['effective_source_commit']==descriptor['effective_source_commit']==x.spec['source_commit']
          and descriptor['native_config']==pin(new_cfg)and descriptor['release_manifest']==x.spec['release_manifest']
          and cfg['selected_package_sha256']==target and cfg['limits']['release_root']==str(x.release),
          'FORWARD_EXACT_FUTURE_AUTHORITY_CONFIG')
        need(sha(bundle['files'][profile])==record['native_profile_sha256'],'FORWARD_FUTURE_PROFILE_BINDING')
        for name in(doc,desc):need(bundle['files'][name.replace('.json','.sha256')]==(sha(bundle['files'][name])+'\n').encode(),'FORWARD_AUTHORITY_HASH_FILE')
        native=x.N.NativeSupervisor(existing_consumer(P,x),x.N.NativeLimits(**cfg['limits']))
        native._preflight(record,native.plan(record),cfg['preflight'])
        before=P.root_view(x)
        order=[control/profile,control/doc,control/desc,P.CONFIG,control/desc.replace('.json','.sha256'),control/doc.replace('.json','.sha256')]
        new={control/n:raw for n,raw in bundle['files'].items()};new[P.CONFIG]=new_cfg
        try:
            _forward_cas_files(P,work,old,new,order)
            installed(P,bundle,new_cfg);need(P.root_view(x)==before,'FORWARD_ROOT_BOOKS_CHANGED')
            from executor.keyless_test_incident_v1 import load_optional
            incident=load_optional(existing_consumer(P,x),record);need(incident is not None,'FORWARD_NEW_INCIDENT_NOT_LOADED')
            with x.P.readonly_db(P.DB,0,historical_quiet=True)as c:
                others=c.execute("SELECT run_id FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>? LIMIT 3",(P.RUN,)).fetchall()
                incident.native_slot(c,record,others)
            result={'at':P.stamp(),'package_sha256':target,'run_id':P.RUN,'authority':bundle['file_pins'],
              'config':pin(new_cfg),'old_reference_preserved':True,'old_status_and_books_unchanged':True,
              'child_started':False,'LIVE':False}
            exclusive(work/'INSTALL.receipt.json',encoded(result));return result
        except BaseException as exc:
            if os.path.lexists(work)and not os.path.lexists(work/'FAILURE.json'):
                exclusive(work/'FAILURE.json',encoded({'reason':type(exc).__name__,'disposition':'STATUS_ONLY_NO_RETRY_NO_START_NO_ROLLBACK'}))
            raise
