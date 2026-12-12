"""Fixed one-incident Root fact reader; default OFF, no CLI or writer.
Missing Main descriptor/provider pins are not facts. Tests inject only private
filesystem/kernel fixtures. This module imports no live Freqtrade ORM/Wallet.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import hashlib, importlib, json, os, re, sqlite3, stat, subprocess, sys, time

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'14_ledgers/research_consumer_v1'
RELEASES=ROOT/'06_services/research-executor-v1/releases'
NATIVE_CONFIG=ROOT/'09_configs/research_executor_v1/native_runtime.json'
OLD_PACKAGE='11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7'
OLD_RUN='dry-d1e7d07a8095bf19bd6b7429699bae85'
CONTROL=BASE/OLD_PACKAGE/'control'
BASELINE_SHA='b063689a515b7ef64b685acf04ac2899f8a8169d83a8e6df1ad7b510fba7be78'
RESULT_SHA='bf48037662136d0543db409fa4a7413941ce76d1c520120ed3a3eab5ff29b784'
# Forward reviewed source may set only this fixed NAME, not caller paths or flags.
# Root-owned pin bytes are separate to avoid descriptor <-> provider hash cycles.
DESCRIPTOR_PIN_NAME='keyless_test_incident_provider_descriptor_v1.sha256'
DESCRIPTOR_NAME='keyless_test_incident_provider_descriptor_v1.json'
PIN_NAME='keyless_test_incident_provider_descriptor_v1.sha256'
BASELINE_NAME='keyless_test_incident_baseline351.json'
RESULT_NAME='keyless_test_incident_stop380_RESULT.json'
OLD_CONFIG_NAME='keyless_test_incident_old_native_config.json'
TARGET_PROFILE_NAME='keyless_test_incident_target_profile.json'
REFERENCE_NAME='keyless_test_incident_reference386.json'
REFERENCE_PIN={'bytes':73254,'sha256':'49c13d458f4ee1faed4a046b2088ca8e72fe451977ba36616515b2cb9af9da16'}
OLD_KERNEL={(2977837,161995952),(2967628,161686019),(2967636,161686044),(2967637,161686050)}
SOURCE_MEMBERS=frozenset((
'executor/__init__.py','executor/account_gate_v1.py','executor/account_native_client.py',
'executor/account_native_ordinary.py','executor/account_native_root.py','executor/cost_quote_runtime_v2.py',
'executor/cost_window_seal_v1.py','executor/daily_native_bridge.py','executor/daily_native_ctl.py',
'executor/daily_native_intents.py','executor/daily_probe_ctl.py','executor/freqtrade_bootstrap.py',
'executor/freqtrade_consumer.py','executor/freqtrade_native_supervisor.py','executor/freqtrade_supervisor.py',
'executor/intake_v1.py','executor/native_prepare_profile.py','executor/rejected_retention_v1.py',
'executor/source_frozen_parameters.py','producer/__init__.py','producer/contract_v1.py',
'producer/cost_quote_units_v2.py','producer/cost_quote_window_v2.py','producer/summary_v2.py',
'tools/build_input_support.py','executor/keyless_test_incident_v1.py',
'executor/keyless_test_incident_root_source_v1.py'))
SDK_EXTRA=frozenset(('main.py','configuration/configuration.py','enums/runmode.py'))
STAGES=frozenset(('native_slot','view','reserve','begin_submit','revalidate'))
STATE_NAMES=('trades.dryrun.sqlite','entry_attempts.sqlite3')
SCOPE='["TEST","binance","qfthin-binance-test"]'
MAX_DB=160000000
PROPS=('LoadState','ActiveState','SubState','MainPID','ControlPID','ControlGroup','Restart',
'Transient','FragmentPath','SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure',
'PartOf','BindsTo','BoundBy','RequiredBy','WantedBy','ExecStart','Environment','User','Group',
'MemoryMax','MemoryLimit','MemorySwapMax','TasksMax','NoNewPrivileges')
WARM_PACKAGE='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'
WARM_RUN='dry-2fb8de446a2c0d00ea8ef5245642c9cf'
EXECUTION_SOURCE='89e20756a30d27443376825cf159ec69c0c97a81'
EXECUTION_MANIFEST={'bytes':5952,'sha256':'b64bf696a19af08dea6fecca038aa23473aadf7d2a17f3b84ee9f51de82729bc'}
WARM_REFERENCE_NAME='keyless_test_incident_warm7ef_health_v2.json'
WARM_FAILURE_GATE='keyless_test_incident_warm7ef_original_gate.json'
WARM_FAILURE_FAULT='keyless_test_incident_warm7ef_original_fault.json'
WARM_CHILD=(3090099,168926207,168926237)
WARM_LOADED='f6dbe55a0706f07ce8191e3c3e9698eb291699d1e7c9e36b1575f2c7964dbc71'
WARM_TYPED_ROW_SHA='db7f0525961d022d6d5629f3961944fa9e3a824aee3eb17d5eb766bc0238d53a'
WARM_ROOT_LOGICAL_SHA='49ab751900f4deb9e3b03b04b864c650708be94a6f0b2fb65154082eaafcea7a'
WARM_TARGET_LOGICAL_SHA={'entry_attempts.sqlite3':'a7496beed3005650dd06b461f434b591d9a1cc8a0efdab0ec2a8b80d2c1a3642','trades.dryrun.sqlite':'f66d4a20b3d98bd4ec436a9c52988554833276d86231e8fe6741e40ed3192fd8'}
WARM_FAILURE_GATE_PIN={'bytes':1694,'sha256':'050f34461bd7a23887a327f68eba0f4db0e12c492f031f3a7832909ad79982bc'}

class SourceError(ValueError): pass
def need(ok,why):
    if not ok:raise SourceError(why)
def now():return datetime.now(timezone.utc)
def utc(v):
    need(type(v)is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z',v),'source_UTC')
    return datetime.fromisoformat(v[:-1]+'+00:00')
def stamp(v):return v.isoformat().replace('+00:00','Z')
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def post_bytes(v):return canonical(v)+b'\n'
def parse(raw):
    def pairs(v):
        d={}
        for k,x in v:need(k not in d,'source_duplicate_JSON');d[k]=x
        return d
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in()).throw(SourceError('source_nonfinite')))
def _stat(s):return (s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
def protected(path,cap=50000,owner=0,pin=None,private=False,empty=False):
    p=Path(path);need(p.is_absolute() and p.resolve(strict=True)==p,'source_physical')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode)and s.st_uid==owner and s.st_nlink==1 and not s.st_mode&0o022
          and int(not empty)<=s.st_size<=cap and(not private or stat.S_IMODE(s.st_mode)==0o600),'source_protection')
        chunks=[];left=cap+1
        while left:
            b=os.read(fd,min(left,65536))
            if not b:break
            chunks.append(b);left-=len(b)
        raw=b''.join(chunks)
        need(len(raw)==s.st_size and _stat(s)==_stat(os.fstat(fd))==_stat(p.lstat()),'source_read_changed')
        if pin is not None:
            need(type(pin)is dict and set(pin)=={'bytes','sha256'} and len(raw)==pin['bytes'] and sha(raw)==pin['sha256'],'source_pin')
        return raw
    finally:os.close(fd)
def root_tree(path):
    p=Path(path);need(p.resolve(strict=True)==p and p.is_relative_to(ROOT),'source_Root_tree')
    for q in(p,*p.parents):
        if not q.is_relative_to(ROOT):break
        s=q.lstat();need(stat.S_ISDIR(s.st_mode)and s.st_uid==0 and not s.st_mode&0o022,'source_Root_directory')
def fixed_copy(name,pin):
    root_tree(CONTROL)
    return protected(CONTROL/name,16000000,pin=pin,private=True)
def read_original_baseline(expected_sha):
    need(expected_sha==BASELINE_SHA,'source_fixed_baseline_only')
    return fixed_copy(BASELINE_NAME,{'bytes':214559,'sha256':BASELINE_SHA})
def _rows(c,sql,args=()):
    cur=c.execute(sql,args);names=[v[0]for v in cur.description]
    return [dict(zip(names,v))for v in cur.fetchall()]
def typed(v):
    if isinstance(v,bytes):return {'sqlite_blob_hex':v.hex()}
    if isinstance(v,float):need(v==v and abs(v)!=float('inf'),'source_nonfinite_SQL')
    return v
def dump_connection(c):
    # Same canonical algorithm as the already executed R3 POST; no coercion.
    schema=_rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
    need(len(schema)<=128,'source_schema_bound');tables={}
    for row in schema:
        if row['type']!='table':continue
        n=row['name'];need(re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',n),'source_table_name')
        data=_rows(c,'SELECT * FROM "'+n+'" LIMIT 8193');need(len(data)<=8192,'source_table_bound')
        tables[n]=sorted([{k:typed(v)for k,v in r.items()}for r in data],key=post_bytes)
    value={'schema':schema,'tables':tables};need(len(post_bytes(value))<=16000000,'source_logical_bound')
    return value
def logical_pins(value):
    return {'schema_sha256':sha(post_bytes(value['schema'])),
            'tables_sha256':{k:sha(post_bytes(v))for k,v in value['tables'].items()}}
@contextmanager
def readonly_db(path,owner,*,historical_quiet=False):
    """No new DB/sidecar. Immutable only for proved quiet history with no WAL."""
    p=Path(path);protected(p,MAX_DB,owner=owner)
    with p.open('rb')as f:header=f.read(32)
    need(header[:16]==b'SQLite format 3\0' and header[18:20]in(b'\1\1',b'\2\2'),'source_SQLite_header')
    wal=Path(str(p)+'-wal');shm=Path(str(p)+'-shm');immutable=False;before=None
    if header[18:20]==b'\2\2':
        if wal.exists():
            need(shm.exists(),'source_WAL_requires_existing_SHM')
            protected(wal,MAX_DB,owner=owner,empty=True);protected(shm,MAX_DB,owner=owner,empty=True)
        else:
            need(historical_quiet,'source_live_WAL_missing_no_creation')
            immutable=True;before=(protected(p,MAX_DB,owner=owner),_stat(p.stat()))
    else:
        need(not wal.exists()and not shm.exists()and not Path(str(p)+'-journal').exists(),'source_DELETE_sidecar_unknown')
    c=sqlite3.connect(p.as_uri()+('?mode=ro&immutable=1'if immutable else'?mode=ro'),uri=True,timeout=2)
    try:
        c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF')
        c.set_progress_handler(lambda:1,2000000);c.execute('BEGIN')
        yield c
    finally:
        c.close()
        if immutable:
            need(not wal.exists()and protected(p,MAX_DB,owner=owner)==before[0]
                 and _stat(p.stat())==before[1],'source_quiet_immutable_changed')
def _json_sql(v):
    if type(v)is dict and set(v)=={'sqlite_blob_hex'}:v=bytes.fromhex(v['sqlite_blob_hex'])
    return parse(v)if isinstance(v,(str,bytes))else v
def _pin_row(row):
    need(type(row)is dict and set(row)=={'bytes','sha256'}and type(row['bytes'])is int and row['bytes']>0
         and type(row['sha256'])is str and re.fullmatch('[0-9a-f]{64}',row['sha256']),'source_pin_schema')
    return row
def _unit(name):
    need(re.fullmatch(r'qf-native-(?:supervisor|dry-[0-9a-f]{32})\.service',name),'source_fixed_unit')
    q=subprocess.run(['/usr/bin/systemctl','show',name,'--all','--no-pager','--property='+','.join(PROPS)],
      capture_output=True,timeout=4,check=False,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
    need(q.returncode==0 and not q.stderr and len(q.stdout)<=100000,'source_unit_query')
    return dict(line.split('=',1)for line in q.stdout.decode().splitlines()if '='in line)
def _native_read_command(argv,**kwargs):
    show=(len(argv)==5 and argv[:2]==['/usr/bin/systemctl','show']
      and re.fullmatch(r'qf-native-dry-[0-9a-f]{32}\.service',argv[2])
      and argv[3].startswith('--property=')and argv[4]=='--no-pager')
    rules=(len(argv)==5 and argv[0]in('/usr/sbin/iptables','/usr/sbin/ip6tables')
      and argv[1:4]==['-w','3','-S']and re.fullmatch(r'OUTPUT|QF_[A-Z0-9_]{1,20}',argv[4]))
    need(show or rules,'source_read_command_only')
    kwargs['timeout']=min(kwargs.get('timeout',4),4)
    return subprocess.run(argv,**kwargs)
def _birth(pid,proc=Path('/proc')):
    return int((proc/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[19])
def _proc_read(p,cap=50000):
    with p.open('rb')as f:b=f.read(cap+1)
    need(len(b)<=cap,'source_proc_bound');return b
def _cgroup_members(unit,sysroot=Path('/sys/fs/cgroup')):
    # Missing unit cgroup may mean GC; missing/masked hierarchy is UNKNOWN.
    hierarchies=[]
    if (sysroot/'pids').is_dir():hierarchies.append(sysroot/'pids')
    if (sysroot/'cgroup.controllers').is_file():hierarchies.append(sysroot)
    need(hierarchies,'source_cgroup_hierarchy_unknown')
    for hierarchy in hierarchies:
        need((hierarchy/'cgroup.procs').is_file(),'source_cgroup_hierarchy_unknown')
        values=_proc_read(hierarchy/'cgroup.procs',100000).split()
        need(len(values)<=8192 and all(v.isdigit()for v in values),'source_cgroup_hierarchy_unknown')
    roots=[p/'system.slice'/unit for p in hierarchies]
    present=[p for p in roots if p.exists()];members=set()
    for root in present:
        need((root/'cgroup.procs').is_file(),'source_cgroup_members_unknown')
        paths=list(root.rglob('cgroup.procs'));need(len(paths)<=128,'source_cgroup_bound')
        for p in paths:
            vals=p.read_text().split();need(len(vals)<=512 and all(v.isdigit()for v in vals),'source_cgroup_PID')
            members.update(map(int,vals))
    return members

# Fixed forward retention only: original H6/54/HELD and 351/386 are unchanged.
INACTIVE_PACKAGE='e1a8e484876a0c35147989d41d267f6c1ba29eb913fdd42ff210cd3dc5e86c14'
INACTIVE_RUN='dry-922591aa0b526f186e1bdec352af78f6'
INACTIVE_REFERENCE_NAME='keyless_test_incident_inactive_e1a8.reference.json'
INACTIVE_REFERENCE_SHA_NAME='keyless_test_incident_inactive_e1a8.reference.sha256'
INACTIVE_REFERENCE_PIN={'bytes':10936,'sha256':'4b43339575e96b10d4e7e95d270fcdb9c581f0e68aedc07616bfb789892e3904'}

def inactive_reference():
    a=CONTROL/INACTIVE_REFERENCE_NAME;b=CONTROL/INACTIVE_REFERENCE_SHA_NAME
    if not os.path.lexists(a)and not os.path.lexists(b):return None
    root_tree(CONTROL)
    need(os.path.lexists(a)and os.path.lexists(b),'source_inactive_reference_partial')
    rawpin=protected(b,65,private=True)
    need(rawpin==(INACTIVE_REFERENCE_PIN['sha256']+'\n').encode(),'source_inactive_reference_pin')
    ref=parse(protected(a,50000,pin=INACTIVE_REFERENCE_PIN,private=True))
    need(ref['kind']=='R44_FIXED_E1A8_INACTIVE_PREPARED_REFERENCE_ONLY'
      and ref['row']['digest']==INACTIVE_PACKAGE and ref['row']['run_id']==INACTIVE_RUN
      and ref['row']['status']=='PREPARED'and ref['row']['prepared_at']=='2026-10-26T09:03:14.119090Z'
      and ref['reference386']==REFERENCE_PIN and ref['research_completed']is False
      and ref['financial_reconciliation']=='UNVERIFIED'and ref['restore_authorized']is False
      and ref['LIVE']is False,'source_fixed_inactive_reference')
    return ref

def _inactive_typed_row(row):
    return {k:typed(v)for k,v in row.items()}

def _inactive_bridge(logical,ref,oldroot):
    need(logical['schema']==oldroot['schema']and sha(post_bytes(logical))==ref['root_after']['sha256']
      and len(post_bytes(logical))==ref['root_after']['bytes'],'source_inactive_forward_preimage')
    out={'schema':logical['schema'],'tables':{k:list(v)for k,v in logical['tables'].items()}}
    hits=[r for r in out['tables']['runs']if r['run_id']==INACTIVE_RUN or r['digest']==INACTIVE_PACKAGE]
    need(len(hits)==1 and hits[0]==ref['row'],'source_inactive_row_changed')
    out['tables']['runs'].remove(hits[0])
    need(sha(post_bytes(out))==oldroot['POST_logical_sha256']==ref['original386_root_sha256'],
      'source_inactive_original386_bridge')
    return out

def inactive_fresh_guard(ref,c=None):
    """Every hop rereads both protected Root reference files, then real facts."""
    need(inactive_reference()==ref,'source_inactive_reference_changed_or_removed')
    return _inactive_facts(ref,c)

def _inactive_facts(ref,c=None):
    """Private installer precheck and fresh facts; no bypass flags or IO writes."""
    need(os.geteuid()==0 and sha(post_bytes(ref))==INACTIVE_REFERENCE_PIN['sha256'],
      'source_inactive_Root_reference_only')
    need(utc(ref['source_at'])<=now()and utc('2026-10-26T12:00:00Z')<now(),
      'source_inactive_original_inner_window')
    if c is None:
        with readonly_db(BASE/'consumer.sqlite3',0,historical_quiet=True)as own:
            return _inactive_facts(ref,own)
    got=_rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=? OR run_id=?',
      (INACTIVE_PACKAGE,INACTIVE_RUN))
    need(len(got)==1 and _inactive_typed_row(got[0])==ref['row'],'source_inactive_exact_PREPARED_row')
    for table in('order_events','account_gate_intents'):
        rows=_rows(c,'SELECT * FROM '+table+' LIMIT 8193')
        need(len(rows)<=8192,'source_inactive_root_event_bound')
        for row in rows:
            body=_json_sql(row['body']);need(type(body)is dict,'source_inactive_root_event_body')
            need(row.get('run_id')!=INACTIVE_RUN and body.get('run_id')!=INACTIVE_RUN
              and body.get('package_sha256')!=INACTIVE_PACKAGE,'source_inactive_root_execution')
    record=_json_sql(ref['row']['record']);base=BASE/INACTIVE_PACKAGE;root_tree(base)
    paths=list(base.rglob('*'));need(len(paths)<=128 and {str(p.relative_to(base))for p in paths}==set(ref['paths']),
      'source_inactive_paths_changed')
    need(all(p.resolve(strict=True)==p and not p.is_symlink()for p in paths),'source_inactive_physical_paths')
    consumer=importlib.import_module('executor.freqtrade_consumer')
    need(Path(consumer.__file__).resolve()==Path(__file__).with_name('freqtrade_consumer.py').resolve(),
      'source_inactive_consumer_import_identity')
    consumer.Consumer._check_prepared(SimpleNamespace(directory=BASE,db=BASE/'consumer.sqlite3'),record)
    need(sha(protected(base/'input/binding.json',50000))==sha(canonical(record)),'source_inactive_binding_changed')
    protected(base/'input/manifest.json',16384,pin=ref['manifest_pin'])
    profile=ref['profile'];expected_profile='/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_PREPARE_TEST_ONCE_'+INACTIVE_PACKAGE+'/NATIVE_PROFILE.json'
    need(profile['full_original_path']==expected_profile,'source_inactive_profile_path')
    rawprofile=protected(Path(expected_profile),16384,pin={k:profile[k]for k in('bytes','sha256')},private=True)
    need(sha(rawprofile)==record['native_profile_sha256'],'source_inactive_profile_changed')
    rawgate=protected(base/'control/entry_gate.json',50000,pin=ref['gate']);gate=parse(rawgate)
    need(gate.get('run_id')==INACTIVE_RUN and gate.get('package_sha256')==INACTIVE_PACKAGE
      and gate.get('new_entries_allowed')is False,'source_inactive_gate_changed')
    image=base/'state.ext4';s=image.lstat()
    need(stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600
      and s.st_size==134217728,'source_inactive_original_image')
    state=base/'state';s=state.lstat()
    need(stat.S_ISDIR(s.st_mode)and s.st_uid==65532 and stat.S_IMODE(s.st_mode)==0o700
      and {p.name for p in state.iterdir()}=={'lost+found'},'source_inactive_state_not_empty')
    fs=os.statvfs(state);need(os.path.ismount(state)and 0<fs.f_blocks*fs.f_frsize<=134217728,'source_inactive_quota')
    rows=[line for line in _proc_read(Path('/proc/self/mountinfo'),1000000).decode().splitlines()
      if line.split(' - ',1)[0].split()[4]==str(state)]
    need(len(rows)==1,'source_inactive_mount')
    left,right=rows[0].split(' - ',1);opts=set(left.split()[5].split(','));kind,device=right.split()[:2]
    need(kind=='ext4'and {'nosuid','nodev','noexec'}<=opts and re.fullmatch(r'/dev/loop[0-9]+',device),
      'source_inactive_original_ext4')
    backing=_proc_read(Path('/sys/block')/Path(device).name/'loop/backing_file',1024).decode().strip()
    need(backing==str(image),'source_inactive_loop_backing')
    u=_unit('qf-native-'+INACTIVE_RUN+'.service')
    need(u.get('LoadState')=='not-found'and not _cgroup_members('qf-native-'+INACTIVE_RUN+'.service'),
      'source_inactive_native_unit_exists')
    probe='qf-r44-cold-'+INACTIVE_RUN[4:]+'.service'
    q=subprocess.run(['/usr/bin/systemctl','show',probe,'--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'],
      capture_output=True,timeout=4,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
    need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'source_inactive_probe_unknown')
    u=dict(line.split('=',1)for line in q.stdout.decode().splitlines()if'='in line)
    need(u.get('LoadState')=='not-found'and not _cgroup_members(probe),'source_inactive_probe_exists')
    event=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
    need(not os.path.lexists(event/('R44_CLOSED_PROBE_ONCE_'+INACTIVE_RUN[4:]))
      and not os.path.lexists(event/('R44_NATIVE_ADOPTION_ONCE_'+INACTIVE_RUN[4:])),'source_inactive_actuator_work_exists')
    cfg=parse(protected(NATIVE_CONFIG,50000,private=True))
    need(cfg['selected_package_sha256']!=INACTIVE_PACKAGE,'source_inactive_selected_config')
    procs=[p for p in Path('/proc').iterdir()if p.name.isdigit()]
    need(len(procs)<=8192,'source_inactive_proc_bound')
    for p in procs:
        try:cmd=_proc_read(p/'cmdline');group=_proc_read(p/'cgroup')
        except FileNotFoundError:continue
        need(not any(token in cmd or token in group for token in (INACTIVE_PACKAGE.encode(),INACTIVE_RUN.encode())),
          'source_inactive_live_process')
    return ref

def inactive_projection(logical,oldroot):
    """Private prepare projection: same fresh Root guard, immutable row bridge."""
    ref=inactive_reference()
    if ref is None:return logical
    inactive_fresh_guard(ref)
    return _inactive_bridge(logical,ref,oldroot)


# Exactly one stopped, executed, unreconciled run. Not inactive PREPARED.
STOPPED098_PACKAGE='098a8cd45eab703dc76383428ecb19b70ff4e85be6f0698193ad6fbb5f86d0a1'
STOPPED098_RUN='dry-ac32f847c3bac35c295d131eb651bb25'
STOPPED098_RECORD_PIN={'bytes':3503,'sha256':'63c447df108212375ca2e2c0f47f02434a80c9b22622946ac14095dfe4bd9e67'}
STOPPED098_PREPARED='2026-10-26T13:41:34.201968Z'
STOPPED098_WORK=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_098_EXACT_CHILD_STOP_UNRECONCILED_ONCE')
STOPPED098_CERTIFICATE={
 'PRE.json':{'bytes':8723537,'sha256':'51d3d7b71d8809b120fc2e37bf2be18ae3f6a050e45df92f27e4fb1e74c4c623'},
 'POST.json':{'bytes':8719806,'sha256':'a4a04f5f4a2e8d8bc7f86bcacc46561bee3bd629f5fa42886efda5a6b5e79141'},
 'RESULT.json':{'bytes':219,'sha256':'f916b0e27f01879b24b49eda5519a3073e93c0be40aca9de71b1070d234e6241'},
 'STOP_INTENT.json':{'bytes':402,'sha256':'0f3c11830339cbebdd96210ab4d755d4ea6809821e529600a6086cfe15f0b9c1'},
 'SUBMITTED.json':{'bytes':211,'sha256':'459615197fb5740bd065b0ad2a82e7b2e06d547e877788c8dc3df7f7d344d9ba'}}
STOPPED098_REFERENCE_NAME='keyless_test_incident_stopped098.reference.json'
STOPPED098_REFERENCE_SHA_NAME='keyless_test_incident_stopped098.reference.sha256'
STOPPED098_REFERENCE_PIN={'bytes': 25507, 'sha256': 'eba6046352d8fa6ee0c63125e1a79a98e8c8068cdc2cc76f7b9130baeda00981'}  # Main derives from fixed Root originals, then seals reviewed source.
STOPPED098_JOURNAL=frozenset(('signals','order_bindings','account_native_requests','account_native_cancel_terminal'))

def _stopped098_record(row):
    need(type(row)is dict and set(row)=={'digest','run_id','status','prepared_at','record'},'source_stopped098_exact_row_schema')
    need((row['digest'],row['run_id'],row['status'],row['prepared_at'])==
      (STOPPED098_PACKAGE,STOPPED098_RUN,'UNVERIFIED',STOPPED098_PREPARED),'source_stopped098_original_UNVERIFIED')
    value=row['record'];need(type(value)is dict and set(value)=={'sqlite_blob_hex'},'source_stopped098_original_BLOB')
    raw=bytes.fromhex(value['sqlite_blob_hex'])
    need(len(raw)==STOPPED098_RECORD_PIN['bytes']and sha(raw)==STOPPED098_RECORD_PIN['sha256'],'source_stopped098_record_pin')
    record=parse(raw);need(canonical(record)==raw and record['package_sha256']==STOPPED098_PACKAGE
      and record['run_id']==STOPPED098_RUN,'source_stopped098_record_binding')
    return record

def _stopped098_no_events(logical):
    for table in('order_events','account_gate_intents'):
        need(table in logical['tables'],'source_stopped098_complete_Root_tables')
        for row in logical['tables'][table]:
            body=_json_sql(row['body']);need(type(body)is dict,'source_stopped098_Root_body')
            need(row.get('run_id')!=STOPPED098_RUN and body.get('run_id')!=STOPPED098_RUN
              and body.get('package_sha256')!=STOPPED098_PACKAGE,'source_stopped098_any_execution_forbidden')

def _stopped098_empty(trades,journal):
    need(set(journal['tables'])==STOPPED098_JOURNAL and all(v==[]for v in journal['tables'].values()),
      'source_stopped098_complete_empty_four_table_journal')
    need({'trades','orders'}<=set(trades['tables'])and trades['tables']['trades']==trades['tables']['orders']==[],
      'source_stopped098_no_native_execution')

def _stopped098_remove(logical,row):
    _stopped098_record(row);_stopped098_no_events(logical)
    out={'schema':logical['schema'],'tables':{k:list(v)for k,v in logical['tables'].items()}}
    hits=[r for r in out['tables']['runs']if r.get('digest')==STOPPED098_PACKAGE or r.get('run_id')==STOPPED098_RUN]
    need(hits==[row],'source_stopped098_exact_sole_retained_row')
    out['tables']['runs'].remove(hits[0]);return out

def stopped098_reference():
    a=CONTROL/STOPPED098_REFERENCE_NAME;b=CONTROL/STOPPED098_REFERENCE_SHA_NAME
    if not os.path.lexists(a)and not os.path.lexists(b):return None
    need(STOPPED098_REFERENCE_PIN is not None,'source_stopped098_reference_NOT_SEALED')
    root_tree(CONTROL);need(os.path.lexists(a)and os.path.lexists(b),'source_stopped098_reference_partial')
    _pin_row(STOPPED098_REFERENCE_PIN)
    need(protected(b,65,private=True)==(STOPPED098_REFERENCE_PIN['sha256']+'\n').encode(),'source_stopped098_root_pin')
    ref=parse(protected(a,100000,pin=STOPPED098_REFERENCE_PIN,private=True))
    needed={'schema_version','kind','row','certificate','root_after','root_without098','databases','history',
      'original_files','original_profile_hex','original_native_config','original_authority','closure_receipts','pid_births','backups','reference386','inactive_reference','financial_reconciliation',
      'restore_authorized','admission_authorized','LIVE'}
    need(set(ref)==needed and ref['schema_version']==1 and ref['kind']=='R44_FIXED_STOPPED098_UNVERIFIED_REFERENCE_V1'
      and ref['certificate']==STOPPED098_CERTIFICATE and ref['reference386']==REFERENCE_PIN
      and ref['inactive_reference']==INACTIVE_REFERENCE_PIN and ref['financial_reconciliation']=='UNVERIFIED'
      and ref['restore_authorized']is False and ref['admission_authorized']is False and ref['LIVE']is False,
      'source_stopped098_fixed_reference_schema')
    _stopped098_record(ref['row']);return ref

def _stopped098_certificate():
    # Never accept RESULT booleans without their exact Root originals.
    need(os.geteuid()==0 and STOPPED098_WORK.resolve(strict=True)==STOPPED098_WORK,'source_stopped098_Root_originals')
    st=STOPPED098_WORK.lstat();need(stat.S_ISDIR(st.st_mode)and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o700,
      'source_stopped098_original_work_protection')
    need(not os.path.lexists(STOPPED098_WORK/'FAILURE.json'),'source_stopped098_failure_present')
    return {n:parse(protected(STOPPED098_WORK/n,10000000,pin=p,private=True))for n,p in STOPPED098_CERTIFICATE.items()}

def _stopped098_certificate_semantics(docs):
    pre,post,result,intent,submitted=(docs[n]for n in('PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json'))
    need(result=={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
      'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False},
      'source_stopped098_complete_result')
    need(pre['business']==post['business']and pre['protected']==post['protected']and pre['healthy']==post['healthy'],
      'source_stopped098_pre_post_complete_preservation')
    unit='qf-native-'+STOPPED098_RUN+'.service';members=pre['runtime']['members']
    need(intent['unit']==unit and intent['argv']==['/usr/bin/systemctl','stop','--no-block',unit]
      and intent['members']==members and intent['pre_sha256']==sha(canonical(pre))
      and intent['disposition']=='ONE_EXACT_CHILD_STOP_UNRECONCILED'and intent['restore_authorized']is False
      and submitted['returncode']==0,'source_stopped098_exact_one_stop_intent')
    r=pre['runtime'];need(r['pid']==3062013 and r['birth']==167102000 and members.get('3062013')==167102000
      and members.get(str(r['bootstrap']))==167102025 and r['bootstrap_inner_pid']==2
      and r['uid_processes']==members and 0<len(members)<=16 and r['parent_quiet']is True
      and r['account_request_exists']is False,'source_stopped098_original_kernel_identity')
    g,h=r['gate'],r['heartbeat']
    need(g['run_id']==h['run_id']==STOPPED098_RUN and g['package_sha256']==STOPPED098_PACKAGE
      and g['new_entries_allowed']is False and h['new_entries_allowed']is False,'source_stopped098_closed_receipts')
    business=post['business'];root=business['root']
    rows=[v for v in root['tables']['runs']if v['digest']==STOPPED098_PACKAGE or v['run_id']==STOPPED098_RUN]
    need(len(rows)==1,'source_stopped098_exact_post_row');_stopped098_record(rows[0]);_stopped098_no_events(root)
    _stopped098_empty(business['trades'],business['journal'])
    return rows[0]

def _stopped098_signed(record,profile_raw):
    consumer_path=Path(__file__).with_name('freqtrade_consumer.py')
    protected(consumer_path,100000,pin={'bytes':21369,'sha256':'75802551c9c9241d2425d960da3d13179e0c6089c5047f0ca1f3c7a2560c1b64'})
    module=importlib.import_module('executor.freqtrade_consumer')
    need(Path(module.__file__).resolve()==consumer_path.resolve(),'source_stopped098_consumer_identity')
    Consumer=module.Consumer
    K=importlib.import_module('producer.contract_v1');intake=importlib.import_module('executor.intake_v1')
    Consumer._check_prepared(SimpleNamespace(directory=BASE,db=BASE/'consumer.sqlite3'),record)
    with readonly_db(ROOT/'14_ledgers/research_intake_v1/intake.sqlite3',0)as c:
        rows=_rows(c,'SELECT status,manifest,archive FROM packages WHERE digest=?',(STOPPED098_PACKAGE,))
        keys=c.execute('SELECT pubkey FROM producers WHERE producer=?',(record['producer_id'],)).fetchall()
    need(len(rows)==len(keys)==1 and rows[0]['status']in('VERIFIED','DRYRUN'),'source_stopped098_verified_intake')
    archive=rows[0]['archive'];need(type(archive)is bytes and len(archive)==2579
      and sha(archive)=='cb15b14c0167948c2ebe4d7962dbfc1a0f10ed8e8aff259fcdd74f18c6869f4b','source_stopped098_original_archive')
    public=keys[0][0];need(public=='75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26',
      'source_stopped098_registered_original_key')
    manifest,files=intake.unpack(archive);K.validate_manifest(manifest,now=utc(STOPPED098_PREPARED))
    need(K.canonical(manifest)==rows[0]['manifest']and K.identity_hash(manifest)==STOPPED098_PACKAGE
      and manifest.get('test')is True,'source_stopped098_signed_manifest')
    K.verify(manifest,public);intake.validate_contents(manifest,files)
    need(protected(BASE/STOPPED098_PACKAGE/'input/manifest.json',16384)==K.canonical(manifest),
      'source_stopped098_input_manifest_signed_bytes')
    need(sha(files['strategy.py'])==record['strategy_sha256']and sha(files['params.json'])==record['params_sha256']
      and manifest['expires_at']==record['expires_at'],'source_stopped098_signed_payload')
    need(sha(profile_raw)==record['native_profile_sha256'],'source_stopped098_original_profile')
    profile=parse(profile_raw)
    need(all(profile[k]==record['account_gate_scope'][k]for k in
      ('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids'))
      and profile['support_sha256']==record['daily_support_sha256']and profile['environment']=='TEST'
      and profile['daily_diagnostic']is False,'source_stopped098_profile_scope')

def _stopped098_preserved_certificate(ref):
    # Like original386, runtime trusts only the exact Main-sealed CONTROL
    # reference. Root builder verifies PRE/POST and all thirty backup files.
    # Parent namespace still exposes ONLY its old e1 profile, never /root/work.
    receipts=ref['closure_receipts']
    need(set(receipts)=={'RESULT.json','STOP_INTENT.json','SUBMITTED.json'},'source_stopped098_complete_small_receipts')
    for name,value in receipts.items():
        raw=post_bytes(value);expected=STOPPED098_CERTIFICATE[name]
        need(len(raw)==expected['bytes']and sha(raw)==expected['sha256'],'source_stopped098_original_small_receipt_pin')
    need(ref['certificate']==STOPPED098_CERTIFICATE and set(ref['backups'])=={'sqlite','sqlite_post'},
      'source_stopped098_original_provenance')
    for phase in('sqlite','sqlite_post'):
        need(len(ref['backups'][phase])==15 and {v['file']for v in ref['backups'][phase].values()}==
          {str(i)+'.sqlite3'for i in range(15)},'source_stopped098_complete15_backup_provenance')
        for value in ref['backups'][phase].values():_pin_row(value['pin']);_pin_row(value['logical'])
    need({k:v['logical']for k,v in ref['backups']['sqlite'].items()}==
      {k:v['logical']for k,v in ref['backups']['sqlite_post'].items()},'source_stopped098_15_preserved_logical_provenance')

def _stopped098_backup_expected(business,baseline):
    paths={str(BASE/'consumer.sqlite3'):business['root'],
      str(BASE/STOPPED098_PACKAGE/'state/trades.dryrun.sqlite'):business['trades'],
      str(BASE/STOPPED098_PACKAGE/'state/entry_attempts.sqlite3'):business['journal']}
    for value in baseline['runs'].values():
        state=BASE/value['run']['record']['package_sha256']/'state'
        for name in STATE_NAMES:paths[str(state/name)]=None
    need(len(paths)==15,'source_stopped098_exact15_backup_sources');return paths

def stopped098_build_reference():
    """Root read-only builder. No new target, no writer, no activation.
    Main must custody returned bytes, seal STOPPED098_REFERENCE_PIN, and review.
    """
    docs=_stopped098_certificate();row=_stopped098_certificate_semantics(docs)
    business=docs['POST.json']['business'];baseline=parse(read_original_baseline(BASELINE_SHA))
    inactive=inactive_reference();need(inactive is not None,'source_stopped098_original_e1_reference_required')
    oldroot=parse(fixed_copy(REFERENCE_NAME,REFERENCE_PIN))['root_consumer_database']
    without=_stopped098_remove(business['root'],row)
    need(len(post_bytes(without))==inactive['root_after']['bytes']and sha(post_bytes(without))==inactive['root_after']['sha256'],
      'source_stopped098_post_to_original_e1_bridge')
    _inactive_bridge(without,inactive,oldroot)
    expected=_stopped098_backup_expected(business,baseline);backups={}
    for phase in('sqlite','sqlite_post'):
        folder=STOPPED098_WORK/phase;need(folder.resolve(strict=True)==folder,'source_stopped098_backup_physical')
        need({p.name for p in folder.iterdir()}=={str(i)+suffix for i in range(15)for suffix in('.json','.sqlite3')},
          'source_stopped098_complete15_backup_files')
        got={}
        for i in range(15):
            meta=parse(protected(folder/(str(i)+'.json'),5000,private=True));path=meta['source']
            need(set(meta)=={'source','backup','pin','logical_sha256','restore_authorized'}and path in expected
              and path not in got and meta['backup']==str(i)+'.sqlite3'and meta['restore_authorized']is False,
              'source_stopped098_backup_manifest')
            protected(folder/meta['backup'],MAX_DB,pin=meta['pin'],private=True)
            with readonly_db(folder/meta['backup'],0,historical_quiet=True)as c:
                need(c.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'source_stopped098_backup_integrity')
                logical=dump_connection(c)
            need(sha(canonical(logical))==meta['logical_sha256'],'source_stopped098_backup_logical_no_newline')
            if expected[path]is not None:need(logical==expected[path],'source_stopped098_complete_target_backup')
            got[path]={'file':meta['backup'],'pin':meta['pin'],'logical':{'bytes':len(post_bytes(logical)),'sha256':sha(post_bytes(logical))}}
        need(set(got)==set(expected),'source_stopped098_complete15_backup_set');backups[phase]=got
    need({k:v['logical']for k,v in backups['sqlite'].items()}=={k:v['logical']for k,v in backups['sqlite_post'].items()},
      'source_stopped098_all15_backups_preserved')
    # Historical source facts are separately fixed by the original386 reader.
    historical={str(v['source']):v for v in parse(fixed_copy(REFERENCE_NAME,REFERENCE_PIN))['history_databases']}
    need(len(historical)==12 and set(historical)==set(expected)-{str(BASE/'consumer.sqlite3'),
      str(BASE/STOPPED098_PACKAGE/'state/trades.dryrun.sqlite'),str(BASE/STOPPED098_PACKAGE/'state/entry_attempts.sqlite3')},
      'source_stopped098_original12_history_sources')
    for path,item in historical.items():
        need(backups['sqlite'][path]['logical']['sha256']==item['logical_sha256'],
          'source_stopped098_original_history_backup_changed')
    state=BASE/STOPPED098_PACKAGE/'state';record=_stopped098_record(row)
    profile_path=STOPPED098_WORK.parent/('R44_PREPARE_TEST_ONCE_'+STOPPED098_PACKAGE)/'NATIVE_PROFILE.json'
    profile_raw=protected(profile_path,16384,private=True);_stopped098_signed(record,profile_raw)
    files={}
    names={'input/binding.json','input/config.json','input/manifest.json','input/strategies/strategy.py',
      'input/qf_runtime_bootstrap.py','state/loaded_runtime.json','control/entry_gate.json'}
    for name in sorted(names):
        raw=protected(BASE/STOPPED098_PACKAGE/name,100000,owner=65532 if name.startswith('state/')else 0)
        files[name]={'bytes':len(raw),'sha256':sha(raw)}
    need(files['input/qf_runtime_bootstrap.py']=={'bytes':28081,'sha256':'726c608661f6eb4e46cb8b71bc1dc171649f73d710c8404e3c84efed6fd0b51a'},
      'source_stopped098_original396_bootstrap')
    need(files['input/binding.json']==STOPPED098_RECORD_PIN and files['input/config.json']['sha256']==record['config_sha256']
      and files['input/strategies/strategy.py']['sha256']==record['strategy_sha256'],'source_stopped098_prepared_files')
    for name in('state/loaded_runtime.json','control/entry_gate.json'):
        need(files[name]==docs['POST.json']['protected'][str(BASE/STOPPED098_PACKAGE/name)],'source_stopped098_original_closed_files')
    out={'schema_version':1,'kind':'R44_FIXED_STOPPED098_UNVERIFIED_REFERENCE_V1','row':row,
      'certificate':STOPPED098_CERTIFICATE,'root_after':{'bytes':len(post_bytes(business['root'])),'sha256':sha(post_bytes(business['root']))},
      'root_without098':inactive['root_after'],'databases':{n:{'bytes':len(post_bytes(business[k])),'sha256':sha(post_bytes(business[k]))}
        for n,k in(('trades.dryrun.sqlite','trades'),('entry_attempts.sqlite3','journal'))},
      'history':business['history'],'original_files':files,'original_profile_hex':profile_raw.hex(),
      'original_native_config':docs['POST.json']['protected'][str(NATIVE_CONFIG)],
      'original_authority':{n:docs['POST.json']['protected'][str(CONTROL/n)]for n in
        ('keyless_test_incident_r3.json','keyless_test_incident_r3.sha256','keyless_test_incident_provider_descriptor_v1.json',
         'keyless_test_incident_provider_descriptor_v1.sha256','keyless_test_incident_target_profile.json')},
      'closure_receipts':{n:docs[n]for n in('RESULT.json','STOP_INTENT.json','SUBMITTED.json')},'pid_births':docs['PRE.json']['runtime']['members'],
      'backups':backups,'reference386':REFERENCE_PIN,'inactive_reference':INACTIVE_REFERENCE_PIN,
      'financial_reconciliation':'UNVERIFIED','restore_authorized':False,'admission_authorized':False,'LIVE':False}
    need(len(post_bytes(out))<=100000,'source_stopped098_reference_bound')
    return out

def _stopped098_bridge(logical,ref):
    raw=post_bytes(logical);need(len(raw)==ref['root_after']['bytes']and sha(raw)==ref['root_after']['sha256'],
      'source_stopped098_full_root_preimage')
    out=_stopped098_remove(logical,ref['row']);raw=post_bytes(out)
    need(len(raw)==ref['root_without098']['bytes']and sha(raw)==ref['root_without098']['sha256'],
      'source_stopped098_to_e1_exact_preimage')
    return out

def stopped098_fresh_guard(ref,c=None):
    need(stopped098_reference()==ref and ref is not None,'source_stopped098_reference_changed')
    _stopped098_preserved_certificate(ref)
    if c is None:
        with readonly_db(BASE/'consumer.sqlite3',0,historical_quiet=True)as own:return stopped098_fresh_guard(ref,own)
    rows=_rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=? OR run_id=?',
      (STOPPED098_PACKAGE,STOPPED098_RUN))
    need(len(rows)==1 and {k:typed(v)for k,v in rows[0].items()}==ref['row'],'source_stopped098_retained_SQL_row')
    _stopped098_no_events(dump_connection(c))
    record=_stopped098_record(ref['row']);_stopped098_signed(record,bytes.fromhex(ref['original_profile_hex']))
    base=BASE/STOPPED098_PACKAGE
    for name,expected in ref['original_files'].items():
        need(name in {'input/binding.json','input/config.json','input/manifest.json','input/strategies/strategy.py',
          'input/qf_runtime_bootstrap.py','state/loaded_runtime.json','control/entry_gate.json'},'source_stopped098_fixed_file_name')
        protected(base/name,100000,owner=65532 if name.startswith('state/')else 0,pin=expected)
    need(set(ref['original_files'])=={'input/binding.json','input/config.json','input/manifest.json','input/strategies/strategy.py',
      'input/qf_runtime_bootstrap.py','state/loaded_runtime.json','control/entry_gate.json'},'source_stopped098_all_fixed_files')
    need(not os.path.lexists(base/'state/account_request.json'),'source_stopped098_request_file_reappeared')
    state={}
    for name in STATE_NAMES:
        with readonly_db(base/'state'/name,65532,historical_quiet=True)as own:state[name]=dump_connection(own)
        raw=post_bytes(state[name]);need(len(raw)==ref['databases'][name]['bytes']and sha(raw)==ref['databases'][name]['sha256'],
          'source_stopped098_full_DB_changed')
    _stopped098_empty(state[STATE_NAMES[0]],state[STATE_NAMES[1]])
    for pid,tick in {**ref['pid_births'],'3063039':167162753}.items():
        try:need(_birth(int(pid))!=tick,'source_stopped098_old_kernel_reappeared')
        except FileNotFoundError:pass
    name='qf-native-'+STOPPED098_RUN+'.service';u=_unit(name)
    need(u.get('LoadState')in('not-found','loaded')and u.get('ActiveState')in('inactive','failed')
      and u.get('MainPID')=='0'and u.get('ControlPID')=='0'and not _cgroup_members(name),'source_stopped098_child_not_quiet')
    if u['LoadState']=='loaded':
        need(u.get('Restart')=='no'and u.get('Transient')=='yes'and all(u.get(k)==''for k in
          ('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),
          'source_stopped098_restart_source')
    for name in('qf-r44-cold-'+STOPPED098_RUN[4:]+'.service','qf-r44-live-gen3-'+STOPPED098_RUN[4:]+'.service'):
        q=subprocess.run(['/usr/bin/systemctl','show',name,'--property=LoadState,ActiveState,MainPID,ControlPID','--no-pager'],
          capture_output=True,timeout=4,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},close_fds=True)
        need(q.returncode==0 and not q.stderr and len(q.stdout)<10000,'source_stopped098_probe_unknown')
        u=dict(x.split('=',1)for x in q.stdout.decode().splitlines()if'='in x)
        need(u.get('LoadState')=='not-found'and not _cgroup_members(name),'source_stopped098_probe_reappeared')
    cfgraw=protected(NATIVE_CONFIG,50000,private=True);cfg=parse(cfgraw)
    if cfg['selected_package_sha256']==STOPPED098_PACKAGE:
        need(len(cfgraw)==ref['original_native_config']['bytes']and sha(cfgraw)==ref['original_native_config']['sha256']
          and cfg['preflight']['run_id']==STOPPED098_RUN and utc(cfg['preflight']['valid_until'])<now(),
          'source_stopped098_only_original_expired_config_allowed')
    paths=[p for p in Path('/proc').iterdir()if p.name.isdigit()];need(len(paths)<=8192,'source_stopped098_proc_bound')
    for p in paths:
        try:cmd=_proc_read(p/'cmdline');group=_proc_read(p/'cgroup')
        except FileNotFoundError:continue
        need(not any(t in cmd or t in group for t in(STOPPED098_PACKAGE.encode(),STOPPED098_RUN.encode())),
          'source_stopped098_new_process_or_restart')
    return True


def stopped098_projection(logical):
    ref=stopped098_reference()
    if ref is None:return logical
    stopped098_fresh_guard(ref)
    return _stopped098_bridge(logical,ref)


class RootProvider:
    def __init__(self,consumer,doc,descriptor,baseline):
        self.consumer=consumer;self.doc=doc;self.d=descriptor;self.old=baseline;self.clock=now
        self.hids=set(baseline['runs']);self.record=doc['target_record'];self.target=doc['target_intent']
        need(len(self.hids)==6 and OLD_RUN in self.hids,'source_six_history')
        required={'schema_version','kind','reference386_sha256',
          'release_manifest','effective_source_commit','native_config','target','intake_db','sdk_root','sdk_files'}
        self.warm=doc.get('schema_version')==2
        extra={'execution_source_commit','execution_manifest','warm_health_reference'} if self.warm else set()
        need(type(descriptor)is dict and set(descriptor)==required|extra
          and descriptor['schema_version']==(2 if self.warm else 1)
          and descriptor['kind']==('R44_SAME_CHILD_ROOT_DESCRIPTOR_V2' if self.warm else 'R41_SINGLE_KEYLESS_TEST_ROOT_DESCRIPTOR_V1'),
          'source_descriptor_schema')
        if self.warm:
            need(all(descriptor[k]==doc[k] for k in extra)
              and doc['execution_source_commit']==EXECUTION_SOURCE and doc['execution_manifest']==EXECUTION_MANIFEST
              and doc['effective_source_commit']!=EXECUTION_SOURCE
              and self.record['package_sha256']==WARM_PACKAGE and self.record['run_id']==WARM_RUN,
              'source_warm_exact_execution')
            need(_pin_row(doc['warm_health_reference'])['bytes']<=50000,'source_warm_reference_bound')
            self.warm_ref=parse(fixed_copy(WARM_REFERENCE_NAME,doc['warm_health_reference']))
            ref=self.warm_ref
            need(set(ref)=={'schema_version','kind','run_id','package_sha256','record_sha256','row','root_logical_sha256',
              'failure_gate','failure_fault','failure_cause'} and ref['schema_version']==2
              and ref['kind']=='R44_EXACT_UNVERIFIED_SAME_CHILD_HEALTH_ONLY'
              and ref['run_id']==WARM_RUN and ref['package_sha256']==WARM_PACKAGE
              and ref['record_sha256']==sha(canonical(self.record)) and ref['failure_cause']=='NOT_RECLASSIFIED'
              and ref['row']['status']=='UNVERIFIED' and _json_sql(ref['row']['record'])==self.record
              and sha(canonical(ref['row']))==WARM_TYPED_ROW_SHA
              and ref['root_logical_sha256']==WARM_ROOT_LOGICAL_SHA, 'source_warm_reference')
            need(ref['failure_gate']==WARM_FAILURE_GATE_PIN and ref['failure_fault']is None,'source_warm_original_failure_only')
            gate=parse(fixed_copy(WARM_FAILURE_GATE,ref['failure_gate']))
            need(gate.get('run_id')==WARM_RUN and gate.get('package_sha256')==WARM_PACKAGE
              and gate.get('new_entries_allowed')is False,'source_warm_failure_preserved')
            if ref['failure_fault'] is not None:
                need(_pin_row(ref['failure_fault'])['bytes']<=50000,'source_warm_fault_bound')
                fixed_copy(WARM_FAILURE_FAULT,ref['failure_fault'])
            else:need(not (CONTROL/WARM_FAILURE_FAULT).exists(),'source_warm_fault_absence')
        need(descriptor['effective_source_commit']==doc['effective_source_commit'],'source_descriptor_commit')
        need(descriptor['reference386_sha256']==REFERENCE_PIN['sha256'],'source_fixed386_binding')
        self.ref=parse(fixed_copy(REFERENCE_NAME,REFERENCE_PIN))
        need(self.ref['kind']=='ROOT_POSTSTOP_HISTORICAL_REFERENCE_ONLY_NOT_ADMISSION_OR_FRESH_SAMPLE'
          and self.ref['financial_admission']is False and self.ref['restore_authorized']is False
          and self.ref['baseline351']=={'bytes':214559,'sha256':BASELINE_SHA},'source_reference386_kind')
        target=descriptor['target']
        need(set(target)=={'record_sha256','intent_sha256','prepared_at','archive','public_key_sha256','profile','plan_sha256','journal_schema_sha256'}
          and target['record_sha256']==sha(canonical(self.record))and target['intent_sha256']==sha(canonical(self.target))
          and target['prepared_at']==doc['target_prepared_at'],'source_descriptor_target')
        original_runs=self.ref['all_original_runs']
        need(len(original_runs)==6 and {v['run_id']for v in original_runs}==self.hids,'source_complete_root_runs')
        expected={str(BASE/v['run']['record']['package_sha256']/'state'/n)for v in baseline['runs'].values()for n in STATE_NAMES}
        self.history_refs={v['source']:v for v in self.ref['history_databases']}
        need(len(self.history_refs)==len(self.ref['history_databases'])==12 and set(self.history_refs)==expected
          and self.ref['root_consumer_database']['source']==str(BASE/'consumer.sqlite3'),'source_exact13_db')
        births={(int(pid),tick)for v in self.ref['old_exact_known_pid_births'].values()for pid,tick in v['known_pid_births'].items()}
        need(births==OLD_KERNEL,'source_actual_four_births')
        for entry in self.ref['old_units'].values():
            need(entry['unit']['Restart']=='no'and entry['unit']['Transient']=='yes'
              and sha(entry['fragment'].encode())==entry['fragment_sha256'],'source_original_transient_restart_no')
        for name in ('release_manifest','native_config'):_pin_row(descriptor[name])
        _pin_row(target['archive']);_pin_row(target['profile'])
        need(target['archive']['bytes']<=50000 and target['profile']['bytes']<=16384,'source_original_intake_profile_bounds')
        result=parse(fixed_copy(RESULT_NAME,{'bytes':421,'sha256':RESULT_SHA}))
        need(result['disposition']=='STOP_UNRECONCILED'and result['restore_authorized']is False
          and result['at']==doc['stop_completed_at'],'source_actual_stop_result')
        self.stop_at=utc(result['at'])
        self.inactive=inactive_reference()
        self.stopped098=stopped098_reference()
        need(self.record['run_id']!=STOPPED098_RUN and self.record['package_sha256']!=STOPPED098_PACKAGE,
          'source_stopped098_cannot_be_target_again')
        need(self.inactive is None or self.record['run_id']!=INACTIVE_RUN,'source_inactive_cannot_be_target')
    def inactive_row(self,c,row,root_events):
        if row['run_id']!=INACTIVE_RUN or self.inactive is None:return False
        value=dict(row,digest=_json_sql(row['record'])['package_sha256'])
        need(_inactive_typed_row(value)==self.inactive['row']and INACTIVE_RUN not in root_events,
          'source_inactive_SQL_row_or_event')
        inactive_fresh_guard(self.inactive,c);return True
    def stopped098_row(self,c,row,root_events):
        if row['run_id']!=STOPPED098_RUN or self.stopped098 is None:return False
        value={k:typed(v)for k,v in dict(row,digest=_json_sql(row['record'])['package_sha256']).items()}
        need(value==self.stopped098['row']and STOPPED098_RUN not in root_events,'source_stopped098_R5_exact_row')
        stopped098_fresh_guard(self.stopped098,c);return True
    def stopped098_slot(self,c,record):
        need(record==self.record and record['run_id']!=STOPPED098_RUN,'source_stopped098_slot_target_binding')
        if self.stopped098 is None:return False
        stopped098_fresh_guard(self.stopped098,c);return True
    def verify_stopped098(self,c):
        need(stopped098_reference()==self.stopped098,'source_stopped098_generation_changed')
        if self.stopped098 is not None:stopped098_fresh_guard(self.stopped098,c)
    def verify_inactive(self,c):
        need(inactive_reference()==self.inactive,'source_inactive_reference_generation_changed')
        if self.inactive is not None:inactive_fresh_guard(self.inactive,c)
    def verify_sources(self):
        release=RELEASES/self.doc['effective_source_commit']
        root_tree(release)
        need(Path(__file__).resolve()==release/'executor/keyless_test_incident_root_source_v1.py','source_provider_exact_release')
        value=parse(protected(release/'SOURCE_MANIFEST.json',100000,pin=self.d['release_manifest']))
        files=value.get('files')
        need(type(files)is dict and set(files)==SOURCE_MEMBERS,'source_exact27_release')
        for name,row in files.items():
            root_tree((release/name).parent)
            protected(release/name,100000,pin={'bytes':row['bytes'],'sha256':row['sha256']})
        for name,pin in self.doc['effective_code_hashes'].items():
            need(name in files and files[name]['sha256']==pin,'source_effective_component')
        # Already imported project modules must be the verified files, not an old alias.
        for name,module in tuple(sys.modules.items()):
            if name.split('.')[0]not in('executor','producer'):continue
            file=getattr(module,'__file__',None)
            if not file:continue
            p=Path(file).resolve();rel=p.relative_to(release)if p.is_relative_to(release)else None
            need(rel is not None and str(rel)in SOURCE_MEMBERS,'source_import_identity')
        self.N=importlib.import_module('executor.freqtrade_native_supervisor')
        self.Consumer=importlib.import_module('executor.freqtrade_consumer').Consumer
        self.contract=importlib.import_module('producer.contract_v1')
        self.intake=importlib.import_module('executor.intake_v1')
        client=importlib.import_module('executor.account_native_client')
        expected=set(client.MODEL_DELETE_SDK_FILES)|SDK_EXTRA
        need(set(self.d['sdk_files'])==expected,'source_exact_SDK_set')
        sdk=Path(self.d['sdk_root'])
        need(sdk.is_relative_to(ROOT/'06_services/freqtrade')and sdk.name=='freqtrade','source_fixed_SDK_root')
        root_tree(sdk)
        for rel,row in self.d['sdk_files'].items():
            protected(sdk/rel,2000000,pin=_pin_row(row))
            if rel in client.MODEL_DELETE_SDK_FILES:need(row['sha256']==client.MODEL_DELETE_SDK_FILES[rel],'source_original_SDK_pin')
        if self.warm:self._verify_execution_release(files)
        return files
    def _verify_execution_release(self,files):
        need(self.warm and self.doc['effective_source_commit']!=EXECUTION_SOURCE,'source_warm_distinct_controller')
        execution=RELEASES/EXECUTION_SOURCE;root_tree(execution)
        original=parse(protected(execution/'SOURCE_MANIFEST.json',100000,pin=EXECUTION_MANIFEST))
        exfiles=original.get('files')
        need(original.get('target_source_commit_label')==EXECUTION_SOURCE and type(exfiles)is dict
          and set(exfiles)==SOURCE_MEMBERS,'source_execution_exact27')
        for name,row in exfiles.items():
            root_tree((execution/name).parent)
            protected(execution/name,100000,pin={'bytes':row['bytes'],'sha256':row['sha256']})
        # Worker-side inputs must remain exact execution89 bytes. Controller
        # identities differ only where this separately reviewed source allows.
        fixed=SOURCE_MEMBERS-{'executor/account_gate_v1.py','executor/account_native_root.py',
          'executor/keyless_test_incident_v1.py','executor/keyless_test_incident_root_source_v1.py',
          'executor/freqtrade_native_supervisor.py'}
        need(all(files[n]['sha256']==exfiles[n]['sha256'] and files[n]['bytes']==exfiles[n]['bytes'] for n in fixed),
          'source_warm_unchanged_execution_dependencies')
    def old_quiet(self):
        """Project writer scope only. Never claims global exchange/account absence."""
        for pid,tick in OLD_KERNEL:
            try:need(_birth(pid)!=tick,'source_old_PID_reappeared')
            except FileNotFoundError:pass
        for rid in self.hids:
            name='qf-native-'+rid+'.service';u=_unit(name)
            need(u.get('LoadState')in('not-found','loaded'),'source_old_unit_unknown')
            need(u.get('ActiveState')in('inactive','failed')and u.get('MainPID')=='0'and u.get('ControlPID')=='0'
              and not _cgroup_members(name),'source_old_cgroup_not_quiet')
            if u['LoadState']=='loaded':
                need(u.get('Restart')=='no'and u.get('Transient')=='yes'and
                  all(u.get(k)==''for k in('SourcePath','DropInPaths','Triggers','TriggeredBy','OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),'source_old_restart_source')
        row=self.ref['old_objects']['old_native_config']
        oldcfg=parse(fixed_copy(OLD_CONFIG_NAME,{k:row[k]for k in('bytes','sha256')}))
        need(oldcfg==self.ref['old_native_config_reference'],'source_old_config_reference')
        need(oldcfg['selected_package_sha256']==OLD_PACKAGE and utc(oldcfg['preflight']['valid_until'])<self.clock()
          and oldcfg['preflight']['run_id']==OLD_RUN,'source_old_proof_expiry')
        w=self.ref['expiry_distinctions']['strategy_static_time_literals'];r=self.old['runs'][OLD_RUN]['run']['record']
        need(w==['2026-10-25T23:10:00Z','2026-10-26T01:10:00Z']and utc(w[1])<self.clock()
          and self.ref['expiry_distinctions']['package_record_expires_at']==r['expires_at'],'source_old_strategy_window')
        row=self.ref['old_objects']['old_strategy']
        raw=protected(BASE/OLD_PACKAGE/'input/strategies/strategy.py',100000,pin={k:row[k]for k in('bytes','sha256')})
        need(sha(raw)==r['strategy_sha256']and all(v.encode()in raw for v in w),'source_old_strategy_bytes')
        row=self.ref['old_objects']['old_loaded']
        protected(BASE/OLD_PACKAGE/'state/loaded_runtime.json',50000,owner=65532,pin={k:row[k]for k in('bytes','sha256')})
        # Signed package expiry remains its original November date.
    def inventory_processes(self,allowed):
        tokens=[v['run']['record']['package_sha256'].encode()for v in self.old['runs'].values()]
        tokens+=[STOPPED098_PACKAGE.encode(),STOPPED098_RUN.encode()]
        paths=[p for p in Path('/proc').iterdir()if p.name.isdigit()]
        need(len(paths)<=8192,'source_process_scan_bound')
        for p in paths:
            try:
                cmd=_proc_read(p/'cmdline');status=(p/'status').read_text()
                group=(p/'cgroup').read_text()
            except FileNotFoundError:continue # vanished process is not a live writer
            uid=next((line.split()[1:]for line in status.splitlines()if line.startswith('Uid:')),None)
            need(uid is not None,'source_process_UID_unknown')
            need(not any(t in cmd for t in tokens)and not any(rid in group for rid in self.hids),'source_old_run_new_PID')
            if uid==['65532']*4:need(int(p.name)in allowed,'source_project_UID_extra_writer')
            if b'executor.freqtrade_native_supervisor'in cmd:
                need(int(p.name)in allowed or int(p.name)==os.getpid(),'source_extra_native_supervisor')
    def root_projection(self,c):
        dbs=c.execute('PRAGMA database_list').fetchall()
        need(any(r[1]=='main'and Path(r[2])==BASE/'consumer.sqlite3'for r in dbs),'source_caller_root_connection')
        logical=dump_connection(c);current={}
        for row in logical['tables'].get('runs',[]):
            need(type(row.get('run_id'))is str and row['run_id']not in current,'source_run_identity')
            current[row['run_id']]=row
        # Deliberately stricter finite incident: no unknown/unassigned eighth run.
        expected=self.hids|{self.record['run_id']}
        if self.inactive is not None:expected=expected|{INACTIVE_RUN}
        if self.stopped098 is not None:expected=expected|{STOPPED098_RUN}
        need(set(current)==expected,'source_complete_H_union_T')
        if self.inactive is not None:need(current[INACTIVE_RUN]==self.inactive['row'],'source_inactive_root_row')
        filtered={}
        for table,rows in logical['tables'].items():
            values=[]
            for row in rows:
                belongs=False
                if table=='runs':belongs=row['run_id']==self.record['run_id']
                elif table in('account_gate_intents','order_events'):
                    body=_json_sql(row['body'])
                    if body.get('run_id')==self.record['run_id']:
                        need(body.get('package_sha256')==self.record['package_sha256'],'source_target_root_event_binding');belongs=True
                if not belongs:values.append(row)
            filtered[table]=values
        logical['tables']=filtered
        ref=self.ref['root_consumer_database']
        if self.stopped098 is not None:
            stopped098_fresh_guard(self.stopped098,c)
            logical=_stopped098_bridge(logical,self.stopped098)
        if self.inactive is not None:
            inactive_fresh_guard(self.inactive,c)
            logical=_inactive_bridge(logical,self.inactive,ref)
        need(logical['schema']==ref['schema']and sha(post_bytes(logical))==ref['POST_logical_sha256'],'source_original_root_preimage_changed')
        return current
    def historical(self):
        result={}
        for rid,item in self.old['runs'].items():
            pkg=item['run']['record']['package_sha256']
            for n in STATE_NAMES:
                rel=pkg+'/state/'+n;desc=self.history_refs[str(BASE/rel)]
                need(desc['owner']==65532,'source_historical_owner')
                with readonly_db(BASE/rel,desc['owner'],historical_quiet=True)as c:data=dump_connection(c)
                need(data['schema']==desc['schema']and sha(post_bytes(data))==desc['logical_sha256']
                  and {k:len(v)for k,v in data['tables'].items()}==desc['table_row_counts'],'source_historical_full_logical_changed')
                if n=='trades.dryrun.sqlite':
                    want={name:sorted([{k:typed(v)for k,v in r.items()}for r in rows],key=post_bytes)for name,rows in item['tables'].items()}
                    need(all(data['tables'].get(name)==rows for name,rows in want.items()),'source_baseline_history_changed')
                    result[rid]=item['tables_sha256']
        return result
    def authority(self,c,record):
        rows=_rows(c,'SELECT run_id,status,prepared_at,record FROM runs WHERE digest=?',(record['package_sha256'],))
        need(len(rows)==1 and rows[0]['run_id']==record['run_id']and _json_sql(rows[0]['record'])==record
          and rows[0]['prepared_at']==self.doc['target_prepared_at'],'source_original_authoritative_row')
        proxy=SimpleNamespace(directory=BASE,db=BASE/'consumer.sqlite3')
        self.Consumer._check_prepared(proxy,record)
        intake_path=Path(self.d['intake_db'])
        need(intake_path==ROOT/'14_ledgers/research_intake_v1/intake.sqlite3','source_fixed_intake')
        with readonly_db(intake_path,0)as ic:
            p=_rows(ic,'SELECT status,manifest,archive FROM packages WHERE digest=?',(record['package_sha256'],))
            key=ic.execute('SELECT pubkey FROM producers WHERE producer=?',(record['producer_id'],)).fetchall()
        need(len(p)==len(key)==1 and p[0]['status']in('VERIFIED','DRYRUN'),'source_registered_verified_intake')
        archive=p[0]['archive'];need(isinstance(archive,bytes)and len(archive)==self.d['target']['archive']['bytes']
          and sha(archive)==self.d['target']['archive']['sha256'],'source_actual_archive')
        public=key[0][0];need(sha(bytes.fromhex(public))==self.d['target']['public_key_sha256'],'source_registered_public_key')
        manifest,files=self.intake.unpack(archive);K=self.contract
        K.validate_manifest(manifest,now=utc(rows[0]['prepared_at']))
        need(K.canonical(manifest)==p[0]['manifest']and K.identity_hash(manifest)==record['package_sha256']
          and manifest.get('test')is True,'source_original_manifest')
        K.verify(manifest,public);self.intake.validate_contents(manifest,files)
        # Match signed source, never re-sign/change expiry or synthesize prepared bytes.
        need(sha(files['strategy.py'])==record['strategy_sha256']and sha(files['params.json'])==record['params_sha256']
          and manifest['expires_at']==record['expires_at'],'source_signed_prepared_binding')
        # Consumer does not retain the raw profile in /input. Main must custody
        # the exact original profile here; never invent an input file/path.
        profile=fixed_copy(TARGET_PROFILE_NAME,self.d['target']['profile'])
        need(sha(profile)==record['native_profile_sha256'],'source_prepared_profile')
        original_profile=parse(profile)
        need(all(original_profile[k]==record['account_gate_scope'][k]for k in
          ('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids'))
          and original_profile['support_sha256']==record['daily_support_sha256']
          and original_profile['legacy_run_ids']==record['account_gate_scope']['legacy_run_ids']
          and original_profile['signal_ttl_seconds']==record['account_gate_scope']['signal_ttl_seconds']
          and original_profile['environment']=='TEST'and original_profile['daily_diagnostic']is False,'source_profile_scope')
        return record
    def target_runtime(self,c,stage):
        need(not self.warm or stage!='native_slot','source_warm_no_cold_or_start')
        r=self.record;base=BASE/r['package_sha256'];self.authority(c,r)
        cfgraw=protected(NATIVE_CONFIG,50000,pin=self.d['native_config'],private=True);cfg=parse(cfgraw)
        need(set(cfg)=={'selected_package_sha256','limits','preflight'}and cfg['selected_package_sha256']==r['package_sha256']
          and cfg['limits']['release_root']==str(RELEASES/(EXECUTION_SOURCE if self.warm else self.doc['effective_source_commit'])),'source_new_config_only_T')
        proxy=SimpleNamespace(directory=BASE,_authoritative=lambda record:self.authority(c,record))
        supervisor=self.N.NativeSupervisor(proxy,self.N.NativeLimits(**cfg['limits']),runner=_native_read_command)
        plan=supervisor.plan(r);need(plan['plan_sha256']==self.d['target']['plan_sha256'],'source_frozen_new_plan')
        need(sha(canonical(cfg['preflight']))==cfg['limits']['local_preflight_sha256']
          and cfg['preflight']['run_id']==r['run_id']and cfg['preflight']['plan_sha256']==plan['plan_sha256'],'source_new_proof_binding')
        if stage=='native_slot':supervisor._preflight(r,plan,cfg['preflight'])
        inp=base/'input';raw=protected(inp/'config.json',50000,pin={'bytes':(inp/'config.json').stat().st_size,'sha256':r['config_sha256']})
        config=parse(raw);keys=[k for k in('key','secret','password','uid')if config.get('exchange',{}).get(k)]
        need(config.get('dry_run')is True and not keys and config.get('order_types',{}).get('stoploss_on_exchange')is False,'source_keyless_actual_config')
        need(config.get('exchange',{}).get('pair_whitelist')==r['pairs'],'source_actual_pair')
        unit=supervisor._inspect(plan['unit'])
        if stage=='native_slot'and unit is None:
            status=c.execute('SELECT status FROM runs WHERE run_id=?',(r['run_id'],)).fetchone()
            need(status is not None and status[0]=='PREPARED'and all(not(base/'state'/name).exists()for name in
              ('loaded_runtime.json','trades.dryrun.sqlite','entry_attempts.sqlite3','account_request.json')),'source_slot_never_started')
            for table in('order_events','account_gate_intents'):
                need(not any(_json_sql(x[0]).get('run_id')==r['run_id']for x in c.execute('SELECT body FROM '+table)),
                  'source_slot_root_execution_exists')
            self.inventory_processes(set());return {'allowed_pids':set(),'config':config,'prepared':True,'loaded':False,'identity':None}
        supervisor._verify_unit(unit,plan)
        pid=int(unit['MainPID']);birth=_birth(pid)
        members=_cgroup_members(plan['unit']);need(pid in members and len(members)<=supervisor.limits.pids,'source_target_members')
        loaded_raw=protected(base/'state/loaded_runtime.json',50000,owner=65532);loaded=parse(loaded_raw)
        hb=parse(protected(base/'state/guardian_heartbeat.json',50000,owner=65532))
        need(all(loaded.get(k)==r[k]for k in('run_id','package_sha256','strategy_class','strategy_sha256','params_sha256','params_mode'))
          and loaded.get('freqtrade_version')=='2026.9'and loaded.get('dry_run')is True
          and loaded.get('exchange_credentials_present')is False
          and loaded.get('account_gate_config_sha256')==r['account_gate_config_sha256']
          and loaded.get('account_gate_source_commit')==r['account_gate_scope']['source_commit']
          and loaded.get('daily_support_sha256')==r['daily_support_sha256']
          and loaded.get('account_execution_role')==r['account_execution_role'],'source_loaded_binding')
        matches=[]
        for member in members:
            p=Path('/proc')/str(member);status=dict(x.split(':',1)for x in(p/'status').read_text().splitlines()if ':'in x)
            cmd=_proc_read(p/'cmdline').rstrip(b'\0').split(b'\0')
            if cmd==[supervisor.limits.python_entry.encode(),b'-B',b'/input/qf_runtime_bootstrap.py']:
                need([int(v)for v in status['Uid'].split()]==[65532]*4 and int(status['CapEff'],16)==0
                  and int(status['CapPrm'],16)==0 and status['NoNewPrivs'].strip()=='1'
                  and int(status['NSpid'].split()[-1])==loaded['pid']==hb['pid']
                  and _birth(member)==loaded['process_start_ticks']==hb['process_start_ticks']
                  and os.readlink(p/'ns/pid')!=os.readlink('/proc/1/ns/pid'),'source_bootstrap_kernel_binding')
                matches.append(member)
        need(len(matches)==1 and hb.get('run_id')==r['run_id']and 0<=(self.clock()-utc(hb['at'])).total_seconds()<=30,'source_bootstrap_heartbeat')
        self.inventory_processes(members)
        need(_birth(pid)==birth and supervisor._inspect(plan['unit'])==unit,'source_target_identity_changed')
        if self.warm:
            need((pid,birth,loaded['process_start_ticks'])==WARM_CHILD and sha(loaded_raw)==WARM_LOADED,
              'source_warm_same_loaded_child')
            self.warm_parent(supervisor)
        return {'allowed_pids':members,'config':config,'prepared':True,'loaded':True,'heartbeat_at':hb['at'],
          'identity':{'unit':unit,'pid':pid,'birth':birth,'bootstrap':matches[0],
            'bootstrap_birth':loaded['process_start_ticks'],'loaded_sha256':sha(loaded_raw)}}
    def target_journal(self):
        r=self.record;state=BASE/r['package_sha256']/'state'
        with readonly_db(state/'trades.dryrun.sqlite',65532)as c:
            # Unsorted SELECT order matches original collect_native's snapshot encoding.
            tables={n:_rows(c,'SELECT * FROM '+n+' LIMIT 5001')for n in('trades','orders')}
        need(all(len(v)<=5000 for v in tables.values()),'source_native_table_bound')
        snapshot=sha(json.dumps(tables,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
        with readonly_db(state/'entry_attempts.sqlite3',65532)as c:journal=dump_connection(c)
        need(sha(post_bytes(journal['schema']))==self.d['target']['journal_schema_sha256'],'source_target_journal_schema')
        need(set(journal['tables'])=={'signals','order_bindings','account_native_requests','account_native_cancel_terminal'},'source_target_exact_journal_tables')
        requests=journal['tables']['account_native_requests'];signals=journal['tables']['signals'];bindings=journal['tables']['order_bindings']
        need(len(requests)<=1 and len(signals)<=1 and len(bindings)<=64,'source_target_finite_journal')
        req=requests[0]if requests else None
        expected_key=sha((r['run_id']+'|'+self.target['pair']+'|'+self.target['signal_at']+'|long').encode())
        need(all(s['key']==expected_key for s in signals),'source_other_signal')
        if req:
            need(req['client_id']==self.target['client_order_id']and _json_sql(req['body'])==self.target
              and req['phase']in('REQUESTED','ARMED','CREATE_ATTEMPTED','ORDER_RETURNED','UNKNOWN','ABORTED_BEFORE_CREATE')
              and(req['order_id']is None or str(req['order_id']).startswith('dry_run_')),'source_unique_worker_request')
        else:need(not signals and not bindings and not tables['trades']and not tables['orders'],'source_absent_request_has_execution')
        entries=[]
        for b in bindings:
            need(b['pair']==self.target['pair']and b['kind']in('ENTRY','EXIT')and str(b['order_id']).startswith('dry_run_'),'source_worker_order_binding')
            if b['kind']=='ENTRY':
                need(b['signal_at']==self.target['signal_at'],'source_entry_signal_binding');entries.append(b)
        need(len(entries)<=1,'source_multiple_entry_dispatch')
        # New exposure may only originate from this one journal. Native rows
        # before REQUESTED, an unbound extra order, or a second trade are UNKNOWN.
        need(len(tables['trades'])<=1,'source_multiple_target_trades')
        native_ids=[]
        for order in tables['orders']:
            need(len(tables['trades'])==1 and order['ft_trade_id']==tables['trades'][0]['id']
              and order['ft_pair']==self.target['pair']and str(order['order_id']).startswith('dry_run_'),'source_target_native_order')
            native_ids.append(str(order['order_id']))
        need(len(native_ids)==len(set(native_ids))and set(native_ids)<={str(b['order_id'])for b in bindings},'source_unbound_native_order')
        if req and req['phase']=='REQUESTED':
            need(not signals and not bindings and not tables['trades']and not tables['orders']and req['order_id']is None,
              'source_REQUESTED_already_executed')
        for cancel in journal['tables']['account_native_cancel_terminal']:
            need(req is not None and cancel['client_id']==self.target['client_order_id']and cancel['order_id']==req['order_id'],'source_cancel_target')
        p=state/'account_request.json'
        local_body=None if req is None else _json_sql(req['body']);phase=None if req is None else req['phase']
        if p.exists():
            body=parse(protected(p,16384,owner=65532))
            need(set(body)=={'schema_version','intent'}and body['schema_version']==1 and body['intent']==self.target,'source_request_file_binding')
            # Preserve the original file-before-SQL-commit boundary. This is
            # neither absent nor REQUESTED and can never authorize a permit.
            if req is None:local_body=body['intent'];phase='WAIT_LOCAL_COMMIT'
        else:need(req is None,'source_journal_request_file_missing')
        return {'target_snapshot_sha256':snapshot,'local_request_body':local_body,
          'local_phase':phase,'local_order_id':None if req is None else req['order_id'],
          'signal_consumed':bool(signals),'native_dispatches':entries}
    def capture(self,c,record,stage):
        started=self.clock();begin=time.monotonic()
        need(stage in STAGES and record==self.record and self.stop_at<=started,'source_capture_binding')
        if stage in('reserve','begin_submit','revalidate'):need(c.in_transaction,'source_existing_Root_transaction')
        files=self.verify_sources();self.verify_inactive(c);self.verify_stopped098(c);self.old_quiet();self.root_projection(c);before=self.historical()
        runtime=self.target_runtime(c,stage)
        journal=({'local_phase':'NOT_STARTED','local_request_body':None,'local_order_id':None,
          'signal_consumed':False,'native_dispatches':[]}if stage=='native_slot'and not runtime['loaded']else self.target_journal())
        self.old_quiet();after=self.historical();self.root_projection(c);self.verify_inactive(c);self.verify_stopped098(c)
        final_runtime=self.target_runtime(c,stage)
        need(final_runtime['identity']==runtime['identity']and final_runtime['config']==runtime['config'],'source_runtime_changed_during_capture')
        if runtime['loaded']:
            final_journal=self.target_journal()
            committed=(journal['local_phase']=='WAIT_LOCAL_COMMIT'and final_journal['local_phase']=='REQUESTED'
              and journal['local_order_id']is None and journal['signal_consumed']is False and journal['native_dispatches']==[]
              and {**journal,'local_phase':'REQUESTED'}==final_journal)
            need(final_journal==journal or committed,'source_target_changed_during_capture')
            journal=final_journal
        need(before==after,'source_history_double_read')
        ended=self.clock();need(started<=ended and(ended-started).total_seconds()<=20 and time.monotonic()-begin<=20,'source_capture_age')
        if final_runtime['loaded']:
            need(0<=(ended-utc(final_runtime['heartbeat_at'])).total_seconds()<=30,'source_final_heartbeat_age')
        facts={'sampled_at':stamp(ended),'stop_result_sha256':RESULT_SHA,'old_kernel_reappeared':[],
          'old_run_cgroup_members':[],'old_restart_sources':[],'history_tables':after,
          'actual_config_dry_run':runtime['config']['dry_run'],'actual_runmode':'DRY_RUN',
          'credential_keys_present':[],'external_order_sources':[],'sdk_pins_verified':True,
          'effective_source_commit':self.doc['effective_source_commit'],
          'effective_code_hashes':{k:files[k]['sha256']for k in self.doc['effective_code_hashes']},
          'target_prepared_source_verified':runtime['prepared'],'target_record_config_loaded':runtime['loaded'],
          'target_stoploss_on_exchange':runtime['config']['order_types']['stoploss_on_exchange'],
          'target_runtime_identity':final_runtime['identity'],
          'target_runtime_config_sha256':sha(canonical(final_runtime['config'])),**journal}
        if self.warm:
            status=c.execute('SELECT status FROM runs WHERE run_id=?',(WARM_RUN,)).fetchone()
            facts['warm_recovery_pending']=status==('UNVERIFIED',)
            if facts['warm_recovery_pending']:self.warm_health(c,final_runtime,journal,allow_running=False)
        return facts

    def warm_parent(self,supervisor):
        from dataclasses import replace
        unit='qf-native-supervisor.service';row=_unit(unit)
        need(row.get('ActiveState')=='active' and row.get('MainPID')==str(os.getpid())
          and row.get('ControlPID')=='0' and row.get('Restart')=='no'
          and row.get('NoNewPrivileges')=='yes','source_warm_original_parent')
        parent=self.N.NativeSupervisor(self.consumer,replace(supervisor.limits,memory_bytes=128*1024**2,cpu_millis=250,pids=32),runner=_native_read_command)
        parent._cgroup(os.getpid(),'/system.slice/'+unit)
        root=Path('/sys/fs/cgroup');mem=root/'memory/system.slice'/unit;cpu=root/'cpu/system.slice'/unit;pids=root/'pids/system.slice'/unit
        number=lambda path:int(path.read_text().strip())
        cap=number(mem/'memory.limit_in_bytes');quota=number(cpu/'cpu.cfs_quota_us');period=number(cpu/'cpu.cfs_period_us')
        need(0<cap<=128*1024**2 and number(mem/'memory.memsw.limit_in_bytes')<=cap
          and number(mem/'memory.failcnt')==0 and 0<quota*1000<=period*250
          and 0<number(pids/'pids.max')<=32,'source_warm_parent_kernel_exact_caps')
        total,available=self.N._host_memory();fs=os.statvfs(BASE/WARM_PACKAGE/'state')
        need(available>=total//4 and fs.f_bavail*fs.f_frsize>=max(8000000,supervisor.limits.state_bytes//4),
          'source_warm_capacity_reserve')

    def warm_row(self,c,record,stage):
        need(self.warm and stage=='view' and record==self.record,'source_warm_view_only')
        self.warm_root(c,allow_running=False)
        return True

    def warm_root(self,c,*,allow_running):
        need(self.warm,'source_warm_v2_required')
        logical=dump_connection(c);rr=[r for r in logical['tables']['runs'] if r.get('run_id')==WARM_RUN]
        need(len(rr)==1 and rr[0]['status'] in (('UNVERIFIED','RUNNING') if allow_running else ('UNVERIFIED',)),
          'source_warm_exact_health_status')
        row=dict(rr[0],status='UNVERIFIED')
        need(row==self.warm_ref['row'],'source_warm_exact_original_row')
        rr[0]['status']='UNVERIFIED'
        logical['tables']['runs']=sorted(logical['tables']['runs'],key=post_bytes)
        need(sha(post_bytes(logical))==self.warm_ref['root_logical_sha256'],'source_warm_full_root_preimage')
        for table in ('account_gate_intents','order_events'):
            need(not any(_json_sql(r['body']).get('run_id')==WARM_RUN for r in logical['tables'][table]),
              'source_warm_no_target_root_execution')
        return row

    def warm_health(self,c,runtime,journal,*,allow_running):
        self.warm_root(c,allow_running=allow_running)
        need((runtime['identity']['pid'],runtime['identity']['birth'],runtime['identity']['bootstrap_birth'])==WARM_CHILD
          and runtime['identity']['loaded_sha256']==WARM_LOADED,'source_warm_same_loaded_child')
        need(journal['local_phase']is None and journal['local_request_body']is None
          and journal['local_order_id']is None and journal['signal_consumed']is False
          and journal['native_dispatches']==[],'source_warm_zero_dispatch')
        state=BASE/WARM_PACKAGE/'state'
        for name in STATE_NAMES:
            with readonly_db(state/name,65532)as db:logical=dump_connection(db)
            required={'trades','orders','pairlocks','trade_custom_data','wallet_history'} if name=='trades.dryrun.sqlite' else {'signals','order_bindings','account_native_requests','account_native_cancel_terminal'}
            need(required<=set(logical['tables']) and all(not logical['tables'][t] for t in required),
              'source_warm_complete_empty_journals')
            need(sha(post_bytes(logical))==WARM_TARGET_LOGICAL_SHA[name],'source_warm_exact_target_preimage')
        need(not (state.parent/'control/native_supervisor_fault.json').exists(),'source_warm_no_new_parent_fault')
        need(not (state/'account_request.json').exists() and not (state.parent/'control/account_permit.json').exists(),
          'source_warm_no_pending_file_or_permit')
        gate=parse(protected(state.parent/'control/entry_gate.json',50000))
        need(gate.get('run_id')==WARM_RUN and gate.get('package_sha256')==WARM_PACKAGE
          and gate.get('new_entries_allowed')is False,'source_warm_gate_closed')
        return True

    def warm_promotion_tail(self,c):
        runtime=self.target_runtime(c,'view');journal=self.target_journal()
        self.warm_health(c,runtime,journal,allow_running=True)
        need(0<=(self.clock()-utc(runtime['heartbeat_at'])).total_seconds()<=30,'source_warm_final_heartbeat')

def build_root_provider(consumer,doc):
    need(DESCRIPTOR_PIN_NAME==PIN_NAME and os.geteuid()==0,'source_provider_NOT_FROZEN')
    need(Path(consumer.directory)==BASE and Path(consumer.db)==BASE/'consumer.sqlite3','source_original_consumer_only')
    d=CONTROL.lstat();need(CONTROL.resolve(strict=True)==CONTROL and stat.S_ISDIR(d.st_mode)and d.st_uid==0 and not d.st_mode&0o022,'source_old_control')
    pin=protected(CONTROL/PIN_NAME,65,private=True).decode().strip()
    need(re.fullmatch('[0-9a-f]{64}',pin),'source_descriptor_pin')
    raw=protected(CONTROL/DESCRIPTOR_NAME,100000,private=True);need(sha(raw)==pin,'source_descriptor_changed')
    descriptor=parse(raw);baseline=parse(read_original_baseline(BASELINE_SHA))
    return RootProvider(consumer,doc,descriptor,baseline)

