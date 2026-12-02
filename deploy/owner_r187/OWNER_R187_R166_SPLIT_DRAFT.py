"""One frozen Owner LIVE successor adoption; review candidate, never a general CLI.

Main must freeze the adjacent META only after real receipt/prepare. Import is
inert. prepare() reads only; it never constructs Consumer/Intake/AccountGate,
prepares a package, creates a table, formats/mounts state or stops a service.
"""
from pathlib import Path
from contextlib import closing, contextmanager, ExitStack
from datetime import datetime, timezone, timedelta
import base64, fcntl, hashlib, importlib.util, json, os, re, sqlite3, stat, subprocess, sys, time

HOME = Path('/opt/quant-fabric')
ROOT = HOME/'14_ledgers/research_live_consumer_v1'
CFGDIR = HOME/'09_configs/research_executor_v1'
CONFIG, DEPLOY, SWITCH = [CFGDIR/n for n in ('native_live_runtime.json','live_deployment.json','live_switch.json')]
DROP = Path('/etc/systemd/system/qf-native-supervisor.service.d/live.conf')
WRAPPER = Path('/usr/local/sbin/qf-live')
SELECTION = ROOT/'native_test_rotation.json'
PARENT = 'qf-native-supervisor.service'
META_NAME = 'OWNER_R187_DYNAMIC_ADOPTION_META.json'
BEFORE_POST_META_NAME = 'OWNER_R187_BEFORE_POST_META.json'
SOURCE_BASE = 'df6a8593828941eb58a8693c9ca04b83b562b893'
CANDIDATES = Path('/var/lib/quant-fabric-r51-engineering/candidates')
FAILED_BOOTSTRAP_SHA256 = 'd9a30b59376af0d951ef4a127221948d17f68ec3b82309bbbb99c8b02ebf17ea'


def need(ok, code):
    if not ok: raise RuntimeError(code)


def sha(raw): return hashlib.sha256(raw).hexdigest()
def wire(value): return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def blob(value): return value.encode() if isinstance(value,str) else value

def receiver_source_commit(m):
    commit=m.get('receiver_source_commit',m['source_commit'])
    need(type(commit)is str and re.fullmatch('[0-9a-f]{40}',commit),'RECEIVER_SOURCE_REQUIRED')
    return commit

def predecessor_status(m):
    proof=m.get('uninitialized_predecessor')
    need(proof is None or type(proof)is dict and set(proof)=={'kind','work','selection_sha256','failure_sha256'}
         and proof['kind']=='R185_EXECUTOR_IMPORT_FAILED'
         and all(type(proof[k])is str and re.fullmatch('[0-9a-f]{64}',proof[k])
                 for k in ('selection_sha256','failure_sha256')),'PREDECESSOR_INITIALIZATION_REQUIRED')
    return 'RUNNING' if proof is None else 'UNVERIFIED'


def read(path, maximum=4_000_000, owner=0):
    path=Path(path);need(path.is_absolute() and path.resolve(strict=True)==path,'PHYSICAL_FILE_REQUIRED')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        before=os.fstat(fd)
        need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and before.st_uid==owner
             and not before.st_mode&0o022 and before.st_size<=maximum,'PROTECTED_FILE_REQUIRED')
        raw=os.read(fd,maximum+1);after=os.fstat(fd)
        need(len(raw)==before.st_size and (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'FILE_CHANGED_INSPECT')
        return raw
    finally:os.close(fd)


def window():
    now=datetime.now(timezone(timedelta(hours=9)))
    need(not (6,30)<=(now.hour,now.minute)<(7,30),'WAIT_0630_0730_JST')


def command(argv, timeout=45):
    result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,
        env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8'})
    need(result.returncode==0,'COMMAND_UNKNOWN_INSPECT')
    need(len(result.stdout)<=250_000 and len(result.stderr)<=50_000,'COMMAND_OUTPUT_BOUND')
    return result.stdout


@contextmanager
def sql(path, *, write=False):
    path=Path(path);st=path.lstat()
    need(path.resolve(strict=True)==path and stat.S_ISREG(st.st_mode) and st.st_nlink==1
         and st.st_uid==0 and not st.st_mode&0o022,'PROTECTED_ROOT_DATABASE_REQUIRED')
    c=sqlite3.connect(path.as_uri()+('?mode=rw' if write else '?mode=ro'),uri=True,timeout=5,isolation_level=None)
    try:
        c.execute('PRAGMA trusted_schema=OFF')
        if not write:c.execute('PRAGMA query_only=ON')
        else:c.execute('PRAGMA synchronous=FULL')
        c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield c
        if write:c.commit()
    except BaseException:
        c.rollback();raise
    finally:c.close()


def meta():
    path=Path(__file__).with_name(META_NAME);raw=read(path,maximum=100_000)
    pin=globals().get('_PINNED_META_SHA256')
    need(type(pin)is str and re.fullmatch('[0-9a-f]{64}',pin) and sha(raw)==pin,'EXTERNAL_META_PIN_REQUIRED_OR_CHANGED')
    m=json.loads(raw)
    need(m.get('ready') is True,'META_NOT_FROZEN_INSPECT')
    need(sha(read(Path(__file__),maximum=100_000))==m['operator_sha256'],'OPERATOR_CHANGED')
    # This post-prepare recipe is already externally pinned, including its
    # operator, full release/profile and both records. Do not force every later
    # component adoption to the historical R185 source; verify those pins below.
    predecessor_status(m)
    for key in ('source_commit','old_package_sha256','package_sha256','old_record_sha256','record_sha256',
                'manifest_sha256','old_manifest_sha256','profile_sha256','new_runtime_sha256',
                'old_policy_hash','new_policy_hash','archive_sha256','standby_profile_sha256'):
        need(type(m[key]) is str and re.fullmatch('[0-9a-f]{40}' if key=='source_commit' else '[0-9a-f]{64}',m[key]),'META_HASH_REQUIRED_'+key)
    standby_manifest_pin(m)
    for key in ('old_run_id','run_id'):need(re.fullmatch('live-[0-9a-f]{32}',m[key]),'META_LIVE_RUN_REQUIRED')
    need(m['run_id']!=m['old_run_id'] and m['package_sha256']!=m['old_package_sha256'],'DISTINCT_SUCCESSOR_REQUIRED')
    need(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,150}',m['tag']),'FIXED_TAG_REQUIRED')
    releases=HOME/'06_services/research-executor-v1/releases'
    need(Path(m['release'])==releases/m['tag'] and Path(m['old_release']).parent==releases
         and m['standby']==m['release']+'-standby','FIXED_RELEASE_PARENT')
    work=Path(__file__).resolve().parent
    need(work==Path(m['work']) and work.parent==CANDIDATES,'FIXED_CANDIDATE_DIRECTORY')
    return m


def verify_release(path, expected, source=None, profile_pin=None):
    path=Path(path);raw=read(path/'SOURCE_MANIFEST.json',maximum=100_000)
    need(sha(raw)==expected,'SOURCE_MANIFEST_CHANGED');manifest=json.loads(raw)
    if source:need(manifest['source_commit']==source,'SOURCE_COMMIT_CHANGED')
    files=manifest['files'];need(type(files)is dict and files,'SOURCE_FILES_REQUIRED')
    for name,pin in files.items():
        need(type(name)is str and not Path(name).is_absolute() and '..'not in Path(name).parts,'SOURCE_MEMBER_PATH')
        need(sha(read(path/name))==pin,'SOURCE_MEMBER_CHANGED')
    if profile_pin is None and manifest.get('scope')=='INACTIVE_PARENT_AND_FUTURE_WORKER_ONLY':
        profile_pin=manifest.get('live_prepare_profile_sha256')
        need(manifest.get('runtime_financial_profile_separate') is True
             and type(profile_pin) is str and re.fullmatch('[0-9a-f]{64}',profile_pin),
             'PREDECESSOR_WORKER_PROFILE_PIN_REQUIRED')
    if profile_pin:
        raw=read(path/'live-profile.json',maximum=16_384);need(sha(raw)==profile_pin,'PROFILE_CHANGED');profile=json.loads(raw)
        hashes=profile['support_sha256'];support=path/'live-input-support'
        need(Path(profile['support_directory'])==support,'SUPPORT_DIRECTORY_CHANGED')
        for name,pin in hashes.items():
            need(not Path(name).is_absolute() and '..'not in Path(name).parts,'SUPPORT_MEMBER_PATH')
            need(sha(read(support/name,maximum=100_000))==pin,'SUPPORT_MEMBER_CHANGED')
        allowed={name for name in files if name.endswith('.py')}|{'live-input-support/'+name for name in hashes}
        need({str(p.relative_to(path))for p in path.rglob('*.py')}==allowed and not list(path.rglob('__pycache__')),'SOURCE_EXACT_PYTHON_SET')
        return manifest,profile
    return manifest,None


def standby_manifest_pin(m):
    pin=m.get('standby_manifest_sha256',m['manifest_sha256'])
    need(type(pin)is str and re.fullmatch('[0-9a-f]{64}',pin),'STANDBY_MANIFEST_PIN_REQUIRED')
    return pin


def verify_standby_release(m,manifest,profile):
    if 'standby_manifest_sha256'in m:
        need(m['standby']==m['release']+'-standby','STANDBY_ROLE_PATH_CHANGED')
    standby,standby_profile=verify_release(m['standby'],standby_manifest_pin(m),
        m['source_commit'],m['standby_profile_sha256'])
    if 'standby_manifest_sha256'in m:
        name='live-profile.json'
        need(manifest['files'].get(name)==m['profile_sha256']
             and standby['files'].get(name)==m['standby_profile_sha256'],'STANDBY_PROFILE_MANIFEST_BINDING')
        expected=dict(manifest,files={**manifest['files'],name:m['standby_profile_sha256']})
        if 'live_prepare_profile_sha256'in expected:
            need(expected['live_prepare_profile_sha256']==m['profile_sha256'],'STANDBY_PROFILE_MANIFEST_BINDING')
            expected['live_prepare_profile_sha256']=m['standby_profile_sha256']
        need(standby==expected,'STANDBY_SOURCE_CHANGED')
    need(standby['tag']==m['tag'],'STAGED_TAG_CHANGED')
    need({k:v for k,v in standby_profile.items()if k!='support_directory'}==
         {k:v for k,v in profile.items()if k!='support_directory'},'STANDBY_COMPATIBILITY_CHANGED')
    return standby,standby_profile


def modules(m):
    sys.dont_write_bytecode=True;os.environ['QF_EXECUTION_ENVIRONMENT']='LIVE'
    sys.path.insert(0,m['release'])
    from executor import freqtrade_native_supervisor as N,native_recovery_v1 as R
    from executor.freqtrade_consumer import Consumer,config_for
    # The target must recheck admission during both preparation and selection.
    need(callable(getattr(Consumer,'check_live_selection',None)),'TARGET_LIVE_SELECTION_UNSUPPORTED')
    from executor.live_ctl import Controller
    from executor.native_test_rotation import atomic,runtime_configuration
    from executor.live_selection_v1 import selection_lock
    from executor.position_policy import policy_for,validate_policy
    from executor.account_gate_v1 import digest,encoded,HELD
    from executor.freqtrade_supervisor import collect_native
    from executor.native_prepare_profile import check_profile,require_runtime_adapter
    from executor.live_venue_v1 import BinanceReads
    if 'commission_source' in m:
        from executor.live_account_v1 import CommissionProvider,commission_policy
        commission_source=commission_policy(m['commission_source'])
        need(commission_source['reader_source_commit']==m['source_commit'],
             'CURRENT_FEE_READER_SOURCE_CHANGED')
    from executor.intake_v1 import Intake,unpack,validate_contents
    from producer.contract_v1 import canonical,identity_hash,validate_manifest,verify
    class ReadOnlyIntake:
        db=HOME/'14_ledgers/research_intake_v1/intake.sqlite3'
        directory=db.parent
        def connect(self):return sql(self.db)
        key=Intake.key
    class ReadOnlyConsumer(Consumer):
        def __init__(self):self.directory=ROOT;self.db=ROOT/'consumer.sqlite3';self.intake=ReadOnlyIntake()
        def connect(self):return sql(self.db)
    return locals()


# Only retry temporary failures of an idempotent fee GET. The frozen reader
# exposes status codes but does not expose Retry-After; rate limits stay terminal here.
RETRYABLE_FEE_READ = {'live_read_network','live_read_http_502','live_read_http_503','live_read_http_504'}
FEE_ERROR_CODES = RETRYABLE_FEE_READ | {'live_read_decimal','live_read_redirect','live_read_http_status',
    'live_read_endpoint','live_read_parameters','live_read_symbol','live_read_json','live_read_commission_schema',
    'live_read_response_bound','commission_source_pair','commission_source_capacity'}


def fee_read_code(value):
    if isinstance(value,str) and (value in FEE_ERROR_CODES or re.fullmatch(r'live_read_http_[1-5][0-9]{2}',value)):
        return value
    return 'UNCLASSIFIED'


def current_execution_commission(p, *, publish=False, refresh=False, candidate=False):
    """Use the verified release's reader before any new Child/trade DB exists.

    Precheck captures only. Only the existing Owner continuation publishes;
    no signed package, gate, permit or financial record is changed here.
    """
    need(type(candidate) is bool, 'CURRENT_FEE_CANDIDATE_FLAG')
    if 'commission_source' not in p['m']:return None
    policy=p['D']['commission_source']
    provider_key='_candidate_fee_provider' if candidate else '_current_fee_provider'
    capture_key='_candidate_fee_capture' if candidate else '_current_fee_capture'
    provider=p.get(provider_key)
    if provider is None:
        provider=p['D']['CommissionProvider'](p['consumer'].directory,policy,**({'candidate':True} if candidate else {}))
        p[provider_key]=provider
    captured=p.get(capture_key)
    required=set(p['m'].get('required_execution_commission_pairs') or ())
    registered=bool(p['m'].get('expected_probe_plan_sha256') and required)
    # bind_current_predecessor supplies this verified in-memory preview. Freeze
    # deletes it before publication, and recovery binds the on-disk META instead.
    may_retry=(registered and isinstance(globals().get('_READONLY_BEFORE_POST_META'),bytes)
               and captured is None and not refresh and not publish)
    if refresh or captured is None or datetime.now(timezone.utc)>=datetime.fromisoformat(
            captured['packet']['valid_until'].replace('Z','+00:00')):
        captured=provider.capture(p['oldrec'])
    for attempt in (1,2):
        missing=required.difference(captured['obtained_pairs'])
        if not missing:break
        errors=captured['errors']
        retry=(may_retry and attempt==1 and bool(captured['obtained_pairs']) and missing<=errors.keys()
               and all(code in RETRYABLE_FEE_READ for code in errors.values()))
        if registered:
            # Only validated market identities and fixed public codes leave this
            # boundary; the HTTP body, signed URL and account stay in the reader.
            detail={name:fee_read_code(errors.get(name)) for name in sorted(missing)
                    if re.fullmatch(r'[A-Z0-9]+/USDT:USDT',name)}
            print(json.dumps({'state':'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING','attempt':attempt,
                              'missing':detail,'retry':retry},sort_keys=True),file=sys.stderr,flush=True)
        need(retry,'CURRENT_REQUIRED_COMMISSION_PAIRS_MISSING')
        # Complete fresh capture through the same bound reader. Never merge two
        # packets or inherit the first read's clock / cache compare-and-swap pin.
        captured=provider.capture(p['oldrec'])
    p[capture_key]=captured
    if publish:
        need(provider.publish(captured)=='RECEIVED','CURRENT_FEE_PUBLICATION_UNKNOWN_INSPECT')
    result={'state':'CURRENT_EXECUTION_FEE_PUBLISHED'if publish else'READONLY_CURRENT_EXECUTION_FEE_CAPTURED',
        'sha256':sha(captured['raw']),'valid_until':captured['packet']['valid_until'],
        'observed_at':captured['observed_at'],'reader_source_commit':policy['reader_source_commit'],
        'producer_id':captured['packet']['producer_id'],'account_scope':captured['packet']['account_scope'],
        'obtained_pairs':captured['obtained_pairs'],'missing_pairs':sorted(captured['errors']),
        'financial_write':False,'cache_published':publish}
    p['public']['current_execution_commission']=result
    return result


def read_preimages(m,oldbase,newbase=None,*,held=None,before_post=False):
    expected={CONFIG,DEPLOY,SWITCH,DROP,WRAPPER,SELECTION,oldbase/'input/binding.json',
        oldbase/'control/native_current_start_attempt.json',oldbase/'control/native_rotation_clock.json',
        oldbase/'input/config.json',oldbase/'input/manifest.json'}
    absent_allowed={SELECTION}
    if predecessor_status(m)=='UNVERIFIED':
        expected.add(oldbase/'input/qf_runtime_bootstrap.py')
        absent_allowed.add(oldbase/'control/native_rotation_clock.json')
    if newbase is not None:
        expected|={newbase/'input/binding.json',newbase/'control/owner_live_switch.json'}
        absent_allowed.add(newbase/'control/owner_live_switch.json')
    need(set(m['preimages'])=={str(p)for p in expected},'EXACT_PREIMAGE_SET_REQUIRED')
    result={};accepted_wait=False
    for p in expected:
        pin=m['preimages'][str(p)]
        if p==DROP and held is not None:
            raw=held['previous'][DROP];marker=held['work']/'CUTOVER_IN_PROGRESS'
            need(held.get('before_post')is True and Path(m['work'])==held['work']and sha(raw)==pin,
                 'HELD_LOGICAL_DROP_PREIMAGE_CHANGED')
            need(read(DROP)==fenced_drop(raw,marker)and read(marker)==marker_bytes(held),'HELD_PHYSICAL_FENCE_CHANGED')
            result[p]=raw;continue
        if pin is None:
            if (p==SELECTION and before_post and newbase is None and held is None
                    and os.path.lexists(p)):
                raw=read(p);prior=json.loads(raw)
                need(prior.get('old')==m['old_package_sha256']and prior.get('phase')in('WAIT_PACKAGE','CANDIDATE_REJECTED'),
                     'PRIOR_WAITING_SELECTION_CHANGED')
                result[p]=raw;accepted_wait=True;continue
            need(p in absent_allowed and not os.path.lexists(p),'EXPECTED_ABSENCE_CHANGED');result[p]=None
        else:
            raw=read(p);need(sha(raw)==pin,'PREIMAGE_CHANGED_INSPECT');result[p]=raw
    if accepted_wait:
        prior=json.loads(result[SELECTION])
        if ('before'in prior or prior.get('stop_intent_recovered_to_same_run')or prior.get('SQL_rollback_resumed_same_run')):
            need('before'in prior and base64.b64decode(prior['before'],validate=True)==result[CONFIG],
                 'PRIOR_WAITING_CONFIGURATION_CHANGED')
    return result


def record(c,digest,run,pin,status):
    row=c.execute('SELECT run_id,status,prepared_at,record FROM runs WHERE digest=?',(digest,)).fetchone()
    need(row is not None and row[0]==run and row[1]==status and sha(blob(row[3]))==pin,'RUN_ROW_CHANGED_INSPECT')
    return json.loads(row[3]),row


def no_pending(c,m):
    from executor.account_gate_v1 import HELD
    need(c.execute('SELECT count(*) FROM account_gate_intents WHERE scope=? AND state IN ('+','.join('?'for _ in HELD)+')',
        (m['account_scope'],*HELD)).fetchone()[0]==0,'HELD_INTENT_DEFER')


def known_pending(c,m):
    from executor.account_gate_v1 import HELD
    rows=c.execute('SELECT intent_id,body,state,order_id,client_order_id,strategy_id,signal_id FROM account_gate_intents WHERE scope=? AND state IN ('+','.join('?'for _ in HELD)+')',
        (m['account_scope'],*HELD)).fetchall()
    need(all(row[2]=='ORDER_KNOWN'for row in rows),'HELD_INTENT_DEFER')
    for row in rows:
        body=json.loads(row[1])
        need(tuple(row[4:])==tuple(body[k]for k in('client_order_id','strategy_id','signal_id')),
             'HELD_ORDER_COLUMNS_UNKNOWN')
    return [row[:4]for row in rows]


def known_order_intents(p,snap,journal):
    """Read original scoped IDs and worker bindings; never construct a writing Gate."""
    from executor.account_native_root import NativeAccountRoot
    from types import SimpleNamespace
    reader=SimpleNamespace(uid=p['old'].limits.uid,record=p['oldrec'])
    rows=p.get('held_order_intents',[]);trades={t['id']:t for t in snap['trades']}
    for identity,raw,state,order_id in rows:
        body=json.loads(raw)
        need(state=='ORDER_KNOWN'and body['intent_id']==identity and body['scope']==p['m']['account_scope']
             and body['run_id']==p['m']['old_run_id']and body['package_sha256']==p['m']['old_package_sha256']
             and body['policy_sha256']==p['m']['old_policy_hash']
             and body['execution_version']==p['oldrec']['account_gate_scope']['source_commit']
             and body['strategy_id']==p['oldrec']['strategy_class']and body['pair']in p['oldrec']['pairs'],
             'HELD_ORDER_BINDING_UNKNOWN')
        matched=[o for o in snap['orders']if o['ft_pair']==body['pair']
                 and NativeAccountRoot.scoped_order_id(reader,o['order_id'],o['ft_pair'])==order_id]
        need(len(matched)==1,'HELD_ORIGINAL_ORDER_UNKNOWN');order=matched[0];trade=trades[order['ft_trade_id']]
        need(trade['strategy']==body['strategy_id']and order['ft_order_side']==('sell'if trade['is_short']else'buy'),
             'HELD_ORIGINAL_ENTRY_UNKNOWN')
        local,native=NativeAccountRoot.worker_row(reader,{'state_path':p['oldbase']/'state','record':p['oldrec']},body['client_order_id'])
        original={k:v for k,v in body.items()if k not in('scope','expires_at','policy_sha256')}
        required={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256',
                  'execution_version','strategy_id','pair','notional','leverage'}
        need(required<=set(original)<=required|{'fee_rate','order_plan','position_plan','commission_quote'},
             'HELD_ORDER_REQUEST_UNKNOWN')
        need(local is not None and local['phase']=='ORDER_RETURNED'
             and local['body']==original
             and local['order_id']==str(order['order_id'])and native is not None and native[1]==str(order['order_id']),
             'HELD_WORKER_ORDER_UNKNOWN')
        wire=journal.execute('SELECT body,seed,state,returned FROM live_wire_v1 WHERE client_id=?',
                             (body['client_order_id'],)).fetchone()
        need(wire is not None and wire[2]=='ADOPTED'and wire[3]is not None,'HELD_WIRE_ORDER_UNKNOWN')
        sent,seed,returned=json.loads(wire[0]),json.loads(wire[1]),json.loads(wire[3])
        need(sent['run_id']==body['run_id']and sent['symbol']==body['pair']
             and seed['kind']=='ENTRY'and seed['pair']==body['pair']and seed['signal_at']==body['signal_at']
             and returned['clientOrderId']==body['client_order_id']and returned['symbol']==body['pair']
             and str(returned['id'])==str(order['order_id']),'HELD_WIRE_BINDING_UNKNOWN')
    return len(rows)


def old_financial_source_matches(scope,deployment,switch,manifest,profile=None,prepared_profile_sha256=None):
    if scope!=deployment or scope!=switch:return False
    if scope==manifest['source_commit']:return True
    if manifest.get('runtime_financial_profile_separate') is not True:return False
    if manifest.get('scope')=='INACTIVE_PARENT_ONLY':return True
    return (manifest.get('scope')=='INACTIVE_PARENT_AND_FUTURE_WORKER_ONLY'
            and type(profile) is dict and profile.get('source_commit')==scope
            and type(prepared_profile_sha256) is str
            and prepared_profile_sha256==manifest.get('live_prepare_profile_sha256'))


def predecessor_runtime(N, consumer, cfg, record, manifest, profile, deployment, switch):
    """Resolve the running predecessor without changing its financial binding."""
    source = record['account_gate_scope']['source_commit']
    proof = cfg.get('preflight', {})
    if proof.get('schema') != 'native_live_maintenance_ft11_v1':
        need(old_financial_source_matches(source, deployment['source_commit'], switch['source_commit'],
                                          manifest, profile, record.get('native_profile_sha256')),
             'OLD_RELEASE_SOURCE_CHANGED')
        return N.NativeSupervisor(consumer, N.NativeLimits(**cfg['limits'])), record['freqtrade_version_required'], None

    need(manifest.get('scope') == 'REVIEWED_LIVE_FT11_EXISTING_RUN_MAINTENANCE_SOURCE'
         and cfg['selected_package_sha256'] == proof['package_sha256'] == record['package_sha256']
         and proof['run_id'] == record['run_id'], 'OLD_MAINTENANCE_SELECTION_CHANGED')
    old = N._configured_supervisor(consumer, cfg)
    old._maintenance_owner(record, switch)
    previous = N._maintenance_previous_runtime(consumer, cfg, old.maintenance)
    prior_release = json.loads(previous)['limits']['release_root']
    verify_release(prior_release, manifest['base_manifest_sha256'], manifest['base_source'])
    old._preflight(record, old.plan(record), proof)
    need(source == deployment['source_commit'] == switch['source_commit'], 'OLD_RELEASE_SOURCE_CHANGED')
    raw = read(Path(deployment['release_root'])/'live-profile.json', maximum=16384)
    need(sha(raw) == record['native_profile_sha256'] and json.loads(raw)['source_commit'] == source,
         'OLD_MAINTENANCE_FINANCIAL_PROFILE_CHANGED')
    engine = old.limits.execution_profile['engine']['freqtrade_version']
    return old, engine, previous


def maintenance_child(old, record):
    """Bind a held worker to the original process even after the parent observation expires."""
    plan = old.plan(record)
    unit = 'qf-native-'+record['run_id']+'.service'
    row = old._inspect(unit)
    old._verify_unit(row, plan)
    loaded = json.loads(read(old.consumer.directory/record['package_sha256']/'state/loaded_runtime.json',
                             maximum=100000, owner=old.limits.uid))
    heartbeat = old.check_loaded_process(record, loaded)
    cursor = heartbeat.get('analysis_cursor')
    need(heartbeat.get('new_entries_allowed') is False and heartbeat.get('reason') == 'native_live_maintenance_entries_closed'
         and isinstance(cursor,dict) and cursor.get('state') in ('CACHED_AFTER_PROCESS','CURSOR_UNAVAILABLE')
         and loaded['live_maintenance_sha256'] == old.maintenance,
         'OLD_MAINTENANCE_CHILD_OPEN_OR_CHANGED')
    invocation = command(['/usr/bin/systemctl','show',unit,'--property=InvocationID','--value']).decode().strip()
    need(re.fullmatch('[0-9a-f]{32}',invocation) and invocation != '0'*32, 'OLD_CHILD_INVOCATION_UNKNOWN')
    return dict(invocation=invocation, main_pid=int(row['MainPID']), process_start_ticks=loaded['process_start_ticks'],
                generation=old.maintenance, reserved_at=old._maintenance_reservation(record, plan))


def active_child(old, record):
    """Bind the running original unit and worker before an early handoff."""
    unit='qf-native-'+record['run_id']+'.service'
    plan=old.plan(record)
    row=old._inspect(unit)
    old._verify_unit(row,plan)
    loaded=json.loads(read(old.consumer.directory/record['package_sha256']/'state/loaded_runtime.json',
                           maximum=100000,owner=old.limits.uid))
    old.check_loaded_process(record,loaded)
    invocation=command(['/usr/bin/systemctl','show',unit,'--property=InvocationID','--value']).decode().strip()
    need(re.fullmatch('[0-9a-f]{32}',invocation) and invocation!='0'*32,'OLD_CHILD_INVOCATION_UNKNOWN')
    return dict(invocation=invocation,main_pid=int(row['MainPID']),
                process_start_ticks=loaded['process_start_ticks'])


def check_prior_selection(raw, digest, previous):
    if raw is None:
        return
    selected = json.loads(raw)
    need(selected.get('phase') in ('WAIT_PACKAGE','CANDIDATE_REJECTED','SELECTED'), 'PRIOR_SELECTION_UNKNOWN_INSPECT')
    if selected['phase'] == 'SELECTED':
        need(selected.get('next') == digest and base64.b64decode(selected['after'],validate=True) == previous,
             'PRIOR_SELECTED_CONFIGURATION_CHANGED')


def local_exposure(snap):
    """Known management obligations; an unknown order is never a flat wait."""
    terminal={'closed','canceled','cancelled','expired','rejected'}
    for t in snap['trades']:
        need(type(t['is_open'])in(bool,int)and t['is_open']in(False,True,0,1),
             'OLD_EXPOSURE_OR_UNKNOWN_ORDER_DEFER')
    for o in snap['orders']:
        flag=o['ft_is_open']
        need(type(flag)in(bool,int)and flag in(False,True,0,1)
             and o['status']in({'open','new','partially_filled'}if flag else terminal),
             'OLD_EXPOSURE_OR_UNKNOWN_ORDER_DEFER')
    return dict(open_trades=sum(bool(t['is_open'])for t in snap['trades']),
                open_orders=sum(bool(o['ft_is_open'])for o in snap['orders']))


def old_flat(p,*,allow_exposure=False):
    if predecessor_status(p['m'])=='UNVERIFIED':
        proof=p['m']['uninitialized_predecessor'];work=Path(proof['work'])
        need(work.parent==CANDIDATES and work.resolve()==work,
             'ORIGINAL_FAILED_WORK_REQUIRED')
        selected=read(work/'SELECTION_COMMITTED.json',maximum=10_000)
        failed=read(work/'R187_HUB_RESUME_R258_FAILED_INSPECT_ONLY.json',maximum=10_000)
        need(sha(selected)==proof['selection_sha256'] and sha(failed)==proof['failure_sha256'],
             'ORIGINAL_FAILED_SELECTION_CHANGED')
        selected,failed=json.loads(selected),json.loads(failed)
        need(selected.get('new_run')==p['m']['old_run_id']
             and failed.get('error_code')=='UNKNOWN_NEW_LOAD_INSPECT_NO_REPEAT'
             and failed.get('old_parent_auto_restart')is False,'ORIGINAL_FAILED_SELECTION_REQUIRED')
        # This exact Root-owned bootstrap fails at import before strategy/SDK
        # initialization. Absence is evidence, never a fabricated empty ledger.
        need(sha(read(p['oldbase']/'input/qf_runtime_bootstrap.py'))==FAILED_BOOTSTRAP_SHA256,
             'KNOWN_PREINITIALIZATION_BOOTSTRAP_REQUIRED')
        need(not os.path.lexists(p['oldbase']/'state/loaded_runtime.json'),'OLD_RUNTIME_ALREADY_INITIALIZED')
        p['R']._quiet(p['old'],p['oldrec'])
        states={name:p['R']._logical_database(p['oldbase']/'state'/name,p['old'].limits.uid,optional=True)
                for name in ('trades.live.sqlite','entry_attempts.sqlite3')}
        need(all(v=={'absent':True}for v in states.values()),'OLD_TRANSACTION_STATE_REQUIRES_INSPECTION')
        return {'initialization':'R185_EXECUTOR_IMPORT_FAILED','original_databases':states}
    snap=p['D']['collect_native'](p['oldbase']/'state',p['oldrec'])
    # Closed history stays in its original DB and is hashed again at commit.
    # Only outstanding management obligations prevent an empty-boundary cutover.
    exposure=local_exposure(snap)
    need(allow_exposure or not any(exposure.values()),'OLD_EXPOSURE_OR_UNKNOWN_ORDER_DEFER')
    known=0
    if allow_exposure:p['_readonly_snapshot']=snap
    db=p['oldbase']/'state/entry_attempts.sqlite3';uid=p['old'].limits.uid
    need(db.resolve()==db and db.stat().st_uid==uid and not db.is_symlink(),'WORKER_JOURNAL_BOUNDARY')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=3))as c:
        c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');c.execute('BEGIN')
        tables={r[0]for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        need({'account_native_requests','live_wire_v1'}<=tables,'WORKER_SCHEMA_UNKNOWN')
        if allow_exposure:known=known_order_intents(p,snap,c)
        need(c.execute("SELECT count(*) FROM account_native_requests WHERE phase IN ('REQUESTED','ARMED','CREATE_ATTEMPTED','UNKNOWN')").fetchone()[0]==0,'WORKER_PENDING_DEFER')
        need(c.execute("SELECT count(*) FROM live_wire_v1 WHERE state NOT IN ('ADOPTED','ADOPTED_NO_ORDER')").fetchone()[0]==0,'WIRE_UNSETTLED_DEFER')
        if 'daily_native_intents'in tables:
            need(c.execute("SELECT count(*) FROM daily_native_intents WHERE state NOT IN ('BOUND','NO_CREATE','NO_FILL')").fetchone()[0]==0,'DAILY_PENDING_DEFER')
    return {'trades':len(snap['trades']),'orders':len(snap['orders']),
            **exposure,'worker_unsettled':0,
            'snapshot_sha256':snap['snapshot_sha256'],**({'known_order_intents':known}if allow_exposure else{})}


def venue_flat(p,*,allow_exposure=False):
    scope=p.get('newrec',p['oldrec'])['account_gate_scope'];reader=p['D']['BinanceReads'](scope['credentials_file'],credential_identity=scope['credentials_identity'])
    conditional=None if allow_exposure else reader.require_no_conditional_orders()
    venue=reader.snapshot();permissions=reader.permissions()
    at=datetime.fromisoformat(venue['observed_at'].replace('Z','+00:00'))
    need(0<=(datetime.now(timezone.utc)-at).total_seconds()<=20,'VENUE_STALE_DEFER')
    need(all(permissions.values()) and venue['modes_ok'],'VENUE_EXPOSURE_OR_PERMISSIONS_DEFER')
    need(allow_exposure or not venue['positions'] and not venue['open_orders'],'VENUE_EXPOSURE_OR_PERMISSIONS_DEFER')
    if allow_exposure:
        from executor.live_venue_v1 import reconcile
        current=reconcile(p['_readonly_snapshot'],venue)
        if current['reconciled']is not True or current['unknown_orders']!=0:
            # Detect an interleaved local change, without accepting the cached
            # Gate rows. The coordinator must repeat its complete read once.
            previous=p['_readonly_snapshot']['snapshot_sha256']
            old_flat(p,allow_exposure=True)
            current=reconcile(p['_readonly_snapshot'],venue)
            need(current['reconciled']is True and current['unknown_orders']==0,'VENUE_CURRENT_RECONCILIATION_UNKNOWN')
            need(0<=(datetime.now(timezone.utc)-at).total_seconds()<=20,'VENUE_STALE_DEFER')
            need(previous!=p['_readonly_snapshot']['snapshot_sha256'],'VENUE_CURRENT_RECONCILIATION_UNKNOWN')
            raise RuntimeError('READONLY_LOCAL_CHANGED_RECHECK')
        need(0<=(datetime.now(timezone.utc)-at).total_seconds()<=20,'VENUE_STALE_DEFER')
    sources=venue['sources'] if conditional is None else [conditional,*venue['sources']]
    return {'observed_at':venue['observed_at'],'position_count':len(venue['positions']),'open_order_count':len(venue['open_orders']),
            'source_sha256':sha(wire(sources)),'permissions':permissions}


def before_post_meta():
    """A separate fixed old-only recipe; no pretend digest/run for an unsigned package."""
    path=Path(__file__).with_name(BEFORE_POST_META_NAME)
    raw=globals().get('_READONLY_BEFORE_POST_META')
    if raw is None:raw=read(path,maximum=100_000)
    else:need(type(raw)is bytes and len(raw)<=100_000,'BEFORE_POST_PREVIEW_BYTES_REQUIRED')
    pin=globals().get('_PINNED_BEFORE_POST_META_SHA256')
    need(type(pin)is str and re.fullmatch('[0-9a-f]{64}',pin)and sha(raw)==pin,'BEFORE_POST_META_PIN_REQUIRED')
    m=json.loads(raw)
    need(m.get('ready')is True,'BEFORE_POST_META_NOT_READY')
    predecessor_status(m)  # Validate its proof; healthy successors also use exact external pins.
    if m['source_commit']!=SOURCE_BASE:
        need(type(m.get('receiver_source_commit'))is str and re.fullmatch('[0-9a-f]{40}',m['receiver_source_commit']),
             'BEFORE_POST_RECEIVER_SOURCE_REQUIRED')
        need(m.get('standby')==m['release']+'-standby' and type(m.get('standby_profile_sha256'))is str
             and re.fullmatch('[0-9a-f]{64}',m['standby_profile_sha256']),'BEFORE_POST_STANDBY_REQUIRED')
    need(sha(read(Path(__file__),maximum=100_000))==m['operator_sha256'],'OPERATOR_CHANGED')
    need(type(m['tag'])is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,150}',m['tag']),'FIXED_TAG_REQUIRED')
    need(Path(m['release'])==HOME/'06_services/research-executor-v1/releases'/m['tag'],
         'FIXED_STAGED_RELEASE_REQUIRED')
    work=Path(__file__).resolve().parent
    need(work==Path(m['work'])and work.parent==CANDIDATES,
         'FIXED_CANDIDATE_DIRECTORY')
    for key in('source_commit','manifest_sha256','profile_sha256','old_package_sha256','old_record_sha256','old_manifest_sha256','old_policy_hash'):
        need(type(m[key])is str and re.fullmatch('[0-9a-f]{40}'if key=='source_commit'else'[0-9a-f]{64}',m[key]),'BEFORE_POST_HASH_REQUIRED')
    standby_manifest_pin(m)
    need(re.fullmatch('live-[0-9a-f]{32}',m['old_run_id']),'OLD_LIVE_RUN_REQUIRED')
    return m,pin


def prepare_before_post(*,allow_exposure=False):
    """Read-only old facts and candidate source. No newbase/newrec/prepare/API adoption."""
    need(os.geteuid()==0,'ROOT_REQUIRED');m,meta_pin=before_post_meta()
    need(type(allow_exposure)is bool and (not allow_exposure or predecessor_status(m)!='UNVERIFIED'),
         'FLAT_WAIT_REQUIRES_HEALTHY_PREDECESSOR')
    manifest,profile=verify_release(m['release'],m['manifest_sha256'],m['source_commit'],m['profile_sha256'])
    need(manifest['tag']==m['tag'],'STAGED_TAG_CHANGED')
    if m['source_commit']!=SOURCE_BASE:
        verify_standby_release(m,manifest,profile)
    old_manifest,old_profile=verify_release(m['old_release'],m['old_manifest_sha256'])
    D=modules(m);consumer=D['ReadOnlyConsumer']();N,R=D['N'],D['R']
    if m['source_commit']!=SOURCE_BASE:
        D['Controller'](root=HOME).intake_ready(receiver_source_commit(m))
    oldbase=ROOT/m['old_package_sha256'];previous=read_preimages(m,oldbase,before_post=True)
    cfg=json.loads(previous[CONFIG]);deployment=json.loads(previous[DEPLOY]);switch=json.loads(previous[SWITCH])
    need(cfg['selected_package_sha256']==m['old_package_sha256']and cfg['limits']['release_root']==m['old_release'],'OLD_SELECTION_CHANGED')
    need(switch['enabled']is True and switch['manage_existing']is True and switch['phase']=='ON'
         and switch['run_id']==m['old_run_id']and switch['package_sha256']==m['old_package_sha256'],'OLD_LIVE_ON_REQUIRED')
    with consumer.connect()as c:
        oldrec,oldrow=record(c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],predecessor_status(m))
        held_order_intents=known_pending(c,m)if allow_exposure else no_pending(c,m)
        need(c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()==(m['old_policy_hash'],),
             'POLICY_CHANGED_INSPECT')
        need(not c.execute("SELECT 1 FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>?",(m['old_run_id'],)).fetchone(),
             'OTHER_LIVE_SLOT_OCCUPIED')
    need(blob(oldrow[3])==previous[oldbase/'input/binding.json'],'OLD_RECORD_BINDING_BYTES_CHANGED')
    oldrec=consumer._authoritative(oldrec);oldscope=oldrec['account_gate_scope']
    need(oldrec['mode']=='LIVE'and D['encoded']([oldscope[k]for k in('environment','exchange','account_id')])==m['account_scope'],
         'OLD_ACCOUNT_SCOPE_CHANGED')
    old, old_engine, previous_selection = predecessor_runtime(N, consumer, cfg, oldrec, old_manifest, old_profile, deployment, switch)
    check_prior_selection(previous[SELECTION], m['old_package_sha256'], previous_selection or previous[CONFIG])
    status=json.loads(command(['/usr/local/sbin/qf-live','status']))
    if predecessor_status(m)=='UNVERIFIED':
        need(status.get('phase')=='ON'and status.get('actual_loaded_live')is False
             and status.get('run_id')==m['old_run_id']and status.get('new_entries_allowed')is False,
             'FAILED_OLD_RUNTIME_FACT_CHANGED')
    else:
        need(status.get('phase')=='ON'and status.get('actual_loaded_live')is True and status.get('run_id')==m['old_run_id']
             and status.get('engine')==old_engine
             and status.get('reconciliation')=='PASS','OLD_LIVE_FACT_CHANGED')
        need(all(type(status.get(k))is int and status[k]>=0 for k in('open_trade_count','open_order_count'))
             and (allow_exposure or status['open_trade_count']==status['open_order_count']==0),'OLD_LIVE_FACT_CHANGED')
        loaded=json.loads(read(oldbase/'state/loaded_runtime.json',maximum=100_000,owner=old.limits.uid))
        need(loaded.get('run_id')==m['old_run_id']and loaded.get('package_sha256')==m['old_package_sha256']and loaded.get('dry_run')is False
             and loaded.get('pairs')==oldrec['pairs']and loaded.get('account_gate_config_sha256')==oldrec['account_gate_config_sha256']
             and loaded.get('account_gate_source_commit')==oldscope['source_commit'],'OLD_LOADED_BINDING_CHANGED')
    original_child = None
    original_active_child = None
    if previous_selection is not None:
        need(status.get('new_entries_allowed') is False and status.get('live_maintenance_sha256') == old.maintenance,
             'OLD_MAINTENANCE_STATUS_CHANGED')
        original_child = maintenance_child(old, oldrec)
    elif (m.get('expected_probe_plan_sha256') or 'development_sample' in m) and predecessor_status(m)!='UNVERIFIED':
        original_active_child = active_child(old, oldrec)
    work=Path(m['work']);need(not os.path.lexists(work/'ADOPTION_INTENT.json')and not os.path.lexists(work/'CUTOVER_IN_PROGRESS'),
         'UNKNOWN_PRIOR_INTENT_INSPECT_NO_REPEAT')
    p=locals();p.update(before_post=True,before_post_meta_sha256=meta_pin,post_possible=False,api_adoption_requested=False)
    if allow_exposure:
        child=old._inspect('qf-native-'+m['old_run_id']+'.service')
        need(child is not None and child.get('ActiveState')=='active'and int(child.get('MainPID','0'))>0,
             'OLD_CHILD_MANAGEMENT_NOT_ACTIVE')
    p['flat']=old_flat(p,allow_exposure=True)if allow_exposure else old_flat(p)
    p['venue']=venue_flat(p,allow_exposure=True)if allow_exposure else venue_flat(p)
    if allow_exposure:
        p['wait_counts']=dict(status_open_trades=status['open_trade_count'],status_open_orders=status['open_order_count'],
            local_open_trades=p['flat']['open_trades'],local_open_orders=p['flat']['open_orders'],
            venue_positions=p['venue']['position_count'],venue_open_orders=p['venue']['open_order_count'],
            known_order_intents=p['flat']['known_order_intents'])
    p['public']={'state':'READ_ONLY_BEFORE_POST_PREPARED_NO_NEW_RUN','source_commit':m['source_commit'],
        'old_run':m['old_run_id'],'old_package_sha256':m['old_package_sha256'],'flat':p['flat'],'venue':p['venue'],
        'api_loaded_source_required_later':receiver_source_commit(m),
        'new_run_not_required':True}
    current_execution_commission(p)
    return p


@contextmanager
def hold_before_post(p):
    """Owner-only, same Hub process keeps this original lock across API/Host/POST.

    Caller must remain INSIDE this context; no selection_lock or single_bot lock
    spans POST. On failure leave the durable fence for inspection; never restart
    R150 here. Old bot stays alive with entries closed and exits still managed.
    """
    need(globals().get('_READONLY_BEFORE_POST_META')is None,'READONLY_PREVIEW_CANNOT_HOLD')
    need(p.get('before_post')is True,'BEFORE_POST_CONTEXT_REQUIRED')
    with existing_lock(CFGDIR/'live_transition.lock')as transition_fd, ExitStack()as rotation:
        # Same order as rotation: selection transaction, then single_bot flock.
        # A busy rotation fails before intent/fence/stop. Do not hold across POST.
        rotation.enter_context(p['D']['selection_lock'](HOME))
        rotation.enter_context(existing_lock(ROOT/'single_bot.lock'))
        preimages_equal(p);old_flat(p);venue_flat(p);window()
        if p.get('original_active_child') is not None:
            need(active_child(p['old'],p['oldrec'])==p['original_active_child'],
                 'ACTIVE_CHILD_CHANGED_BEFORE_HOLD')
        try:
            event(p['work'],'ADOPTION_INTENT',p['public']);arm_start_fence(p)
            command(['/usr/bin/systemctl','stop',PARENT],120)
            parent=p['old']._inspect(PARENT)
            need(parent is None or parent.get('MainPID')in('0',0,None)and parent.get('ActiveState')not in('active','activating','deactivating'),
                 'OLD_PARENT_NOT_STOPPED_INSPECT')
            failed=predecessor_status(p['m'])=='UNVERIFIED'
            if failed:
                old_flat(p)  # Kernel/journal absence, not a fabricated observer snapshot.
                gate=json.loads(read(p['oldbase']/'control/entry_gate.json',maximum=50_000))
                need(gate.get('run_id')==p['m']['old_run_id']and gate.get('package_sha256')==p['m']['old_package_sha256']
                     and gate.get('new_entries_allowed')is False,'FAILED_OLD_ENTRY_GATE_CHANGED')
            else:
                start=datetime.now(timezone.utc)
                p['R']._gate_closed(p['oldbase'],p['oldrec'])
                if p.get('original_active_child') is not None:
                    start=datetime.now(timezone.utc)
                p['entry_closed_at']=start.isoformat()
                pause=wait_gate_pause(p,start)
                child=p['old']._inspect('qf-native-'+p['m']['old_run_id']+'.service')
                need(child is not None and child.get('ActiveState')=='active'and int(child.get('MainPID','0'))>0,
                     'OLD_CHILD_MANAGEMENT_NOT_ACTIVE')
            preimages_equal(p,fenced=True);old_flat(p);venue_flat(p)
            with p['consumer'].connect()as c:
                m=p['m']
                record(c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],predecessor_status(m))
                no_pending(c,m)
            child_identity = {}
            if p.get('original_child') is not None:
                need(maintenance_child(p['old'],p['oldrec']) == p['original_child'], 'HELD_MAINTENANCE_CHILD_CHANGED')
                child_identity['maintenance_child'] = p['original_child']
            if p.get('original_active_child') is not None:
                need(active_child(p['old'],p['oldrec'])==p['original_active_child'], 'HELD_ACTIVE_CHILD_CHANGED')
                child_identity.update(active_child=p['original_active_child'], completed_closed_cycle_at=pause['at'])
            event(p['work'],'BEFORE_POST_PARENT_HELD',{'old_parent_stopped':True,'old_child_retained':not failed,'old_child_quiet':failed,
                'old_new_entries_allowed':False,'start_fence_armed':True,'new_run_required':False, **child_identity})
            p['before_post_hold_receipt']=read(p['work']/'BEFORE_POST_PARENT_HELD.json')
            p['transition_fd']=transition_fd
            rotation.close()
            yield p
        except BaseException as error:
            event(p['work'],'BEFORE_POST_HOLD_FAILED_INSPECT_ONLY',{'error_type':type(error).__name__,
                'possible_post':p.get('post_possible')is not False,'api_adoption_requested':p.get('api_adoption_requested')is not False,
                'old_parent_auto_restart':False})
            raise



def held_old_management(p):
    """Re-read the same held old child; never infer health from the old ON flag."""
    held=p.get('held')or p
    failed=predecessor_status(held['m'])=='UNVERIFIED'
    need(held.get('before_post')is True and (failed or 'entry_closed_at'in held),'HELD_BEFORE_POST_CONTEXT_REQUIRED')
    raw=read(held['work']/'BEFORE_POST_PARENT_HELD.json')
    need(raw==held['before_post_hold_receipt'],
         'BEFORE_POST_HOLD_ORIGINAL_CHANGED')
    parent=held['old']._inspect(PARENT)
    need(parent is None or parent.get('MainPID')in('0',0,None)and parent.get('ActiveState')not in('active','activating','deactivating'),
         'OLD_PARENT_NOT_STOPPED_INSPECT')
    child=held['old']._inspect('qf-native-'+held['m']['old_run_id']+'.service')
    if not failed:
        need(child is not None and child.get('ActiveState')=='active'and int(child.get('MainPID','0'))>0,'OLD_CHILD_MANAGEMENT_NOT_ACTIVE')
    if held.get('previous_selection') is not None:
        expected = json.loads(raw).get('maintenance_child')
        need(expected is not None and maintenance_child(held['old'],held['oldrec']) == expected,
             'HELD_MAINTENANCE_CHILD_CHANGED')
    gate=json.loads(read(held['oldbase']/'control/entry_gate.json',maximum=50_000))
    need(gate.get('run_id')==held['m']['old_run_id']and gate.get('package_sha256')==held['m']['old_package_sha256']
         and gate.get('new_entries_allowed')is False,'HELD_OLD_ENTRY_GATE_CHANGED')
    if not failed:
        closed=datetime.fromisoformat(held['entry_closed_at']);fresh=datetime.now(timezone.utc)-timedelta(seconds=20)
        wait_gate_pause(held,max(closed,fresh))
        if held.get('original_active_child') is not None:
            expected=json.loads(raw).get('active_child')
            need(expected==held['original_active_child']==active_child(held['old'],held['oldrec']),
                 'HELD_ACTIVE_CHILD_CHANGED')
    old_flat(held);venue_flat(held)
    return child


def prepare(*,held=None):
    need(os.geteuid()==0,'ROOT_REQUIRED');m=meta()
    if held is not None:
        need(held.get('before_post')is True and held.get('post_possible')is True,'HELD_POST_BOUNDARY_REQUIRED')
        for key in('work','source_commit','release','manifest_sha256','old_release','old_manifest_sha256',
                   'old_package_sha256','old_run_id','old_record_sha256','account_scope','old_policy_hash'):
            need(m[key]==held['m'][key],'HELD_OLD_RECIPE_CHANGED')
        if 'standby_manifest_sha256'in m or 'standby_manifest_sha256'in held['m']:
            for key in ('standby','standby_manifest_sha256','profile_sha256','standby_profile_sha256'):
                need(m.get(key)==held['m'].get(key),'HELD_STANDBY_RECIPE_CHANGED')
        need(receiver_source_commit(m)==receiver_source_commit(held['m']),'HELD_RECEIVER_SOURCE_CHANGED')
        held_old_management(held)
    manifest,profile=verify_release(m['release'],m['manifest_sha256'],m['source_commit'],m['profile_sha256'])
    need(manifest['tag']==m['tag'],'STAGED_TAG_CHANGED')
    verify_standby_release(m,manifest,profile)
    old_manifest,old_profile=verify_release(m['old_release'],m['old_manifest_sha256'])
    D=modules(m);consumer=D['ReadOnlyConsumer']();N,R=D['N'],D['R']
    oldbase,newbase=[ROOT/m[k]for k in ('old_package_sha256','package_sha256')]
    previous=read_preimages(m,oldbase,newbase,held=held);cfg=json.loads(previous[CONFIG]);deployment=json.loads(previous[DEPLOY]);switch=json.loads(previous[SWITCH])
    need(cfg['selected_package_sha256']==m['old_package_sha256'] and cfg['limits']['release_root']==m['old_release'],'OLD_SELECTION_CHANGED')
    need(switch['enabled']is True and switch['manage_existing']is True and switch['phase']=='ON'
         and switch['run_id']==m['old_run_id'] and switch['package_sha256']==m['old_package_sha256'],'OLD_LIVE_ON_REQUIRED')
    with consumer.connect()as c:
        oldrec,oldrow=record(c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],predecessor_status(m))
        newrec,newrow=record(c,m['package_sha256'],m['run_id'],m['record_sha256'],'PREPARED')
        need(newrow[2]==m['new_prepared_at'],'NEW_PREPARED_TIME_CHANGED')
        no_pending(c,m)
        row=c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()
        need(row==(m['old_policy_hash'],),'POLICY_CHANGED_INSPECT')
        need(not c.execute("SELECT 1 FROM runs WHERE status IN ('RUNNING','STARTING','UNVERIFIED') AND run_id<>?",(m['old_run_id'],)).fetchone(),'OTHER_LIVE_SLOT_OCCUPIED')
    need(blob(oldrow[3])==previous[oldbase/'input/binding.json'] and blob(newrow[3])==previous[newbase/'input/binding.json'],'RECORD_BINDING_BYTES_CHANGED')
    oldrec=consumer._authoritative(oldrec);newrec=consumer._authoritative(newrec)
    need(oldrec['mode']==newrec['mode']=='LIVE' and newrec['leverage_max']=='EXCHANGE','LIVE_EXCHANGE_SUCCESSOR_REQUIRED')
    need(len(set(newrec['pairs']))==len(newrec['pairs'])>=
         (1 if predecessor_status(m)=='UNVERIFIED'else 2),'MULTICOIN_SUCCESSOR_REQUIRED')
    need(datetime.now(timezone.utc)<datetime.fromisoformat(newrec['expires_at'].replace('Z','+00:00')),'NEW_PACKAGE_EXPIRED')
    oldscope,newscope=[r['account_gate_scope']for r in (oldrec,newrec)]
    need(newscope['source_commit']==m['source_commit'],'NEW_SCOPE_SOURCE_COMMIT_CHANGED')
    need(D['encoded']([newscope[k]for k in ('environment','exchange','account_id')])==m['account_scope']
         ==D['encoded']([oldscope[k]for k in ('environment','exchange','account_id')]),'ACCOUNT_SCOPE_MUST_STAY_IDENTICAL')
    need(all(newscope[k]==oldscope[k]for k in ('credentials_file','credentials_identity','live_switch_file')),'ACCOUNT_CREDENTIAL_REFERENCE_CHANGED')
    policy=D['validate_policy'](D['policy_for'](newscope))
    need(policy['schema_version']==2 and D['digest'](policy)==m['new_policy_hash']
         and D['digest'](D['policy_for'](oldscope))==m['old_policy_hash']
         and policy['drawdown_fraction']==D['policy_for'](oldscope)['drawdown_fraction'],'POLICY_MIGRATION_BINDING')
    need(profile['source_commit']==m['source_commit'] and profile['account_policy']==newscope['account_policy']
         and sha(read(Path(m['release'])/'live-profile.json'))==newrec['native_profile_sha256'],'PREPARED_PROFILE_BINDING')
    D['check_profile'](newbase/'input',newrec,owner=0);D['require_runtime_adapter'](newrec)
    with sql(HOME/'14_ledgers/research_intake_v1/intake.sqlite3')as c:
        pkg=c.execute('SELECT status,manifest,archive FROM packages WHERE digest=?',(m['package_sha256'],)).fetchone()
        need(pkg is not None and pkg[0]in('VERIFIED','DRYRUN') and pkg[2] and sha(pkg[2])==m['archive_sha256'],'FROZEN_RECEIPT_PAYLOAD_REQUIRED')
        signed,files=D['unpack'](pkg[2]);D['validate_manifest'](signed);D['validate_contents'](signed,files)
        need(signed['producer_id']==newrec['producer_id']==m['producer_id']
             and newrec['receipt_id']==m['receipt_id']=='package-'+m['package_sha256'],'RECEIPT_PRODUCER_CHANGED')
        key=c.execute('SELECT pubkey FROM producers WHERE producer=?',(signed['producer_id'],)).fetchone();need(key is not None,'REGISTERED_PRODUCER_REQUIRED')
        D['verify'](signed,key[0]);need(D['identity_hash'](signed)==m['package_sha256'] and D['canonical'](signed)==blob(pkg[1]),'PACKAGE_IDENTITY_CHANGED')
    admission_sha=consumer.check_live_selection(m['package_sha256'], predecessor=m['old_package_sha256'])
    fragment=json.loads(files['config_fragment.json'])
    need(fragment['leverage_max']=='EXCHANGE' and fragment['pairs']==newrec['pairs'],'SIGNED_EXCHANGE_PAIR_BINDING')
    need(read(newbase/'input/manifest.json')==D['canonical'](signed),'PREPARED_MANIFEST_CHANGED')
    newconfig=json.loads(read(newbase/'input/config.json'))
    need(newconfig==D['config_for'](fragment,'LIVE',account_policy=policy) and 'available_capital'not in newconfig
         and 'dry_run_wallet'not in newconfig and newconfig['max_open_trades']==-1,'DYNAMIC_NATIVE_CONFIG_CHANGED')
    staged=Path(m['work'])/'PREPARED_NATIVE_LIVE_RUNTIME.json';runtime_raw=read(staged)
    need(sha(runtime_raw)==m['new_runtime_sha256'],'PREPARED_RUNTIME_CHANGED');runtime=json.loads(runtime_raw)
    required={'selected_package_sha256','limits','preflight'}|({'commission_source'}if 'commission_source'in m else set())
    need(set(runtime)==required and runtime['selected_package_sha256']==m['package_sha256']
         and runtime.get('commission_source')==D.get('commission_source'),'PREPARED_RUNTIME_FIELDS')
    limits=N.NativeLimits(**runtime['limits']);need(limits.release_root==m['release']
        and limits.collector_source_sha256==sha(read(Path(m['release'])/'executor/freqtrade_supervisor.py')),'PREPARED_RELEASE_LIMITS')
    old, old_engine, previous_selection = predecessor_runtime(N, consumer, cfg, oldrec, old_manifest, old_profile, deployment, switch)
    check_prior_selection(previous[SELECTION], m['old_package_sha256'], previous_selection or previous[CONFIG])
    native=N.NativeSupervisor(consumer,limits)
    plan=native.plan(newrec);native._preflight(newrec,plan,runtime['preflight']);native._firewall()
    R._verify_state_mount(newbase,m['new_state_image'],limits.uid,current=True);native._quota(newbase/'state')
    need(read(newbase/'input/qf_runtime_bootstrap.py')==read(Path(m['release'])/'executor/freqtrade_bootstrap.py'),'PREPARED_BOOTSTRAP_CHANGED')
    for name in ('trades.live.sqlite','entry_attempts.sqlite3','loaded_runtime.json'):
        need(not os.path.lexists(newbase/'state'/name),'NEW_STATE_ALREADY_EXECUTED_INSPECT')
    need(not os.path.lexists(newbase/'control/native_current_start_attempt.json'),'NEW_START_ALREADY_ATTEMPTED_INSPECT')
    unit=native._inspect('qf-native-'+m['run_id']+'.service')
    need(unit is None,'NEW_UNIT_DEFINITION_ALREADY_EXISTS_INSPECT')
    ctl=D['Controller'](root=HOME);ctl.intake_ready(receiver_source_commit(m))
    status=json.loads(command(['/usr/local/sbin/qf-live','status']))
    if predecessor_status(m)=='UNVERIFIED':
        need(status.get('phase')=='ON'and status.get('actual_loaded_live')is False
             and status.get('run_id')==m['old_run_id']and status.get('new_entries_allowed')is False,
             'FAILED_OLD_RUNTIME_FACT_CHANGED')
        if held is not None:held_old_management(held)
    elif held is None:
        if previous_selection is not None:
            need(status.get('new_entries_allowed') is False and status.get('live_maintenance_sha256') == old.maintenance,
                 'OLD_MAINTENANCE_STATUS_CHANGED')
            maintenance_child(old, oldrec)
        need(status.get('phase')=='ON' and status.get('actual_loaded_live')is True and status.get('run_id')==m['old_run_id']
             and status.get('engine')==old_engine and status.get('reconciliation')=='PASS'
             and status.get('open_trade_count')==status.get('open_order_count')==0,'OLD_LIVE_FACT_CHANGED')
    elif previous_selection is not None:
        # The stopped observer can no longer renew its gate. The original hold
        # receipt, live worker, closed switch and current venue reads still must agree.
        need(held.get('previous_selection') == previous_selection
             and status.get('phase') == 'ON' and status.get('run_id') == m['old_run_id']
             and status.get('new_entries_allowed') is False, 'HELD_OLD_RUNTIME_FACT_CHANGED')
        held_old_management(held)
    else:
        need(status.get('actual_loaded_live')is True and status.get('run_id')==m['old_run_id']
             and status.get('engine')==old_engine
             and status.get('new_entries_allowed')is False,'HELD_OLD_RUNTIME_FACT_CHANGED')
        held_old_management(held)
    if predecessor_status(m)!='UNVERIFIED':
        oldloaded=json.loads(read(oldbase/'state/loaded_runtime.json',maximum=100_000,owner=old.limits.uid))
        need(oldloaded.get('run_id')==m['old_run_id'] and oldloaded.get('package_sha256')==m['old_package_sha256']
             and oldloaded.get('dry_run')is False and oldloaded.get('pairs')==oldrec['pairs']
             and oldloaded.get('account_gate_config_sha256')==oldrec['account_gate_config_sha256']
             and oldloaded.get('account_gate_source_commit')==oldscope['source_commit'],'OLD_LOADED_BINDING_CHANGED')
    newdeployment=dict(deployment,source_commit=m['source_commit'],release_root=m['release'],limits=runtime['limits'])
    need(newdeployment['credentials_file']==newscope['credentials_file'] and newdeployment['credentials_identity']==newscope['credentials_identity'],'DEPLOYMENT_ACCOUNT_BINDING')
    newswitch=dict(switch,source_commit=m['source_commit'],package_sha256=m['package_sha256'],run_id=m['run_id'])
    worker={k:newswitch[k]for k in ('schema_version','enabled','source_commit','run_id','package_sha256')}
    need(previous[DROP].count(m['old_release'].encode())==1,'PARENT_DROP_CHANGED')
    newdrop=previous[DROP].replace(m['old_release'].encode(),m['release'].encode())
    wrapper=("#!/bin/sh\nexec /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -IB -c 'import runpy,sys;sys.path.insert(0,\""+m['release']+"\");runpy.run_module(\"executor.live_ctl\",run_name=\"__main__\")' \"$@\"\n").encode()
    updates={CONFIG:runtime_raw,DEPLOY:D['canonical'](newdeployment),SWITCH:D['canonical'](newswitch),
        DROP:newdrop,WRAPPER:wrapper,newbase/'control/owner_live_switch.json':D['canonical'](worker)}
    selection={'old':m['old_package_sha256'],'next':m['package_sha256'],'phase':'SELECTED',
        'reason':'OWNER_FIXED_DYNAMIC_SUCCESSOR','at':datetime.now(timezone.utc).isoformat(),
        'live_entry_admission_sha256':admission_sha,
        'before':base64.b64encode(previous[CONFIG]).decode(),'after':base64.b64encode(runtime_raw).decode()}
    updates[SELECTION]=D['N']._json(selection)
    work=Path(m['work'])
    if held is None:need(not os.path.lexists(work/'CUTOVER_IN_PROGRESS'),'UNKNOWN_CUTOVER_MARKER_INSPECT')
    else:
        need(read(work/'CUTOVER_IN_PROGRESS')==marker_bytes(held)
             and read(DROP)==fenced_drop(held['previous'][DROP],work/'CUTOVER_IN_PROGRESS'),'HELD_CUTOVER_MARKER_CHANGED')
    p=locals()
    if held is not None:p['start_fence_marker_bytes']=held['start_fence_marker_bytes']
    p['flat']=old_flat(p);p['venue']=venue_flat(p)
    p['public']={'state':'READ_ONLY_PREPARED_NO_ADOPTION','source_commit':m['source_commit'],'old_run':m['old_run_id'],
        'new_run':m['run_id'],'package_sha256':m['package_sha256'],'pairs':newrec['pairs'],'policy_hash':m['new_policy_hash'],
        'leverage_mode':'EXCHANGE_DYNAMIC_CALLBACK_NOT_ORDER_OBSERVATION','flat':p['flat'],'venue':p['venue'],
        'updates':{str(path):sha(raw)for path,raw in updates.items()},'record_rewritten':False,'scope_body_change':False}
    return p


def event(work,name,value):
    raw=wire(dict(atUTC=datetime.now(timezone.utc).isoformat(),**value));path=work/(name+'.json')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd=os.open(work,os.O_RDONLY|os.O_DIRECTORY);os.fsync(fd);os.close(fd)


@contextmanager
def existing_lock(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        st=os.fstat(fd);need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_uid==0 and not st.st_mode&0o077,'EXISTING_LOCK_BOUNDARY')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield fd
    finally:os.close(fd)


def all_facts(c,m,*,after=False):
    """Hash every existing table while the same SQL transaction owns writes.
    Normalize ONLY the two explicitly authorized cells. Record bytes, all other
    runs, account body, order facts, receipts and dedup rows must stay identical.
    """
    tables=[r[0]for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name")];result={}
    for table in tables:
        need(re.fullmatch('[A-Za-z0-9_]+',table),'SQL_TABLE_NAME')
        columns=[r[1]for r in c.execute('PRAGMA table_info("'+table+'")')];h=hashlib.sha256();count=0
        for row in c.execute('SELECT * FROM "'+table+'" ORDER BY '+','.join('"'+col+'"'for col in columns)):
            values=list(row)
            if table=='runs' and values[columns.index('digest')]==m['old_package_sha256']:
                need(values[columns.index('status')]==('STOPPED' if after else predecessor_status(m)),'OLD_STATUS_CAS_CHANGED');values[columns.index('status')]='AUTHORIZED_OLD_STATUS_CELL'
            if table=='account_gate_scope' and values[columns.index('scope')]==m['account_scope']:
                need(values[columns.index('policy_hash')]==m['new_policy_hash' if after else 'old_policy_hash'],'POLICY_CAS_CHANGED');values[columns.index('policy_hash')]='AUTHORIZED_POLICY_CELL'
            raw=wire([{'blob_hex':x.hex()}if isinstance(x,bytes)else x for x in values]);h.update(len(raw).to_bytes(8,'big'));h.update(raw);count+=1
        result[table]={'rows':count,'sha256':h.hexdigest()}
    return result


def preimages_equal(p, *, fenced=False):
    for path,raw in p['previous'].items():
        if fenced and path==DROP:raw=fenced_drop(raw,p['work']/'CUTOVER_IN_PROGRESS')
        need(not os.path.lexists(path) if raw is None else read(path)==raw,'PREIMAGE_CHANGED_INSPECT')


def read_loaded(p):
    m=p['m'];status=json.loads(command(['/usr/local/sbin/qf-live','status']))
    version=p['newrec']['freqtrade_version_required']
    need(status.get('run_id')==m['run_id'] and status.get('phase')=='ON' and status.get('actual_loaded_live')is True
         and status.get('engine')==version and status.get('reconciliation')=='PASS'
         and status.get('new_entries_allowed')is True,'NEW_RUNTIME_NOT_READY')
    loaded=json.loads(read(p['newbase']/'state/loaded_runtime.json',maximum=100_000,owner=p['limits'].uid))
    need(loaded.get('run_id')==m['run_id'] and loaded.get('package_sha256')==m['package_sha256'] and loaded.get('dry_run')is False
         and loaded.get('freqtrade_version')==version
         and loaded.get('pairs')==p['newrec']['pairs'] and loaded.get('max_open_trades')==-1
         and loaded.get('account_gate_source_commit')==m['source_commit']
         and loaded.get('account_gate_config_sha256')==p['newrec']['account_gate_config_sha256']
         and loaded.get('daily_support_sha256')==p['newrec']['daily_support_sha256']
         and loaded.get('stake_amount')==str(p['newconfig']['stake_amount']),'NEW_LOADED_BINDING_MISMATCH')
    with sql(ROOT/'consumer.sqlite3')as c:
        policy=c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()
        need(policy==(m['new_policy_hash'],),'LOADED_POLICY_MISMATCH')
        record(c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],'STOPPED')
        record(c,m['package_sha256'],m['run_id'],m['record_sha256'],'RUNNING')
    reader=p['D']['BinanceReads'](p['newscope']['credentials_file'],credential_identity=p['newscope']['credentials_identity'])
    observed={pair:reader.read('/fapi/v1/symbolConfig',{'symbol':pair.split('/')[0]+'USDT'})for pair in p['newrec']['pairs']}
    return {'status':status,'loaded':loaded,'policy_hash':policy[0],'policy':p['policy'],
        'symbol_config_observed':observed,'leverage_mode':'EXCHANGE_DYNAMIC_CALLBACK_BOUND',
        'order_leverage':'UNKNOWN_UNTIL_REAL_ORDER; symbol config is current venue state, not a promised order leverage'}


def sync_directory(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def publish(p,path,raw,before):
    need(not os.path.lexists(path) if before is None else read(path)==before,'PUBLICATION_CAS_CHANGED')
    new_switch=p['newbase']/'control/owner_live_switch.json'if p.get('newbase')is not None else None
    mode=0o444 if path==new_switch else (stat.S_IMODE(path.stat().st_mode)if before is not None else 0o600)
    p['D']['atomic'](path,raw,before=before,mode=mode)
    need(read(path)==raw,'PUBLICATION_RESULT_UNKNOWN')


def fenced_drop(raw,marker):
    name=str(marker)
    need(re.fullmatch(r'/[A-Za-z0-9_./-]+',name) and '..'not in Path(name).parts,'FIXED_FENCE_PATH_REQUIRED')
    need(b'ConditionPathExists='not in raw,'PREEXISTING_START_FENCE_INSPECT')
    return raw.rstrip(b'\n')+b'\n\n[Unit]\nConditionPathExists=!'+name.encode()+b'\n'


def marker_bytes(p):
    if 'start_fence_marker_bytes'in p:return p['start_fence_marker_bytes']
    if p.get('before_post'):
        return wire({'source_commit':p['m']['source_commit'],'old':p['m']['old_package_sha256'],
            'before_post_meta_sha256':p['before_post_meta_sha256'],'operator_sha256':p['m']['operator_sha256']})
    return wire({'source_commit':p['m']['source_commit'],'old':p['m']['old_package_sha256'],
                 'next':p['m']['package_sha256'],'operator_sha256':p['m']['operator_sha256']})


def arm_start_fence(p):
    """Only the existing drop changes. Running services are not restarted."""
    marker=p['work']/'CUTOVER_IN_PROGRESS';raw=marker_bytes(p);p['start_fence_marker_bytes']=raw
    fd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
    sync_directory(p['work'])
    publish(p,DROP,fenced_drop(p['previous'][DROP],marker),p['previous'][DROP])
    command(['/usr/bin/systemctl','daemon-reload'])
    event(p['work'],'START_FENCE_ARMED',{'marker_sha256':sha(raw),'running_service_restarted':False})


def wait_gate_pause(p,start):
    active=p.get('original_active_child')
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        try:
            hb=json.loads(read(p['oldbase']/'state/guardian_heartbeat.json',owner=p['old'].limits.uid))
            at=datetime.fromisoformat(hb['at'].replace('Z','+00:00'))
            if hb.get('new_entries_allowed')is False and start<at<=datetime.now(timezone.utc):
                # In the bound LIVE bootstrap the same worker publishes this
                # after process() and its synchronous daily step return.
                # A stale, restarted or failed cycle cannot witness the drain.
                cursor=hb.get('analysis_cursor')
                if active is None or (hb.get('run_id')==p['m']['old_run_id']
                        and hb.get('process_start_ticks')==active['process_start_ticks']
                        and hb.get('reason')=='entry_control_closed'
                        and isinstance(cursor,dict) and cursor.get('state') in ('CACHED_AFTER_PROCESS','CURSOR_UNAVAILABLE')):
                    return hb
        except (OSError,ValueError,KeyError):pass  # Atomic producer replacement: bounded read retry only.
        except RuntimeError as error:
            if str(error)not in('FILE_CHANGED_INSPECT','PHYSICAL_FILE_REQUIRED'):raise
        time.sleep(.5)
    raise RuntimeError('GUARD_PAUSE_UNCONFIRMED_INSPECT')


def commit_selection(p,old_db,old_signals,venue,*,development_intent=None):
    """Durable intent precedes SQL; CONFIG is the final fixed configuration.
    Caller already armed the persistent service-start fence and owns both
    original selection/single-bot locks. No window check can split this protocol.
    """
    m=p['m'];preimages_equal(p,fenced=True)
    intent=dict(p['selection'],phase='SELECTION_COMMIT_INTENT')
    if development_intent is None:
        publish(p,SELECTION,p['D']['N']._json(intent),p['previous'][SELECTION])
    with sql(ROOT/'consumer.sqlite3',write=True)as c:
        record(c,m['old_package_sha256'],m['old_run_id'],m['old_record_sha256'],predecessor_status(m))
        record(c,m['package_sha256'],m['run_id'],m['record_sha256'],'PREPARED');no_pending(c,m)
        need(p['consumer'].check_live_selection(m['package_sha256'],
             predecessor=m['old_package_sha256'],connection=c)
             ==intent['live_entry_admission_sha256'],'LIVE_ENTRY_ADMISSION_CHANGED')
        facts=all_facts(c,m)
        row=c.execute('SELECT policy_hash,body FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()
        need(row is not None and row[0]==m['old_policy_hash'],'POLICY_CHANGED_INSPECT');body=row[1]
        event(p['work'],'QUIET_COMMIT_INTENT',dict(p['public'],scope_body_sha256=sha(blob(body)),consumer_facts=facts,
             old_trades=old_db,old_worker=old_signals,venue=venue))
        if m['new_policy_hash']!=m['old_policy_hash']:
            need(c.execute('UPDATE account_gate_scope SET policy_hash=? WHERE scope=? AND policy_hash=? AND body=?',
                (m['new_policy_hash'],m['account_scope'],m['old_policy_hash'],body)).rowcount==1,'POLICY_CAS_FAILED')
        need(c.execute("UPDATE runs SET status='STOPPED' WHERE digest=? AND run_id=? AND status=? AND record=?",
            (m['old_package_sha256'],m['old_run_id'],predecessor_status(m),p['oldrow'][3])).rowcount==1,'OLD_STATUS_CAS_FAILED')
        need(all_facts(c,m,after=True)==facts,'UNAUTHORIZED_CONSUMER_FACT_CHANGE')
        need(c.execute('SELECT body FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()[0]==body,'RISK_BODY_CHANGED')
        if development_intent is not None:
            from executor.execution_environment import entry_deadline
            through=datetime.now(timezone.utc)+timedelta(seconds=DEVELOPMENT_STARTUP_RESERVE_SECONDS)
            # Until the original SELECTION intent, this transaction can roll
            # back and the original writer can be restored against its preimages.
            need(through<entry_deadline(p['newrec']),'DEVELOPMENT_STARTUP_WINDOW_EXHAUSTED')
            development_intent()
            publish(p,SELECTION,p['D']['N']._json(intent),p['previous'][SELECTION])
    event(p['work'],'SQL_COMMITTED',{'scope_body_sha256':sha(blob(body)),
        'only_two_authorized_cells_changed':m['new_policy_hash']!=m['old_policy_hash'],
        'authorized_changed_cells':2 if m['new_policy_hash']!=m['old_policy_hash']else 1})
    marker=p['work']/'CUTOVER_IN_PROGRESS'
    for path,raw in p['updates'].items():
        if path in(CONFIG,SELECTION):continue
        before=p['previous'][path]
        if path==DROP:raw,before=fenced_drop(raw,marker),fenced_drop(before,marker)
        publish(p,path,raw,before)
    publish(p,CONFIG,p['updates'][CONFIG],p['previous'][CONFIG])
    publish(p,SELECTION,p['updates'][SELECTION],p['D']['N']._json(intent))
    # No legitimate new observer has started yet. Preserve every original body,
    # receipt and dedup row while proving the complete fixed selection durable.
    with sql(ROOT/'consumer.sqlite3')as c:
        need(all_facts(c,m,after=True)==facts,'CONSUMER_FACTS_CHANGED_DURING_PUBLICATION')
        need(c.execute('SELECT body FROM account_gate_scope WHERE scope=?',(m['account_scope'],)).fetchone()[0]==body,'RISK_BODY_CHANGED')
    for path,raw in p['updates'].items():
        need(read(path)==(fenced_drop(raw,marker)if path==DROP else raw),'COMMITTED_CONFIGURATION_MISMATCH')
    optional=predecessor_status(m)=='UNVERIFIED'
    need(p['R']._logical_database(p['oldbase']/'state/trades.live.sqlite',p['old'].limits.uid,optional=optional)==old_db
         and p['R']._logical_database(p['oldbase']/'state/entry_attempts.sqlite3',p['old'].limits.uid,optional=optional)==old_signals,'OLD_TRANSACTION_FACTS_CHANGED')
    for path in(p['oldbase']/'input/binding.json',p['newbase']/'input/binding.json'):
        need(read(path)==p['previous'][path],'BINDING_BYTES_CHANGED')
    event(p['work'],'SELECTION_COMMITTED',{'old_run':m['old_run_id'],'new_run':m['run_id'],
        'scope_body_sha256':sha(blob(body)),'scope_body_preserved':True,'old_record_preserved':True,
        'new_record_preserved':True,'direct_order_commands':0,'old_facts_retained':True})


def release_start_fence(p):
    """Called only after the complete SQL/files/SELECTED consistency proof.
    Removing the marker permits a restart only of the fully committed selection.
    A crash during cleanup is safe: the remaining condition now evaluates true.
    """
    marker=p['work']/'CUTOVER_IN_PROGRESS'
    need(read(marker)==marker_bytes(p),'START_FENCE_MARKER_CHANGED')
    need(read(DROP)==fenced_drop(p['updates'][DROP],marker),'START_FENCE_DROP_CHANGED')
    # Load the GUARDED new ExecStart while its condition is still false.
    # Otherwise explicit start between unlink/reload could use cached old code.
    command(['/usr/bin/systemctl','daemon-reload'])
    event(p['work'],'START_FENCE_CLEAR_INTENT',{'fully_committed':True})
    os.unlink(marker);sync_directory(p['work'])
    publish(p,DROP,p['updates'][DROP],fenced_drop(p['updates'][DROP],marker))
    command(['/usr/bin/systemctl','daemon-reload'])


def restore_old_before_commit(p):
    """Only the pre-intent path may resume the byte-identical old selection."""
    need(p.get('held')is None,'AFTER_POST_REQUIRES_INSPECTION_NO_OLD_PARENT_RESTART')
    if p.get('before_post'):
        need(p.get('post_possible')is False and p.get('api_adoption_requested')is False,
             'API_OR_POSSIBLE_POST_REQUIRES_INSPECTION_NO_OLD_PARENT_RESTART')
    marker=p['work']/'CUTOVER_IN_PROGRESS'
    for path,raw in p['previous'].items():
        if path==DROP:continue
        need(not os.path.lexists(path) if raw is None else read(path)==raw,'PREPUBLICATION_SOURCE_CHANGED')
    with sql(ROOT/'consumer.sqlite3')as c:
        record(c,p['m']['old_package_sha256'],p['m']['old_run_id'],p['m']['old_record_sha256'],'RUNNING')
        if not p.get('before_post'):
            record(c,p['m']['package_sha256'],p['m']['run_id'],p['m']['record_sha256'],'PREPARED')
        need(c.execute('SELECT policy_hash FROM account_gate_scope WHERE scope=?',(p['m']['account_scope'],)).fetchone()
             ==(p['m']['old_policy_hash'],),'PREPUBLICATION_POLICY_CHANGED')
    current=read(DROP)
    if current!=p['previous'][DROP]:
        need(current==fenced_drop(p['previous'][DROP],marker),'PREPUBLICATION_DROP_CHANGED')
        publish(p,DROP,p['previous'][DROP],current)
    if os.path.lexists(marker):
        need(read(marker)==marker_bytes(p),'START_FENCE_MARKER_CHANGED');os.unlink(marker);sync_directory(p['work'])
    command(['/usr/bin/systemctl','daemon-reload'])



def finish_after_post(p,transition_fd):
    """Owner-only final original CAS; no implicit receipt/prepare or old-parent restart."""
    held=p.get('held');m=p['m'];work=p['work']
    need(held is not None and held.get('transition_fd')==transition_fd,'ORIGINAL_HELD_TRANSITION_REQUIRED')
    child_stop_requested=False;commit_requested=False
    try:
        held_old_management(p)
        need(datetime.now(timezone.utc)<datetime.fromisoformat(p['newrec']['expires_at'].replace('Z','+00:00')),'NEW_PACKAGE_EXPIRED')
        with p['D']['selection_lock'](HOME):
            preimages_equal(p,fenced=True)
            if held.get('original_active_child') is not None:
                held_old_management(p)
            else:
                old_flat(p);venue_flat(p)
            child_stop_requested=True
            command(['/usr/bin/systemctl','stop','qf-native-'+m['old_run_id']+'.service'],120)
            p['R']._quiet(p['old'],p['oldrec']);old_flat(p);venue=venue_flat(p)
            optional=predecessor_status(m)=='UNVERIFIED'
            old_db=p['R']._logical_database(p['oldbase']/'state/trades.live.sqlite',p['old'].limits.uid,optional=optional)
            old_signals=p['R']._logical_database(p['oldbase']/'state/entry_attempts.sqlite3',p['old'].limits.uid,optional=optional)
            with existing_lock(ROOT/'single_bot.lock'):
                preimages_equal(p,fenced=True);old_flat(p);venue=venue_flat(p)
                need(datetime.now(timezone.utc)<datetime.fromisoformat(p['newrec']['expires_at'].replace('Z','+00:00')),'NEW_PACKAGE_EXPIRED')
                commit_requested=True;commit_selection(p,old_db,old_signals,venue);release_start_fence(p)
        fcntl.flock(transition_fd,fcntl.LOCK_UN)
        command(['/usr/bin/systemctl','start',PARENT],120)
        deadline=time.monotonic()+150;answer=None
        while time.monotonic()<deadline:
            try:answer=read_loaded(p);break
            except (RuntimeError,OSError,ValueError,KeyError,sqlite3.Error,subprocess.TimeoutExpired):time.sleep(2)
        need(answer is not None,'UNKNOWN_NEW_LOAD_INSPECT_NO_REPEAT')
        event(work,'APPLIED',dict(state='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM',business_after=answer,direct_order_commands=0))
        return answer
    except BaseException as error:
        event(work,'FAILED_POST_INSPECT_ONLY',{'error_type':type(error).__name__,
            'old_child_stop_requested':child_stop_requested,'commit_requested':commit_requested,
            'start_fence_marker_present':os.path.lexists(work/'CUTOVER_IN_PROGRESS'),'old_parent_auto_restart':False})
        raise


# Parent start (120), loaded readback (150), and two daemon reloads (45 each).
DEVELOPMENT_STARTUP_RESERVE_SECONDS=120+150+2*45


def apply_prepared(p, *, active=None, observe=None):
    m=p['m'];work=p['work']
    need(not os.path.lexists(work/'ADOPTION_INTENT.json'),'UNKNOWN_PRIOR_INTENT_INSPECT_NO_REPEAT')
    with existing_lock(CFGDIR/'live_transition.lock')as transition_fd:
        stop_sent=False;stopped=False;commit_intent_sent=False;fence_touched=False
        check_child=maintenance_child if p['previous_selection'] is not None else active_child
        if active is not None and p['previous_selection'] is None:
            p['original_active_child']=active
        def candidate_current(reserve=0):
            if active is not None:
                through=datetime.now(timezone.utc)+timedelta(seconds=reserve)
                need(p['consumer'].check_live_selection(m['package_sha256'],now=through,
                     predecessor=m['old_package_sha256'])==p['selection']['live_entry_admission_sha256'],
                     'LIVE_ENTRY_ADMISSION_CHANGED')
                return through
        try:
            with ExitStack() as rotation:
                rotation.enter_context(p['D']['selection_lock'](HOME))
                if active is not None:
                    rotation.enter_context(existing_lock(ROOT/'single_bot.lock'))
                preimages_equal(p);old_flat(p);venue_flat(p)
                # Admission window is checked ONCE, before any cutover mutation.
                # The admitted finite protocol must finish across a clock edge.
                window()
                if active is not None:
                    if observe is not None:
                        observe()
                    need(check_child(p['old'],p['oldrec'])==active,'ACTIVE_CHILD_CHANGED_BEFORE_HOLD')
                # Early runway check covers the original stop and drain budgets.
                # Recheck at the irreversible boundaries after slow observations.
                candidate_current(120+30+120+DEVELOPMENT_STARTUP_RESERVE_SECONDS)
                event(work,'ADOPTION_INTENT',p['public'])
                fence_touched=True;arm_start_fence(p)
                stop_sent=True;command(['/usr/bin/systemctl','stop',PARENT],120);stopped=True
                start=datetime.now(timezone.utc);p['entry_closed_at']=start.isoformat();p['R']._gate_closed(p['oldbase'],p['oldrec']);wait_gate_pause(p,start)
                old_flat(p)
                if active is not None:
                    need(check_child(p['old'],p['oldrec'])==active,'HELD_ACTIVE_CHILD_CHANGED')
                candidate_current(120+DEVELOPMENT_STARTUP_RESERVE_SECONDS)
                command(['/usr/bin/systemctl','stop','qf-native-'+m['old_run_id']+'.service'],120)
                p['R']._quiet(p['old'],p['oldrec']);old_flat(p);venue=venue_flat(p)
                old_db=p['R']._logical_database(p['oldbase']/'state/trades.live.sqlite',p['old'].limits.uid)
                old_signals=p['R']._logical_database(p['oldbase']/'state/entry_attempts.sqlite3',p['old'].limits.uid)
                if active is None:
                    rotation.enter_context(existing_lock(ROOT/'single_bot.lock'))
                preimages_equal(p,fenced=True);old_flat(p);venue=venue_flat(p)
                def mark_intent():
                    nonlocal commit_intent_sent
                    commit_intent_sent=True
                if active is None:
                    mark_intent()
                    commit_selection(p,old_db,old_signals,venue)
                else:
                    candidate_current(DEVELOPMENT_STARTUP_RESERVE_SECONDS)
                    commit_selection(p,old_db,old_signals,venue,development_intent=mark_intent)
                release_start_fence(p)
            fcntl.flock(transition_fd,fcntl.LOCK_UN)
            command(['/usr/bin/systemctl','start',PARENT],120)
            deadline=time.monotonic()+150;answer=None
            while time.monotonic()<deadline:
                try:answer=read_loaded(p);break
                except (RuntimeError,OSError,ValueError,KeyError,sqlite3.Error,subprocess.TimeoutExpired):time.sleep(2)
            need(answer is not None,'UNKNOWN_NEW_LOAD_INSPECT_NO_REPEAT')
            event(work,'APPLIED',dict(state='NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM',business_after=answer,direct_order_commands=0))
            return answer
        except BaseException as error:
            resumed=None
            if fence_touched and not commit_intent_sent and (not stop_sent or stopped):
                try:
                    with ExitStack() as recovery:
                        if active is not None:
                            recovery.enter_context(p['D']['selection_lock'](HOME))
                            recovery.enter_context(existing_lock(ROOT/'single_bot.lock'))
                        restore_old_before_commit(p)
                    fcntl.flock(transition_fd,fcntl.LOCK_UN)
                    if stopped:
                        command(['/usr/bin/systemctl','start',PARENT],120)
                        resumed='ORIGINAL_PARENT_START_RETURNED; ACTUAL_MANAGEMENT_REQUIRES_INSPECTION'
                except BaseException as secondary:resumed=type(secondary).__name__
            if not os.path.lexists(work/'ADOPTION_INTENT.json'):raise
            event(work,'FAILED_INSPECT_ONLY',{'error_type':type(error).__name__,
                'error_code':str(error)if re.fullmatch('[A-Z0-9_]+',str(error))else'UNKNOWN',
                'parent_stop_sent':stop_sent,'parent_stop_returned':stopped,'commit_intent_sent':commit_intent_sent,
                'start_fence_marker_present':os.path.lexists(work/'CUTOVER_IN_PROGRESS'),'old_parent_resume':resumed})
            raise


def main():
    need(not sys.argv[1:],'NO_ARGUMENTS_FIXED_OPERATOR_ONLY')
    p=prepare()
    apply_prepared(p)
    m=p['m']
    print(json.dumps({'state':'NEW_LIVE_MULTI_DYNAMIC_LOADED_NOT_A_TRADE_CLAIM','run_id':m['run_id'],'policy_hash':m['new_policy_hash']}))


if __name__=='__main__':raise SystemExit('R187_DRAFT_NOT_RUNNABLE: Main must bind fixed before/post META and concrete API/Host steps; no adoption attempted.')
