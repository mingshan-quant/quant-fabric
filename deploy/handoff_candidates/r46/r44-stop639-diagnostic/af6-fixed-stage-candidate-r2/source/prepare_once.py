"""Main fixed TEST prepare only. No stop/start, credential, signal or admission.

SEAL is custody of the actual received signed package, not new Owner authority.
None refuses before IO. Main freezes actual pins only after independently reading
the original Intake row. Existing or partial attempts are status-only.
"""
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone
from types import SimpleNamespace
import re,fcntl,hashlib,importlib.util,json,os,sqlite3,stat,subprocess,sys

SEAL=None
CONTROLLER_HEAD=None
CONTROLLER_MANIFEST_PIN=None
CONTROLLER_CUSTODY_PIN=None
CONTROLLER_ACCOUNT_ROOT_PIN=None
PACKAGE='f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6'
RUN='dry-fa4f2ad1abc175d95d5e1c42e05223d7'
RECEIVED={'package_sha256':PACKAGE,'manifest':{'bytes':803,'sha256':'48e430e7f7ad00156c9749dc6c397b24abb02ad077e0d1cb4b50f8a8c448f9f5'},'archive':{'bytes':2580,'sha256':'b8ef50044fcf9ea28d91b25803974a57bc56d15195687ce7e86f834b612a5927'},'strategy':{'bytes':2612,'sha256':'33b00927c6255872395be813d40c29f7a5b6dfab187f198b1254013f8786101f'}}
ROOT=Path('/opt/quant-fabric')
EVENT=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
BASE=ROOT/'14_ledgers/research_consumer_v1'
RELEASE=ROOT/'06_services/research-executor-v1/releases/62c387ea2bf2de7eccac211d5a42720a1af4a4c5'
PROFILE=EVENT/'R44_ISOLATED62_AF6_PREPARE_PREREQUISITES/NATIVE_PROFILE.json'
ACCOUNT='qfthin-isolated-20261027-r2'
VERSION='3.0.0-r44-isolated-20261027-r2'
PUBKEY='75607c604ad5b866e0a0bb035b05f08fe2d6c81727d646c5a21319d414a5bd26'
START='2026-10-27T06:30:00Z'
END='2026-10-27T08:30:00Z'
HEALTH=('cloud-hub-api','cloud-hub-api-tls','cloud-hub-worker-transport-mux',
 'hermes-gateway-cloud-hub','quant-fabric-self-operating-daemon')
PROTECTED=('selected_package_sha256','limits','preflight')
def need(ok,why):
    if not ok:raise RuntimeError(why)
def stamp():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def pin(b):return {'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def encoded(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def read(path,maximum=50000,expected=None):
    path=Path(path);need(path.resolve(strict=True)==path,'PHYSICAL_FILE')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd);need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022 and s.st_size<=maximum,'PROTECTED_FILE')
        with os.fdopen(fd,'rb',closefd=False)as f:b=f.read(maximum+1)
        tail=os.fstat(fd);same=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
        need(len(b)==s.st_size and len(b)<=maximum and same(s)==same(tail)==same(path.lstat()),'FILE_CHANGED')
        if expected is not None:need(pin(b)==expected,'SOURCE_PIN')
        return b
    finally:os.close(fd)
def exclusive(path,data):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(data);f.flush();os.fsync(f.fileno())
    fd=os.open(Path(path).parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def units():
    result={}
    for name in HEALTH:
        q=subprocess.run(['/usr/bin/systemctl','show',name+'.service','--property=ActiveState,MainPID,ExecMainStartTimestampMonotonic,NRestarts'],capture_output=True,text=True,timeout=5)
        need(q.returncode==0 and not q.stderr and len(q.stdout)<4096,'HEALTH_QUERY')
        v=dict(x.split('=',1)for x in q.stdout.splitlines());need(v['ActiveState']=='active' and int(v['MainPID'])>0,'PROTECTED_SERVICE_NOT_HEALTHY');result[name]=v
    return result
def _controller():
    need(type(CONTROLLER_HEAD)is str and re.fullmatch('[0-9a-f]{40}',CONTROLLER_HEAD) and CONTROLLER_HEAD!=RELEASE.name,'ACTUAL_CONTROLLER_REQUIRED_DEFAULT_OFF')
    for v in (CONTROLLER_MANIFEST_PIN,CONTROLLER_CUSTODY_PIN,CONTROLLER_ACCOUNT_ROOT_PIN):
        need(type(v)is dict and set(v)=={'bytes','sha256'} and type(v['bytes'])is int and 0<v['bytes']<=200000 and type(v['sha256'])is str and re.fullmatch('[0-9a-f]{64}',v['sha256']),'ACTUAL_CONTROLLER_PIN_REQUIRED_DEFAULT_OFF')
    return RELEASE.parent/CONTROLLER_HEAD

def _source_files(root,manifest,custody):
    files=json.loads(read(root/'SOURCE_MANIFEST.json',200000,manifest))['files']
    need(type(files)is dict and len(files)==27,'EXACT_27_SOURCE_FILES')
    read(root/'SOURCE_CUSTODY_RECEIPT.json',200000,custody)
    for n,w in files.items():
        need(type(n)is str and not Path(n).is_absolute() and '..'not in Path(n).parts and str(Path(n))==n,'SOURCE_MEMBER_PATH')
        read(root/n,200000,{k:w[k]for k in ('bytes','sha256')})
    return files

def source_custody():
    controller=_controller()
    old=_source_files(RELEASE,{'bytes':18761,'sha256':'6e412ceb7f4527acc76419af32db1d046dc60ef4f6de2235dd0c5c3ee69dc7f5'},
      {'bytes':817,'sha256':'bfbfb2af43597e7b7e718d62e0293092503c091c52c47a99812e53a30cd0fda8'})
    new=_source_files(controller,CONTROLLER_MANIFEST_PIN,CONTROLLER_CUSTODY_PIN)
    field=lambda v:{k:v[k]for k in('bytes','sha256')};name='executor/account_native_root.py'
    need(set(old)==set(new) and name in old and field(old[name])=={'bytes':50177,'sha256':'e6ad4076b686870006695c3eca99b7099bd8c69eaacb7a05fd2f5f5761c0a26e'}
      and field(new[name])==CONTROLLER_ACCOUNT_ROOT_PIN and all(field(old[n])==field(new[n])for n in old if n!=name),'EXACT_CONTROLLER_A_PLUS_26_EXECUTION_BYTES')
    return controller,new

def components():
    controller,files=source_custody()
    need(not any(n.split('.')[0]in('executor','producer')for n in sys.modules),'CLEAN_IMPORTS_REQUIRED')
    sys.path.insert(0,str(controller));sys.dont_write_bytecode=True
    from executor import freqtrade_consumer as C,intake_v1 as I,account_native_root as A,freqtrade_native_supervisor as N
    from producer import contract_v1 as K
    for name,m in tuple(sys.modules.items()):
        if name.split('.')[0]not in('executor','producer'):continue
        p=getattr(m,'__file__',None)
        if p:need(Path(p).resolve().is_relative_to(controller) and str(Path(p).resolve().relative_to(controller))in files,'IMPORT_SOURCE')
    return SimpleNamespace(C=C,I=I,A=A,N=N,K=K,P=A._isolated_source())

def summary_connection(x,c,record=None):
    schema=x.P._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
    def rows(name):
        cur=c.execute('SELECT * FROM "'+name+'" ORDER BY '+','.join(x.A._ISOLATED_TABLES[name]));cols=[v[0]for v in cur.description]
        for row in cur:
            value=dict(zip(cols,row))
            if record is not None and name=='runs' and value['digest']==record['package_sha256']:
                need(value['run_id']==record['run_id'] and value['status']=='PREPARED' and type(value['record'])is bytes and value['record']==x.K.canonical(record),'ONLY_EXACT_NEW_PREPARED_MAY_BE_REMOVED')
                continue
            yield value
    # No new target scope, intent, or order is filtered here.
    return x.A._isolated_summary(schema,rows)
def summary(x,record=None):
    with closing(x.A.connect_ro(BASE/'consumer.sqlite3',0))as c:
        c.execute('BEGIN');return summary_connection(x,c,record)
def original_ten(x):
    raw=read(EVENT/'R44_NATIVE_WARM_CURRENT573/consumer.full.logical.json',16000000,
      {'bytes':8714890,'sha256':'49ab751900f4deb9e3b03b04b864c650708be94a6f0b2fb65154082eaafcea7a'})
    logical=json.loads(raw);del raw
    af5=x.A._isolated_af5_reference()
    need(len(logical['tables']['runs'])==9 and all(r['digest']!=af5['row']['digest']for r in logical['tables']['runs']),'EXACT_NINE_PLUS_AF5')
    logical['tables']['runs'].append(af5['row']);logical['tables']['runs'].sort(key=x.P.post_bytes)
    full=x.P.post_bytes(logical)
    need(pin(full)==x.A._ISOLATED_AF5_ROOT10,'EXACT_COMPLETE_ROOT10_BRIDGE')
    del full
    return x.A._isolated_logical_summary(logical)

def target_structure():
    return {'run_id':RUN,'package_sha256':PACKAGE,'account_gate_scope':{'environment':'TEST','exchange':'binance','account_id':ACCOUNT}}

def transaction_guard(x,c,old,consumer,*,after):
    need(c.in_transaction,'ORIGINAL_PREPARE_TRANSACTION_REQUIRED')
    rows=x.P._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=? OR run_id=?',(PACKAGE,RUN))
    if after:
        need(len(rows)==1 and rows[0]['digest']==PACKAGE and rows[0]['run_id']==RUN and rows[0]['status']=='PREPARED'
          and type(rows[0]['record'])is bytes,'EXACT_ONE_NEW_PREPARED_BLOB')
        record=json.loads(rows[0]['record']);need(x.K.canonical(record)==rows[0]['record'],'NEW_CANONICAL_RECORD')
        need(record['package_sha256']==PACKAGE and record['run_id']==RUN and record['account_gate_scope']['account_id']==ACCOUNT
          and record['account_gate_scope']['source_commit']==RELEASE.name and record['native_profile_sha256']=='a1f53df7baacd524d512b74e7f235a9a08e5f4ae5dc8fa9e25823edec8fd4595','NEW_PROFILE_RECORD_IDENTITY')
        x.K.utc(rows[0]['prepared_at']);consumer._check_prepared(record);x.A._isolated_target(record,x.P.SCOPE)
    else:
        need(not rows,'EXISTING_RUN_QUERY_ONLY');record=None
    x.A._isolated_af5_fresh_guard(record or target_structure(),c)
    need(summary_connection(x,c,record)==old,'EXACT_ROOT10_BEFORE_AFTER_PREPARE')
    need(x.K.utc(START)>datetime.now(timezone.utc),'WINDOW_ALREADY_STARTED_NO_REPLAY')

class _PrepareTransaction:
    """One original Consumer connection; guards execute inside its real transaction."""
    def __init__(self,connection,before,after):
        self.c,self.before,self.after=connection,before,after;self.begun=False
    def __enter__(self):self.c.__enter__();return self
    def execute(self,sql,*args):
        value=self.c.execute(sql,*args)
        if sql=='BEGIN IMMEDIATE':
            need(not self.begun and self.c.in_transaction,'EXACT_ONCE_PREPARE_BEGIN')
            self.begun=True;self.before(self.c)
        return value
    def __getattr__(self,name):return getattr(self.c,name)
    def __exit__(self,kind,error,tb):
        if kind is None:
            try:
                need(self.begun and self.c.in_transaction,'PREPARE_TRANSACTION_LOST')
                self.after(self.c)
            except BaseException:
                self.c.__exit__(*sys.exc_info());raise
        return self.c.__exit__(kind,error,tb)

def original_prepare_once(x,consumer,old,profile,tail_check):
    calls=0
    def connect():
        nonlocal calls
        calls+=1;need(calls==1,'ORIGINAL_PREPARE_ONE_CONNECTION')
        def after(c):
            tail_check();transaction_guard(x,c,old,consumer,after=True)
        return _PrepareTransaction(x.C.Consumer.connect(consumer),
          lambda c:transaction_guard(x,c,old,consumer,after=False),after)
    need('connect'not in consumer.__dict__,'CLEAN_PREPARE_INSTANCE')
    consumer.connect=connect
    try:
        result=consumer.prepare(PACKAGE,native_profile=profile)
        need(calls==1,'ORIGINAL_PREPARE_CONNECTION_NOT_USED');return result
    finally:del consumer.connect

class ReadonlyIntake:
    def connect(self):
        p=ROOT/'14_ledgers/research_intake_v1/intake.sqlite3';s=p.lstat()
        need(p.resolve(strict=True)==p and stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022,'INTAKE_FILE')
        c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=2);c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');return c
    def key(self,producer):
        need(producer=='local-01-qfthin','PRODUCER')
        with closing(self.connect())as c:r=c.execute('SELECT pubkey FROM producers WHERE producer=?',(producer,)).fetchone()
        need(r==(PUBKEY,),'REGISTERED_KEY');return PUBKEY
def package(x):
    with closing(ReadonlyIntake().connect())as c:
        row=c.execute('SELECT producer,status,manifest,archive,receipt FROM packages WHERE digest=?',(SEAL['package_sha256'],)).fetchone()
    need(row is not None and row[0]=='local-01-qfthin' and row[1]=='VERIFIED','ACTUAL_VERIFIED_PACKAGE_REQUIRED')
    need(pin(row[2])==SEAL['manifest'] and pin(row[3])==SEAL['archive'],'ACTUAL_PACKAGE_PINS')
    m,files=x.I.unpack(row[3]);x.K.validate_manifest(m);x.K.verify(m,ReadonlyIntake().key(m['producer_id']));x.I.validate_contents(m,files)
    need(x.K.canonical(m)==row[2] and x.K.identity_hash(m)==SEAL['package_sha256'],'INTAKE_MANIFEST')
    need(m['test']is True and m['package_version']==VERSION and m['strategy_class']=='QFDiagShort1mV3','TEST_VERSION')
    signer=ROOT/'11_packages/research_intake_v1/68784b0abe7761005aea1be7116a232daf2dbc0b-r26/producer/eth_test_short_v3.py'
    raw=read(signer,expected={'bytes':10379,'sha256':'6fc64d72ea224799b2da060cc04e66c4d02066ce96e0b96bd568cbdd1951a1ac'})
    module={ '__name__':'fixed_signer_pure_source','__file__':str(signer)};exec(compile(raw,str(signer),'exec'),module)
    expected,ef=module['payload'](x.K.utc(m['generated_at']),x.K.utc(START),pair='ETH/USDT:USDT',version=VERSION,slots=24)
    need({k:v for k,v in m.items()if k!='signature'}==expected and files==ef,'FROZEN_DIAGNOSTIC_CONTENTS')
    need(files['params.json']==b'{}\n' and pin(files['strategy.py'])==SEAL['strategy'],'DEFAULTS_STRATEGY_BINDING')
    need(x.K.utc(START)>datetime.now(timezone.utc),'WINDOW_ALREADY_STARTED_NO_REPLAY')
    return m,files,row[4]
def prepare(identity_check):
    need(SEAL==RECEIVED,'ACTUAL_AF6_SEAL_NOT_FROZEN');_controller()
    need(os.geteuid()==0 and callable(identity_check),'ORIGINAL_ROOT_WRAPPER')
    identity_check();x=components();package(x)
    read(RELEASE/'SOURCE_MANIFEST.json',expected={'bytes':18761,'sha256':'6e412ceb7f4527acc76419af32db1d046dc60ef4f6de2235dd0c5c3ee69dc7f5'})
    raw=read(PROFILE,16384,{'bytes':1120,'sha256':'a1f53df7baacd524d512b74e7f235a9a08e5f4ae5dc8fa9e25823edec8fd4595'})
    cfg=json.loads(raw);need(cfg['account_id']==ACCOUNT and cfg['legacy_run_ids']==[] and cfg['source_commit']==RELEASE.name and cfg['daily_diagnostic']is False,'PROFILE_SCOPE')
    old=original_ten(x)
    pkg=SEAL['package_sha256'];run='dry-'+hashlib.sha256((pkg+':freqtrade2026.9:v1').encode()).hexdigest()[:32]
    work=EVENT/('R44_ISOLATED_PREPARE_ONCE_'+pkg)
    need(not os.path.lexists(work) and not os.path.lexists(BASE/pkg),'EXISTING_ATTEMPT_QUERY_ONLY')
    fd=os.open(BASE/'single_bot.lock',os.O_RDWR|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd);need(stat.S_ISREG(st.st_mode)and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022,'ORIGINAL_LOCK')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        health=units();need(summary(x)==old,'OLD_ROOT_CHANGED');package(x);identity_check()
        with closing(x.A.connect_ro(BASE/'consumer.sqlite3',0))as c:
            need(not c.execute('SELECT 1 FROM runs WHERE digest=? OR run_id=?',(pkg,run)).fetchone(),'EXISTING_RUN_QUERY_ONLY')
            need(not c.execute('SELECT 1 FROM account_gate_scope WHERE scope=?',(json.dumps(['TEST','binance',ACCOUNT],separators=(',',':')),)).fetchone(),'NEW_SCOPE_ALREADY_EXISTS')
        work.mkdir(mode=0o700);exclusive(work/'INTENT.json',encoded({'at':stamp(),'kind':'ORIGINAL_CONSUMER_PREPARE_ONLY','source':RELEASE.name,'package':pkg,'run':run,'received_pins':SEAL,'stop':False,'start':False,'LIVE':False}))
        exclusive(work/'NATIVE_PROFILE.json',raw)
        backup=work/'consumer.before_prepare.sqlite3';exclusive(backup,b'')
        with closing(x.A.connect_ro(BASE/'consumer.sqlite3',0))as source,closing(sqlite3.connect(backup))as destination:
            source.backup(destination);need(destination.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'BACKUP_INTEGRITY')
            need(summary_connection(x,destination)==old,'COMPLETE_BACKUP_LOGICAL_MISMATCH')
        bfd=os.open(backup,os.O_RDONLY|os.O_NOFOLLOW)
        try:os.fsync(bfd)
        finally:os.close(bfd)
        need(summary(x)==old and units()==health,'STATE_CHANGED_AFTER_BACKUP');package(x);identity_check()
        consumer=object.__new__(x.C.Consumer);consumer.directory=BASE;consumer.db=BASE/'consumer.sqlite3';consumer.intake=ReadonlyIntake()
        def tail_check():
            need(units()==health,'PROTECTED_HEALTH_CHANGED_BEFORE_COMMIT');source_custody();package(x);identity_check()
        record=original_prepare_once(x,consumer,old,work/'NATIVE_PROFILE.json',tail_check)
        need(record['resumed']is False and record['run_id']==run,'NO_IMPLICIT_RESUME');record=consumer._authoritative(record)
        x.A._isolated_target(record,x.P.SCOPE);need(summary(x,record)==old and units()==health,'OLD_ROOT_OR_HEALTH_CHANGED')
        with closing(x.A.connect_ro(consumer.db,0))as c:
            c.execute('BEGIN');rows=x.P._rows(c,'SELECT * FROM runs WHERE digest=?',(pkg,));need(len(rows)==1 and rows[0]['status']=='PREPARED','PREPARED_ROW')
            row={k:x.P.typed(v)for k,v in rows[0].items()}
        result={'at':stamp(),'kind':'CONSUMER_PREPARED_INPUTS_ONLY_QUOTA_NOT_YET_MOUNTED','row':row,'record':record,
            'profile':pin(raw),'source_commit':RELEASE.name,'controller_source_commit':CONTROLLER_HEAD,'controller_manifest':CONTROLLER_MANIFEST_PIN,'controller_custody':CONTROLLER_CUSTODY_PIN,'old_root_summary':old,'old_ledger_unchanged':True,
            'filesystem_quota_ready':False,'stop':False,'start':False,'financial_admission':False,'LIVE':False}
        exclusive(work/'CONSUMER_COMMITTED.json',encoded(result));exclusive(work/'RESULT.json',encoded(result))
        return result
    except BaseException as exc:
        if work.exists() and not (work/'FAILURE.json').exists():exclusive(work/'FAILURE.json',encoded({'at':stamp(),'type':type(exc).__name__,'reason':str(exc)[:500],'disposition':'QUERY_ONLY_NO_RETRY_OR_CLEANUP'}))
        raise
    finally:os.close(fd)
