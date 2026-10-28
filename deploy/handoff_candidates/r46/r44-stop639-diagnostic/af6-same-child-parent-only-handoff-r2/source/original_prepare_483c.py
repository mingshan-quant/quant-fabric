"""One fixed Main-only PREPARED operation; no CLI, strategy/service start or activation.
Import is inert. FROZEN_INPUTS must be exact Main-custodied source facts, not booleans.
No recovery by repeating prepare: any existing work/target is STATUS_ONLY.
"""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import ast, fcntl, hashlib, importlib, json, os, re, sqlite3, stat, subprocess, sys

R=Path('/opt/quant-fabric')
E=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
STAGE=E/'r44-test-preparation-source-098a8cd45eab703d'
WORK=E/'R44_PREPARE_TEST_ONCE_098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1'
BASE=R/'14_ledgers/research_consumer_v1'
DB=BASE/'consumer.sqlite3'
INTAKE=R/'14_ledgers/research_intake_v1/intake.sqlite3'
CONFIG=R/'09_configs/research_executor_v1/native_runtime.json'
RELEASES=R/'06_services/research-executor-v1/releases'
PY=R/'06_services/freqtrade/venv/bin/python'
PACKAGE='098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1'
RUN='dry-ac32f847c3bac35c295d131eb651bb25'
OLD='11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7'
OLD_CONTROL=BASE/OLD/'control'
PRODUCER='local-01-qfthin'
PUBKEY='75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26'
SCOPE='["TEST","binance","qfthin-binance-test"]'
CAP=128*1024**2
RESERVE=64*1024**2
UID=65532
CFG_PIN={'bytes':3523,'sha256':'1a2f4178d64d2b2c045bf710efbe06b362a42867914f2f94992811909c82de1c'}
ARCHIVE_PIN={'bytes':2579,'sha256':'cb15b14c0167948c2ebe4d7962dbfc1a0f10ed8e8aff259fcdd74f18c6869f4b'}
MANIFEST_PIN={'bytes': 802, 'sha256': '7f21a6af534655ba1987af496961bac02852634029289c55e1fe7e8b536617af'}
REFERENCE_PIN={'bytes':73254,'sha256':'49c13d458f4ee1faed4a046b2088ca8e72fe451977ba36616515b2cb9af9da16'}
BASELINE_PIN={'bytes':214559,'sha256':'b063689a515b7ef64b685acf04ac2899f8a8169d83a8e6df1ad7b510fba7be78'}
RESULT_PIN={'bytes':421,'sha256':'bf48037662136d0543db409fa4a7413941ce76d1c520120ed3a3eab5ff29b784'}
HELPER_SHA='8a647008359cd4312d7b7fb8aa0c851cd3710372391e01187e6e0d0a7705d1ab'
SIGNER=R/'11_packages/research_intake_v1/68784b0abe7761005aea1be7116a232daf2dbc0b-r26/producer/eth_test_short_v3.py'
SIGNER_PIN={'bytes':10379,'sha256':'6fc64d72ea224799b2da060cc04e66c4d02066ce96e0b96bd568cbdd1951a1ac'}
SUPPORT=frozenset(('executor/__init__.py','executor/daily_probe_ctl.py','executor/daily_native_intents.py',
 'executor/daily_native_bridge.py','executor/account_native_client.py','executor/account_native_ordinary.py',
 'qf_daily_readonly_support.py'))
CHANGED=frozenset(('executor/account_gate_v1.py','executor/account_native_ordinary.py','executor/account_native_root.py',
 'executor/freqtrade_native_supervisor.py','executor/keyless_test_incident_v1.py','executor/keyless_test_incident_root_source_v1.py'))
BOOT={'bytes':28081,'sha256':'726c608661f6eb4e46cb8b71bc1dc171649f73d710c8404e3c84efed6fd0b51a'}
HEALTHY=('cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service',
 'quant-fabric-self-operating-daemon.service','hermes-gateway-cloud-hub.service')
ENV={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}

def need(ok,why):
    if not ok:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def pin(b):return {'bytes':len(b),'sha256':sha(b)}
def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'
def parse(raw):
    def pairs(rows):
        d={}
        for k,v in rows:need(k not in d,'DUPLICATE_JSON');d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:need(False,'NONFINITE_JSON'))
def now():return datetime.now(timezone.utc)
def stamp():return now().isoformat().replace('+00:00','Z')
def utc(v):
    need(type(v)is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)',v),'UTC_REQUIRED')
    return datetime.fromisoformat(v.replace('Z','+00:00'))
def valid_pin(v):
    return type(v)is dict and set(v)=={'bytes','sha256'}and type(v['bytes'])is int and 0<v['bytes']<=100000 and type(v['sha256'])is str and bool(re.fullmatch('[0-9a-f]{64}',v['sha256']))
def directory(p):
    p=Path(p);s=p.lstat()
    need(p.resolve(strict=True)==p and stat.S_ISDIR(s.st_mode)and s.st_uid==0 and not s.st_mode&0o022,'ROOT_PHYSICAL_DIRECTORY')
    return p
def read(p,cap=100000,owner=0,expected=None):
    p=Path(p);need(p.resolve(strict=True)==p,'PHYSICAL_FILE')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_uid==owner and s.st_nlink==1 and not s.st_mode&0o022 and 0<=s.st_size<=cap,'PROTECTED_FILE')
        raw=b''
        while len(raw)<=cap:
            b=os.read(fd,min(65536,cap+1-len(raw)))
            if not b:break
            raw+=b
        key=lambda st:(st.st_dev,st.st_ino,st.st_mode,st.st_uid,st.st_gid,st.st_nlink,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        need(len(raw)==s.st_size and key(s)==key(os.fstat(fd))==key(p.lstat()),'FILE_CHANGED_DURING_READ')
        if expected is not None:need(pin(raw)==expected,'EXACT_FILE_PIN')
        return raw
    finally:os.close(fd)
def exclusive(p,raw,mode=0o600):
    p=Path(p);need(p.is_relative_to(WORK)or p.is_relative_to(BASE/PACKAGE),'FIXED_NEW_T_WRITE_ONLY')
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode),'wb')as f:
        os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def event(name,value):exclusive(WORK/name,encoded(value))
@contextmanager
def locked():
    directory(BASE);read(BASE/'single_bot.lock',65536)
    fd=os.open(BASE/'single_bot.lock',os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
    finally:os.close(fd)

def validate_source_spec(spec,baseline):
    need(type(spec)is dict and set(spec)=={'kind','source_commit','release_manifest','source_custody_receipt','files'},'FIXED_SOURCE_SPEC')
    need(spec['kind']=='R41_483C_PREPARE_SOURCE_ONLY_NOT_ACTIVATION'and type(spec['source_commit'])is str and re.fullmatch('[0-9a-f]{40}',spec['source_commit']),'PENDING_MAIN_REAL_COMMIT')
    need(valid_pin(spec['release_manifest'])and valid_pin(spec['source_custody_receipt']),'PENDING_REAL_CUSTODY_PINS')
    files=spec['files'];need(type(files)is dict and set(files)==set(baseline)|CHANGED and len(files)==27,'EXACT27_MEMBERS')
    need(all(valid_pin(v)for v in files.values()),'PENDING_EXACT_SOURCE_BYTES')
    for n,p in baseline.items():
        if n not in CHANGED and n!='executor/freqtrade_bootstrap.py':need(files[n]==p,'IMMUTABLE_NATIVE25_CHANGED:'+n)
    need(files['executor/freqtrade_bootstrap.py']==BOOT,'EXACT_PR78_BOOTSTRAP')
    return spec

ROOT_SOURCE=None
def source(expected_spec_sha):
    global ROOT_SOURCE
    need(type(expected_spec_sha)is str and re.fullmatch('[0-9a-f]{64}',expected_spec_sha),'MAIN_FIXED_SPEC_PIN')
    raw=read(STAGE/'FROZEN_INPUTS.json');need(sha(raw)==expected_spec_sha,'MAIN_SPEC_CHANGED')
    base=parse(read(STAGE/'BASE_NATIVE25.json'))
    need(pin(encoded(base))==BASE25_CANONICAL_PIN,'BASE25_SOURCE_CHANGED')
    spec=validate_source_spec(parse(raw),base);release=RELEASES/spec['source_commit'];directory(release)
    m=parse(read(release/'SOURCE_MANIFEST.json',expected=spec['release_manifest']))
    need(type(m.get('files'))is dict and m['files']==spec['files'],'MANIFEST_EXACT27_BYTES')
    # The whole raw custody receipt is Main-pinned, no boolean can replace it.
    custody=read(release/'SOURCE_CUSTODY_RECEIPT.json',expected=spec['source_custody_receipt'])
    for n,p in spec['files'].items():
        directory((release/n).parent);read(release/n,expected=p)
    need(not any(n=='executor'or n.startswith('executor.')or n=='producer'or n.startswith('producer.')for n in sys.modules),'CLEAN_PROCESS_BEFORE_IMPORT')
    sys.dont_write_bytecode=True;sys.path.insert(0,str(release))
    P=importlib.import_module('executor.keyless_test_incident_root_source_v1')
    C=importlib.import_module('executor.freqtrade_consumer')
    K=importlib.import_module('producer.contract_v1')
    I=importlib.import_module('executor.intake_v1')
    N=importlib.import_module('executor.freqtrade_native_supervisor')
    for n,module in tuple(sys.modules.items()):
        if n.split('.')[0]not in('executor','producer'):continue
        p=Path(module.__file__).resolve();need(p.is_relative_to(release)and str(p.relative_to(release))in spec['files'],'IMPORTED_SOURCE_IDENTITY')
    ROOT_SOURCE=P
    return SimpleNamespace(spec=spec,release=release,P=P,C=C,K=K,I=I,N=N,source_spec_sha256=sha(raw),source_custody_sha256=sha(custody))

def support_payload(source_bytes,original_helper):
    need(sha(original_helper)==HELPER_SHA,'FIXED_ORIGINAL_READONLY_HELPER')
    need(SUPPORT-{'qf_daily_readonly_support.py'}<=set(source_bytes),'SIX_EXACT_SOURCE_SUPPORT_REQUIRED')
    return {n:original_helper if n=='qf_daily_readonly_support.py'else source_bytes[n]for n in sorted(SUPPORT)}
def support(x):
    original=read(RELEASES/'5759cbc94d5a63ab80e925f89b687e5f70f23731/derived_support/qf_daily_readonly_support.py')
    source_bytes={n:read(x.release/n,expected=x.spec['files'][n])for n in SUPPORT if n!='qf_daily_readonly_support.py'}
    payload=support_payload(source_bytes,original);out=x.release/'derived_support';directory(out)
    need({str(p.relative_to(out))for p in out.rglob('*.py')}==SUPPORT,'EXACT_SEVEN_SUPPORT_ONLY')
    for n,b in payload.items():need(read(out/n)==b,'DERIVED_SUPPORT_BYTES:'+n)
    return {n:sha(b)for n,b in payload.items()}

def disk_budget(available,*,reserve_image):
    need(type(available)is int and type(reserve_image)is bool and available>=(CAP if reserve_image else 0)+RESERVE,'ORIGINAL_NEW_IMAGE_OR_REMAINING_DISK_RESERVE')

def guard(identity_check,*,reserve_image=True):
    need(os.geteuid()==0 and callable(identity_check),'ORIGINAL_MAIN_ROOT_WRAPPER_REQUIRED')
    g=identity_check()
    need(type(g)is dict and g['identity']=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'},'EXACT_ROOT_IDENTITY')
    need(0<=(now()-utc(g['utc'])).total_seconds()<120,'FRESH_ORIGINAL_HEADER')
    need(sys.version_info[:2]==(3,11)and Path(sys.prefix)==R/'06_services/freqtrade/venv','ORIGINAL_FT_VENV')
    ram={k:int(v.split()[0])*1024 for k,v in (r.split(':',1)for r in Path('/proc/meminfo').read_text().splitlines())if k in('MemTotal','MemAvailable')}
    need((ram['MemAvailable']-672*1024**2)*4>=ram['MemTotal'],'ORIGINAL_RAM_RESERVE25_AFTER672')
    fs=os.statvfs(BASE);disk_budget(fs.f_bavail*fs.f_frsize,reserve_image=reserve_image)
    return g

def historical_reader(x):
    P=x.P
    old=P.parse(P.fixed_copy(P.BASELINE_NAME,BASELINE_PIN));ref=P.parse(P.fixed_copy(P.REFERENCE_NAME,REFERENCE_PIN))
    result=P.parse(P.fixed_copy(P.RESULT_NAME,RESULT_PIN))
    need(result['disposition']=='STOP_UNRECONCILED'and result['restore_authorized']is False,'ACTUAL_R3_STOP_NOT_RESTORE')
    need(ref['kind']=='ROOT_POSTSTOP_HISTORICAL_REFERENCE_ONLY_NOT_ADMISSION_OR_FRESH_SAMPLE'and ref['financial_admission']is False and ref['restore_authorized']is False,'REFERENCE386_SCOPE')
    need(ref['baseline351']==BASELINE_PIN and len(old['runs'])==6,'SIX_ORIGINAL_HISTORY')
    # Only read-only methods are reused; no provider activation or target admission is built.
    reader=object.__new__(P.RootProvider);reader.old=old;reader.ref=ref;reader.hids=set(old['runs']);reader.clock=P.now
    reader.history_refs={v['source']:v for v in ref['history_databases']}
    expected={str(BASE/v['run']['record']['package_sha256']/'state'/n)for v in old['runs'].values()for n in P.STATE_NAMES}
    need(len(reader.history_refs)==len(ref['history_databases'])==12 and set(reader.history_refs)==expected,'EXACT12_HISTORY_DBS')
    births={(int(pid),tick)for v in ref['old_exact_known_pid_births'].values()for pid,tick in v['known_pid_births'].items()}
    need(births==P.OLD_KERNEL,'EXACT_FOUR_OLD_KERNEL_IDENTITIES')
    return reader
def quiet_unit(u,members):
    need(u.get('LoadState')in('loaded','not-found')and u.get('ActiveState')in('inactive','failed')and u.get('MainPID')=='0'and u.get('ControlPID')=='0'and not members,'UNIT_NOT_QUIET')
    if u['LoadState']=='loaded':
        need(u.get('Restart')=='no'and u.get('Transient')=='yes'and all(u.get(k)==''for k in('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),'UNIT_RESTART_OR_DEPENDENCY')
def quiet(x,reader):
    reader.old_quiet();reader.inventory_processes(set())
    name='qf-native-supervisor.service';quiet_unit(x.P._unit(name),x.P._cgroup_members(name))
    # T must have neither a launched unit nor any cgroup writer.
    name='qf-native-'+RUN+'.service';quiet_unit(x.P._unit(name),x.P._cgroup_members(name))

def original_projection(logical,ref,*,prepared=None):
    need(logical['schema']==ref['schema'],'ROOT_SCHEMA_CHANGED')
    out={'schema':logical['schema'],'tables':{k:list(v)for k,v in logical['tables'].items()}}
    targets=[r for r in out['tables']['runs']if r['digest']==PACKAGE or r['run_id']==RUN]
    if prepared is None:need(not targets,'EXISTING_T_STATUS_ONLY')
    else:
        need(len(targets)==1 and targets[0]['digest']==PACKAGE and targets[0]['run_id']==RUN and targets[0]['status']=='PREPARED','EXACT_NEW_PREPARED_ROW')
        need(targets[0]==prepared,'NEW_ROW_CHANGED')
        out['tables']['runs'].remove(targets[0])
    if ROOT_SOURCE is not None and hasattr(ROOT_SOURCE,'inactive_projection'):out=ROOT_SOURCE.inactive_projection(out,ref)
    need(sha(encoded(out))==ref['POST_logical_sha256'],'ORIGINAL_FULL_ROOT_CHANGED')
    return targets[0]if targets else None
def root_view(x):
    with x.P.readonly_db(DB,0,historical_quiet=True)as c:return x.P.dump_connection(c)
def healthy(x):
    result={}
    for n in HEALTHY:
        q=subprocess.run(['/usr/bin/systemctl','show',n,'--no-pager','--property=ActiveState,MainPID,NRestarts'],capture_output=True,timeout=5,env=ENV)
        need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'HEALTHY_QUERY')
        u=dict(v.split('=',1)for v in q.stdout.decode().splitlines()if'='in v)
        need(u.get('ActiveState')=='active'and int(u['MainPID'])>1,'HEALTHY_SERVICE')
        result[n]={**u,'birth':x.P._birth(int(u['MainPID']))}
    w=parse(read(R/'14_ledgers/latest_node_state.json',300000))['workers']['local-01']
    need(w['worker_version']=='1.1.23.214'and 0<=(now()-utc(w['timestamp'])).total_seconds()<120,'ORIGINAL214_FRESH')
    result['214']={k:w[k]for k in('worker_version','worker_generation','runtime_pid')}
    return result

def signed_package(x):
    with x.P.readonly_db(INTAKE,0)as c:
        row=c.execute('SELECT producer,receipt,status,manifest,archive FROM packages WHERE digest=?',(PACKAGE,)).fetchone()
        key=c.execute('SELECT pubkey FROM producers WHERE producer=?',(PRODUCER,)).fetchone()
    need(row and row[:3]==(PRODUCER,'package-'+PACKAGE,'VERIFIED')and key==(PUBKEY,)and type(row[4])is bytes and pin(row[4])==ARCHIVE_PIN,'EXACT_ROOT389_INTAKE')
    m,files=x.I.unpack(row[4]);x.K.validate_manifest(m);x.K.verify(m,PUBKEY);x.I.validate_contents(m,files)
    need(x.K.canonical(m)==row[3]and pin(row[3])==MANIFEST_PIN and x.K.identity_hash(m)==PACKAGE and m['test']is True,'SIGNED_T_BINDING')
    tool=read(SIGNER,expected=SIGNER_PIN);tree=ast.parse(tool)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in{'z','strategy_source','payload'}]
    need(len(nodes)==3,'ORIGINAL_SIGNER_THREE_PURE_FUNCTIONS')
    from datetime import timedelta
    env={'datetime':datetime,'timedelta':timedelta,'timezone':timezone,'hashlib':hashlib,'json':json,'PRODUCER':PRODUCER,'CLASS':'QFDiagShort1mV3'}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'pinned_original_signer_payload_only','exec'),env)
    expected,payload=env['payload'](x.K.utc(m['generated_at']),x.K.utc('2026-10-26T13:30:00Z'),pair='ETH/USDT:USDT',version='3.0.0-r44-cost-20261026t1330z',slots=24)
    need(files==payload and {k:v for k,v in m.items()if k!='signature'}==expected,'FOUR_FILES_EXACT_ORIGINAL_TOOL')
    need(m['generated_at']=='2026-10-26T12:47:00Z'and m['expires_at']=='2026-11-03T12:47:00Z','SIGNED_EXPIRY_UNCHANGED')
    need(x.C.parameter_mode(files['params.json'],m['strategy_class'],files['strategy.py'])=='DEFAULTS','ORIGINAL_DEFAULTS')
    need('dry-'+sha((PACKAGE+':freqtrade2026.9:v1').encode())[:32]==RUN,'ORIGINAL_RUN_FORMULA')
    return m,files

def make_profile(commit,hids,support_sha,release):
    need(RUN not in hids and len(hids)==6 and len(set(hids))==6,'EXACT_LEGACY6_NOT_TARGET')
    need(set(support_sha)==SUPPORT,'EXACT_SUPPORT7_PROFILE')
    return {'schema_version':1,'environment':'TEST','exchange':'binance','account_id':'qfthin-binance-test',
      'source_commit':commit,'signal_ttl_seconds':60,'daily_diagnostic':False,'terminal_model_delete_v2':True,
      'legacy_run_ids':sorted(hids),'support_directory':str(release/'derived_support'),'support_sha256':support_sha}
def closed_gate(at):
    return {'schema_version':1,'package_sha256':PACKAGE,'run_id':RUN,'observed_at':at,'valid_until':at,
            'reconciliation':'UNKNOWN_OR_FAILED','new_entries_allowed':False}
def write_closed_gate(control,at):
    need(control==BASE/PACKAGE/'control','FIXED_NEW_CONTROL_ONLY')
    raw=encoded(closed_gate(at));exclusive(control/'entry_gate.json',raw,0o444);return raw

def target_absent():
    need(not os.path.lexists(BASE/PACKAGE),'TARGET_ORPHAN_STATUS_ONLY')

def checks(x,identity_check,*,prepared=None,expected_healthy=None,expected_old_gate_sha=None):
    g=guard(identity_check,reserve_image=prepared is None);read(CONFIG,expected=CFG_PIN);reader=historical_reader(x)
    quiet(x,reader);oldgate=read(OLD_CONTROL/'entry_gate.json');gview=parse(oldgate)
    need(gview.get('package_sha256')==OLD and gview.get('run_id')==x.P.OLD_RUN and gview.get('new_entries_allowed')is False,'OLD_GATE_MUST_REMAIN_CLOSED')
    if expected_old_gate_sha is not None:need(sha(oldgate)==expected_old_gate_sha,'OLD_GATE_CHANGED')
    current=root_view(x);original_projection(current,reader.ref['root_consumer_database'],prepared=prepared)
    reader.historical()
    m,files=signed_package(x);sp=support(x);h=healthy(x)
    if expected_healthy is not None:need(h==expected_healthy,'PROTECTED_SERVICES_CHANGED')
    # Double sampling protects the quiet/full-schema proof across the bounded read.
    quiet(x,reader);reader.historical()
    again=root_view(x);need(again==current,'ROOT_CHANGED_DURING_PREFLIGHT')
    read(CONFIG,expected=CFG_PIN)
    if prepared is None:target_absent()
    return {'guard':g,'reader':reader,'logical':current,'healthy':h,'manifest':m,'files':files,
      'old_gate_sha256':sha(oldgate),'profile':make_profile(x.spec['source_commit'],reader.hids,sp,x.release)}

def empty_volume(state):
    names={p.name for p in state.iterdir()};need(names<={'lost+found'},'NEW_STATE_HAS_CONTENT')
    if names:
        p=state/'lost+found';s=p.lstat()
        need(p.resolve(strict=True)==p and stat.S_ISDIR(s.st_mode)and s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o700 and not any(p.iterdir()),'LOSTFOUND_NOT_FILESYSTEM_METADATA')
def mount_layout(rows,state):
    matching=[line for line in rows if line.split(' - ',1)[0].split()[4]==str(state)]
    need(len(matching)==1,'EXACT_ONE_NEW_MOUNT')
    left,right=matching[0].split(' - ',1);opts=set(left.split()[5].split(','))
    need(right.split()[0]=='ext4'and {'noexec','nosuid','nodev'}<=opts,'ORIGINAL_EXT4_SANDBOX_MOUNT')
def mount_new_state(x):
    base=BASE/PACKAGE;state=base/'state';directory(base);directory(state)
    need(not os.path.ismount(state)and not any(state.iterdir()),'NEW_STATE_MOUNT_OR_CONTENT_STATUS_ONLY')
    fs=os.statvfs(base);need(fs.f_bavail*fs.f_frsize>=CAP+RESERVE,'IMAGE128_PLUS_DISK64')
    image=base/'state.ext4'
    fd=os.open(image,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:os.ftruncate(fd,CAP);os.fsync(fd)
    finally:os.close(fd)
    commands=[('MKFS',['/usr/sbin/mkfs.ext4','-q','-F','-m','0',str(image)],20),
      ('MOUNT',['/usr/bin/mount','-o','loop,nodev,nosuid,noexec',str(image),str(state)],15)]
    for phase,args,timeout in commands:
        event(phase+'.intent.json',{'at':stamp(),'argv':args,'single_attempt':True})
        q=subprocess.run(args,capture_output=True,timeout=timeout,env=ENV,close_fds=True)
        exclusive(WORK/(phase+'.stdout'),q.stdout);exclusive(WORK/(phase+'.stderr'),q.stderr)
        need(q.returncode==0,phase+'_FAILED_STATUS_ONLY')
    empty_volume(state);os.chown(state,UID,UID);os.chmod(state,0o700)
    control=base/'control';control.mkdir(mode=0o555);control.chmod(0o555)
    write_closed_gate(control,stamp())
    base.chmod(0o711);(base/'input').chmod(0o555);(base/'input/strategies').chmod(0o555)
    need(BASE.stat().st_mode&0o111==0o111,'ORIGINAL_PARENT_TRAVERSAL')
    mount_layout(Path('/proc/self/mountinfo').read_text().splitlines(),state)
    # Exact original quota method, no constructor/plan/start.
    x.N.NativeSupervisor._quota(SimpleNamespace(limits=SimpleNamespace(state_bytes=CAP)),state)
    need(state.stat().st_uid==UID and stat.S_IMODE(state.stat().st_mode)==0o700,'STATE_UID_MODE')
    need(control.stat().st_uid==0 and stat.S_IMODE(control.stat().st_mode)==0o555,'CONTROL_ROOT0555')
    gate=parse(read(control/'entry_gate.json'));need(gate['new_entries_allowed']is False and gate['run_id']==RUN,'NEW_GATE_CLOSED')
    code='from pathlib import Path;import json;b=Path('+repr(str(base))+');json.loads((b/"input/config.json").read_bytes());g=json.loads((b/"control/entry_gate.json").read_bytes());assert g["new_entries_allowed"] is False and g["run_id"]=='+repr(RUN)+';assert {p.name for p in (b/"state").iterdir()}<={"lost+found"}'
    q=subprocess.run(['/usr/bin/setpriv','--reuid=65532','--regid=65532','--clear-groups',str(PY),'-I','-B','-c',code],capture_output=True,timeout=10,env=ENV)
    need(q.returncode==0,'NEW_UID_PATH_ACCESS')
    return {'state_bytes_bound':CAP,'filesystem':'ext4','mount_options':['nodev','nosuid','noexec'],'uid':UID,'control_mode':'0555','gate':gate}

def prepare_once(x,identity_check):
    with locked():
        need(not os.path.lexists(WORK),'EXISTING_ATTEMPT_STATUS_ONLY')
        ctx=checks(x,identity_check);directory(E);WORK.mkdir(mode=0o700)
        try:
            event('INTENT.json',{'at':stamp(),'kind':'ONE_ORIGINAL_CONSUMER_PREPARE_ONLY','package':PACKAGE,'run_id':RUN,
             'source_spec_sha256':x.source_spec_sha256,'source_commit':x.spec['source_commit'],'guard':ctx['guard'],
             'old_scope_disposition':'STOP_UNRECONCILED_UNVERIFIED_HELD_PRESERVED','child_start':False,'cfg_change':False})
            exclusive(WORK/'NATIVE_PROFILE.json',encoded(ctx['profile']))
            exclusive(WORK/'ROOT_BEFORE.logical.json',encoded(ctx['logical']))
            exclusive(WORK/'OLD_NATIVE_CONFIG.raw',read(CONFIG,expected=CFG_PIN))
            oldgate=read(OLD_CONTROL/'entry_gate.json');need(sha(oldgate)==ctx['old_gate_sha256'],'OLD_GATE_CHANGED_BEFORE_CUSTODY');exclusive(WORK/'OLD_ENTRY_GATE.raw',oldgate)
            backup=WORK/'consumer.before_prepare.sqlite3'
            fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);os.close(fd)
            with x.P.readonly_db(DB,0,historical_quiet=True)as source_db,closing(sqlite3.connect(backup))as out:
                source_db.backup(out);need(out.execute('PRAGMA quick_check').fetchone()==('ok',),'BACKUP_QUICK_CHECK')
                need(x.P.dump_connection(out)==ctx['logical'],'BACKUP_FULL_LOGICAL')
            fd=os.open(backup,os.O_RDONLY|os.O_NOFOLLOW)
            try:os.fsync(fd)
            finally:os.close(fd)
            # No prior T, no changed old facts, no new process between custody and the call.
            checks(x,identity_check,expected_healthy=ctx['healthy'],expected_old_gate_sha=ctx['old_gate_sha256'])
            class ReadonlyIntake:
                def connect(self):
                    # Original package ledger exists; no constructor/schema writes.
                    read(INTAKE,160000000)
                    c=sqlite3.connect(INTAKE.as_uri()+'?mode=ro',uri=True,timeout=2)
                    c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');return c
                def key(self,producer):
                    need(producer==PRODUCER,'ONLY_FIXED_PRODUCER')
                    with closing(self.connect())as c:value=c.execute('SELECT pubkey FROM producers WHERE producer=?',(producer,)).fetchone()
                    need(value==(PUBKEY,),'REGISTERED_KEY_CHANGED');return value[0]
            event('CONSUMER_PREPARE.intent.json',{'at':stamp(),'package_sha256':PACKAGE,'run_id':RUN,'resume_allowed':False})
            consumer=x.C.Consumer(ReadonlyIntake(),BASE)
            result=consumer.prepare(PACKAGE,native_profile=WORK/'NATIVE_PROFILE.json')
            need(result.get('resumed')is False and result['run_id']==RUN,'UNEXPECTED_RESUME_STATUS_ONLY')
            after=root_view(x);targets=[r for r in after['tables']['runs']if r['digest']==PACKAGE or r['run_id']==RUN]
            need(len(targets)==1,'NEW_ROW_MISSING_STATUS_ONLY');row=targets[0]
            original_projection(after,ctx['reader'].ref['root_consumer_database'],prepared=row)
            record=x.P._json_sql(row['record']);consumer._check_prepared(record)
            need(record['native_profile_sha256']==sha(read(WORK/'NATIVE_PROFILE.json'))and record['account_gate_scope']['legacy_run_ids']==sorted(ctx['reader'].hids)
              and record['account_gate_scope']['signal_ttl_seconds']==60 and record['account_gate_scope']['live_enabled']is False,'NEW_PROFILE_BINDING')
            event('CONSUMER_COMMITTED.json',{'at':stamp(),'row':row,'record_sha256':sha(x.K.canonical(record)),'prepared_at':row['prepared_at']})
            # Original finite ext4 path. Failure after commit is PREPARED+partial only.
            layout=mount_new_state(x);layout['actual_kernel']=target_filesystem_status(x)
            end=checks(x,identity_check,prepared=row,expected_healthy=ctx['healthy'],expected_old_gate_sha=ctx['old_gate_sha256'])
            exclusive(WORK/'ROOT_AFTER.logical.json',encoded(end['logical']))
            outcome={'at':stamp(),'kind':'PREPARED_QUOTA_CLOSED_ONLY_NOT_STARTED','source_commit':x.spec['source_commit'],
              'package_sha256':PACKAGE,'run_id':RUN,'prepared_at':row['prepared_at'],'record_sha256':sha(x.K.canonical(record)),
              'native_profile_sha256':record['native_profile_sha256'],'layout':layout,'old_cfg_sha256':CFG_PIN['sha256'],
              'old_full_schema_preserved':True,'old_status_UNVERIFIED_and_HELD50_preserved':True,
              'start':False,'activation':False,'financial_admission':False,'LIVE':False}
            event('RESULT.json',outcome);return outcome
        except BaseException as e:
            if not os.path.lexists(WORK/'FAILURE.json'):
                event('FAILURE.json',{'at':stamp(),'type':type(e).__name__,'reason':str(e)[:1000],
                  'disposition':'STATUS_ONLY_NO_RESUME_NO_CLEANUP_NO_RETRY','restore_authorized':False})
            raise

def target_filesystem_status(x):
    # Bounded reads only. Unknown/partial objects are reported, never repaired.
    base=BASE/PACKAGE;out={'present':os.path.lexists(base),'image':None,'mountinfo':[],'control_gate':None}
    if not out['present']:return out
    for rel in ('state.ext4','state','control','input'):
        p=base/rel
        if not os.path.lexists(p):out[rel]={'present':False};continue
        s=p.lstat();out[rel]={'present':True,'physical':p.resolve(strict=True)==p,'uid':s.st_uid,'gid':s.st_gid,
          'mode':stat.S_IMODE(s.st_mode),'nlink':s.st_nlink,'bytes':s.st_size,'type':stat.S_IFMT(s.st_mode)}
    state=base/'state'
    rows=[r for r in Path('/proc/self/mountinfo').read_text().splitlines()if r.split(' - ',1)[0].split()[4]==str(state)]
    out['mountinfo']=rows
    if rows:
        mount_layout(rows,state)
        image=base/'state.ext4';s=image.lstat()
        need(image.resolve(strict=True)==image and stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1
          and stat.S_IMODE(s.st_mode)==0o600 and s.st_size==CAP,'MOUNTED_IMAGE_IDENTITY')
        source=rows[0].split(' - ',1)[1].split()[1]
        need(re.fullmatch(r'/dev/loop[0-9]+',source),'ACTUAL_LOOP_SOURCE')
        backing=Path('/sys/block')/Path(source).name/'loop/backing_file'
        value=backing.read_text().strip();need(value==str(image),'ACTUAL_LOOP_BACKING_FILE')
        out['image']={'loop_source':source,'kernel_backing_file':value,'bytes':s.st_size}
        x.N.NativeSupervisor._quota(SimpleNamespace(limits=SimpleNamespace(state_bytes=CAP)),state)
    gate=base/'control/entry_gate.json'
    if os.path.lexists(gate):
        raw=read(gate);out['control_gate']={**pin(raw),'raw_text':raw.decode(),'body':parse(raw)}
    return out

def status(x):
    with locked():
        read(CONFIG,expected=CFG_PIN);reader=historical_reader(x);quiet(x,reader)
        value=root_view(x);targets=[r for r in value['tables']['runs']if r['digest']==PACKAGE or r['run_id']==RUN]
        # Report partial T without falsely calling it PREPARED success.
        old={'schema':value['schema'],'tables':{k:list(v)for k,v in value['tables'].items()}}
        old['tables']['runs']=[r for r in old['tables']['runs']if r not in targets]
        if ROOT_SOURCE is not None and hasattr(ROOT_SOURCE,'inactive_projection'):old=ROOT_SOURCE.inactive_projection(old,reader.ref['root_consumer_database'])
        need(sha(encoded(old))==reader.ref['root_consumer_database']['POST_logical_sha256'],'ORIGINAL_STATE_CHANGED_STATUS_REJECT')
        reader.historical()
        events={}
        if WORK.exists():
            directory(WORK)
            for p in sorted(WORK.glob('*.json')):
                raw=read(p,16000000);events[p.name]={**pin(raw),'raw_text':raw.decode()if len(raw)<=100000 else None,'full_original_path':str(p)}
        base=BASE/PACKAGE;paths=[]
        if os.path.lexists(base):
            directory(base);paths=[str(p.relative_to(base))for p in base.rglob('*')]
            need(len(paths)<=128,'TARGET_STATUS_BOUND')
        return {'at':stamp(),'kind':'READONLY_STATUS_NOT_RETRY','target_rows':targets,'target_paths':paths,
          'events':events,'target_filesystem':target_filesystem_status(x),'old_full_schema_preserved':True,'restore_authorized':False,'LIVE':False}

def main(mode,expected_spec_sha256,identity_check):
    need(mode in('preflight','prepare','status'),'ONLY_PREPARE_READ_MODES')
    guard(identity_check,reserve_image=mode!='status');x=source(expected_spec_sha256)
    if mode=='status':return status(x)
    if mode=='prepare':return prepare_once(x,identity_check)
    with locked():
        need(not os.path.lexists(WORK),'EXISTING_ATTEMPT_STATUS_ONLY')
        c=checks(x,identity_check)
        return {'at':stamp(),'kind':'READONLY_PREPARATION_PREFLIGHT_NOT_ADMISSION','target_absent':True,
          'source_commit':x.spec['source_commit'],'old_full_schema_preserved':True,'profile':c['profile'],
          'healthy':c['healthy'],'LIVE':False,'execute_rechecks_every_gate':True}

# This constant is the canonical original native-e73025 file map, not whole Git HEAD.
BASE25_CANONICAL_PIN={'bytes': 3105, 'sha256': 'a576f6fb3af35449113a4a0b5b500c9be0de5b266afb0fed7bba4971144fc281'}
