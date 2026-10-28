"""Fixed AF6 execution62/independently pinned controller Main context for original cold primitives. Import is inert.
No incident authority, risk_day26 projection, signing or preparation writer.
"""
from contextlib import contextmanager
from dataclasses import asdict,replace
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
import ast,fcntl,hashlib,importlib,json,os,re,socket,sqlite3,stat,subprocess,sys,time,urllib.request
R=Path('/opt/quant-fabric');E=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1')
BASE=R/'14_ledgers/research_consumer_v1';DB=BASE/'consumer.sqlite3'
CONFIG=R/'09_configs/research_executor_v1/native_runtime.json'
PACKAGE='f70eefd8ac507dd6b4043e9b5a6d963b759551228c7ad3c846c24ad513825fc6'
RUN='dry-fa4f2ad1abc175d95d5e1c42e05223d7'
WINDOW_END='2026-10-27T08:30:00Z'
HEAD='62c387ea2bf2de7eccac211d5a42720a1af4a4c5';RELEASE=R/'06_services/research-executor-v1/releases'/HEAD
# HEAD/RELEASE are immutable execution identity, including record and cold proof.
CONTROLLER_HEAD=None
CONTROLLER_MANIFEST_PIN=None
CONTROLLER_CUSTODY_PIN=None
ACCOUNT_ROOT='executor/account_native_root.py'
EXECUTION_ACCOUNT_ROOT_PIN={'bytes':50177,'sha256':'e6ad4076b686870006695c3eca99b7099bd8c69eaacb7a05fd2f5f5761c0a26e'}
CONTROLLER_ACCOUNT_ROOT_PIN=None
STAGE=E/'R44_AF6_EXEC62_FIXED_NEXT_STAGES';WORK=E/('R44_ISOLATED_PREPARE_ONCE_'+PACKAGE)
ADOPTION=E/('R44_ORDINARY_AF6_ADOPTION_ONCE_'+RUN[4:]);PROBE=E/('R44_CLOSED_PROBE_ONCE_'+RUN[4:])
OLD_CONTROL=BASE/'11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7/control'
PROFILE=E/'R44_ISOLATED62_AF6_PREPARE_PREREQUISITES/NATIVE_PROFILE.json'
PARENT='qf-native-supervisor.service';CHILD='qf-native-'+RUN+'.service'
RECORD_PIN=None
COMMITTED_PIN=None
PROFILE_PIN={'bytes': 1120, 'sha256': 'a1f53df7baacd524d512b74e7f235a9a08e5f4ae5dc8fa9e25823edec8fd4595'}
CFG_PIN={'bytes':3523,'sha256':'8ce1b30ada379aeb53ab876c9e331191af8a78d78899e7314c70338a68702f37'}
MANIFEST_PIN={'bytes':18761,'sha256':'6e412ceb7f4527acc76419af32db1d046dc60ef4f6de2235dd0c5c3ee69dc7f5'}
CUSTODY_PIN={'bytes':817,'sha256':'bfbfb2af43597e7b7e718d62e0293092503c091c52c47a99812e53a30cd0fda8'}
SIGNED_MANIFEST_PIN={'bytes': 803, 'sha256': '48e430e7f7ad00156c9749dc6c397b24abb02ad077e0d1cb4b50f8a8c448f9f5'}
ARCHIVE_PIN={'bytes': 2580, 'sha256': 'b8ef50044fcf9ea28d91b25803974a57bc56d15195687ce7e86f834b612a5927'}
PREPARE_SOURCE_PIN={'bytes':31576,'sha256':'916fe3d5ee6e0d6223b1d4d773ac6150898386301b09e9b42c96da114c044aef'}
ADOPT_SOURCE_PIN={'bytes':23479,'sha256':'5a6ff620caeec23ae30e2de9da31e206b68c658582df188dbab2d2bc7c02d20e'}
CAP=128*1024**2;RESERVE=64*1024**2
HEALTHY=('cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service','quant-fabric-self-operating-daemon.service','hermes-gateway-cloud-hub.service')
ENV={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
SEAL=None;X=None

def need(ok,why):
 if not ok:raise ValueError(why)
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def _helpers(raw,want,names):
 need(pin(raw)==want,'ORIGINAL_HELPER_SOURCE_PIN')
 tree=ast.parse(raw);nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in names]
 need(len(nodes)==len(names)and {n.name for n in nodes}==set(names),'EXACT_HELPER_AST_SET')
 exec(compile(ast.Module(body=nodes,type_ignores=[]),'<fixed original Main helpers>','exec'),globals())

def initialize_helpers(prepare_raw,adopt_raw):
 _helpers(prepare_raw,PREPARE_SOURCE_PIN,('sha','encoded','parse','now','stamp','utc','valid_pin','directory','read','locked','disk_budget','guard','healthy'))
 # Only these inert primitives; no authority builder or old adopt.run is loaded.
 _helpers(adopt_raw,ADOPT_SOURCE_PIN,('exclusive','protected_directory','parent_argv'))

def identity():
 need(os.geteuid()==0 and socket.gethostname()=='cloud-hub-01','EXACT_ROOT_HOST')
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}));base='http://100.100.100.200/latest/meta-data/'
 ids={k:op.open(base+k,timeout=3).read(256).decode().strip()for k in('instance-id','region-id','eipv4')}
 need(ids=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'},'FRESH_IMDS')
 ram={k:int(v.split()[0])*1024 for k,v in(r.split(':',1)for r in Path('/proc/meminfo').read_text().splitlines())if k in('MemTotal','MemAvailable')}
 return {'utc':stamp(),'identity':ids,'RAM':ram}

def seal_guard(seal):
 need(type(seal)is dict and set(seal)=={'reference_pin','proof_pins','install_pin','start_pin','loaded_pin'},'DEFAULT_OFF_ACTUAL_SEAL_REQUIRED')
 need(type(seal['reference_pin'])is dict and set(seal['reference_pin'])=={'bytes','sha256'}
   and type(seal['reference_pin']['bytes'])is int and 0<seal['reference_pin']['bytes']<=200000
   and re.fullmatch('[0-9a-f]{64}',seal['reference_pin']['sha256']),'ACTUAL_HISTORY_REFERENCE_REQUIRED')

def controller_release():
 need(type(CONTROLLER_HEAD)is str and re.fullmatch('[0-9a-f]{40}',CONTROLLER_HEAD) and CONTROLLER_HEAD!=HEAD,'ACTUAL_FIXED_CONTROLLER_REQUIRED_DEFAULT_OFF')
 for value in (CONTROLLER_MANIFEST_PIN,CONTROLLER_CUSTODY_PIN,CONTROLLER_ACCOUNT_ROOT_PIN):
  need(type(value)is dict and set(value)=={'bytes','sha256'} and type(value['bytes'])is int
    and 0<value['bytes']<=200000 and type(value['sha256'])is str
    and re.fullmatch('[0-9a-f]{64}',value['sha256']),'ACTUAL_CONTROLLER_CUSTODY_REQUIRED_DEFAULT_OFF')
 return R/'06_services/research-executor-v1/releases'/CONTROLLER_HEAD

def source_identity():
 controller_release()
 return {'execution':{'source_commit':HEAD,'manifest':MANIFEST_PIN,'custody':CUSTODY_PIN},
   'controller':{'source_commit':CONTROLLER_HEAD,'manifest':CONTROLLER_MANIFEST_PIN,'custody':CONTROLLER_CUSTODY_PIN}}

def _release_files(root,manifest,custody):
 files=parse(read(root/'SOURCE_MANIFEST.json',expected=manifest))['files']
 need(type(files)is dict and len(files)==27,'EXACT27_SOURCE')
 read(root/'SOURCE_CUSTODY_RECEIPT.json',expected=custody)
 for name,want in files.items():
  need(type(name)is str and not Path(name).is_absolute() and '..'not in Path(name).parts
    and str(Path(name))==name,'EXACT27_RELATIVE_MEMBER')
  read(root/name,expected={k:want[k]for k in('bytes','sha256')})
 return files

def _dual_files():
 controller=controller_release()
 execution_files=_release_files(RELEASE,MANIFEST_PIN,CUSTODY_PIN)
 controller_files=_release_files(controller,CONTROLLER_MANIFEST_PIN,CONTROLLER_CUSTODY_PIN)
 need(set(execution_files)==set(controller_files) and ACCOUNT_ROOT in execution_files,'SAME27_SOURCE_MEMBERS')
 identity=lambda value:{k:value[k]for k in('bytes','sha256')}
 need(identity(execution_files[ACCOUNT_ROOT])==EXECUTION_ACCOUNT_ROOT_PIN
   and identity(controller_files[ACCOUNT_ROOT])==CONTROLLER_ACCOUNT_ROOT_PIN,'ONLY_FIXED_RETAINED_HISTORY_GUARD_REPLACEMENT')
 need(all(identity(execution_files[n])==identity(controller_files[n])for n in execution_files if n!=ACCOUNT_ROOT),
   'OTHER26_EXECUTION_BYTES_MUST_MATCH')
 return execution_files,controller_files

def source(expected_spec_sha):
 global X
 need(expected_spec_sha==MANIFEST_PIN['sha256'],'FIXED62_EXECUTION_SPEC_ONLY');seal_guard(SEAL)
 if X is not None:
  sources(X);return X
 files,controller_files=_dual_files();controller=controller_release()
 need(not any(n.split('.')[0]in('executor','producer')for n in sys.modules),'CLEAN_IMPORTS')
 sys.path.insert(0,str(controller));sys.dont_write_bytecode=True
 mods={key:importlib.import_module(name)for key,name in {'P':'executor.keyless_test_incident_root_source_v1',
  'A':'executor.account_native_root','C':'executor.freqtrade_consumer','K':'producer.contract_v1','I':'executor.intake_v1',
  'N':'executor.freqtrade_native_supervisor','S':'executor.freqtrade_supervisor','O':'executor.account_native_ordinary'}.items()}
 X=SimpleNamespace(**mods,release=RELEASE,spec={'source_commit':HEAD,'release_manifest':MANIFEST_PIN,'source_custody_receipt':CUSTODY_PIN,'files':files},
   controller_release=controller,controller_spec={'source_commit':CONTROLLER_HEAD,'release_manifest':CONTROLLER_MANIFEST_PIN,
   'source_custody_receipt':CONTROLLER_CUSTODY_PIN,'files':controller_files})
 sources(X);return X

def sources(x):
 files,controller_files=_dual_files();controller=controller_release()
 need(x.release==RELEASE and x.controller_release==controller
   and x.spec=={'source_commit':HEAD,'release_manifest':MANIFEST_PIN,'source_custody_receipt':CUSTODY_PIN,'files':files}
   and x.controller_spec=={'source_commit':CONTROLLER_HEAD,'release_manifest':CONTROLLER_MANIFEST_PIN,
   'source_custody_receipt':CONTROLLER_CUSTODY_PIN,'files':controller_files},'EXACT_DUAL_SOURCE_DESCRIPTORS')
 need(set(files)==x.P.SOURCE_MEMBERS,'EXACT27_MEMBERS')
 for name,module in tuple(sys.modules.items()):
  if name.split('.')[0]not in('executor','producer'):continue
  path=getattr(module,'__file__',None)
  if path:need(Path(path).resolve().is_relative_to(controller)and str(Path(path).resolve().relative_to(controller))in controller_files,'ACTUAL_IMPORTED_CONTROLLER_SOURCE')

def consumer(x,*,writable=False):
 return SimpleNamespace(directory=BASE,db=DB,
  connect=(lambda:x.C.Consumer.connect(SimpleNamespace(db=DB)))if writable else(lambda:x.P.readonly_db(DB,0)),
  _check_prepared=lambda r:x.C.Consumer._check_prepared(SimpleNamespace(directory=BASE,db=DB),r),
  _authoritative=lambda r:x.C.Consumer._authoritative(consumer(x),r))

def root_view(x):
 with x.P.readonly_db(DB,0)as c:return x.P.dump_connection(c)

def record_row(x,statuses=('PREPARED',)):
 for value in (RECORD_PIN,COMMITTED_PIN):
  need(type(value)is dict and set(value)=={'bytes','sha256'}and type(value['bytes'])is int and 0<value['bytes']<=200000 and type(value['sha256'])is str and re.fullmatch('[0-9a-f]{64}',value['sha256']),'ACTUAL_AF6_PREPARED_PINS_REQUIRED_DEFAULT_OFF')
 committed=parse(read(WORK/'CONSUMER_COMMITTED.json',expected=COMMITTED_PIN))
 record=parse(read(BASE/PACKAGE/'input/binding.json',expected=RECORD_PIN))
 need(committed['record']==record and committed['source_commit']==HEAD and committed['old_ledger_unchanged']is True
   and committed['stop']is committed['start']is committed['LIVE']is False,'ACTUAL_AF6_COMMIT')
 with x.P.readonly_db(DB,0)as c:rows=x.P._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs WHERE digest=? OR run_id=?',(PACKAGE,RUN))
 need(len(rows)==1,'EXACT_ONE_AF6_ROW');row={k:x.P.typed(v)for k,v in rows[0].items()}
 original=dict(committed['row']);original['status']=row['status']
 need(row==original and row['status']in statuses,'ORIGINAL_AF6_ROW_EXCEPT_STATUS')
 x.C.Consumer._check_prepared(SimpleNamespace(directory=BASE,db=DB),record)
 need(record['account_gate_scope']['source_commit']==HEAD and record['account_gate_scope']['legacy_run_ids']==[]
   and record['account_gate_scope']['account_id']=='qfthin-isolated-20261027-r2'and record['account_execution_role']=='ORIGINAL_STRATEGY',
   'EXACT_INDEPENDENT_ORDINARY_PROFILE')
 need(pin(read(PROFILE))==PROFILE_PIN and record['native_profile_sha256']==PROFILE_PIN['sha256'],'ROOT705_PROFILE')
 from executor.keyless_test_incident_v1 import load_optional
 need(load_optional(consumer(x),record)is None and x.O.fixed_incident_target(record)is False,'AF6_MUST_BE_ORIGINAL_ORDINARY')
 signed_package(x);return row,record

def signed_package(x):
 with x.P.readonly_db(R/'14_ledgers/research_intake_v1/intake.sqlite3',0)as c:
  rows=x.P._rows(c,'SELECT status,manifest,archive FROM packages WHERE digest=?',(PACKAGE,))
  keys=c.execute('SELECT pubkey FROM producers WHERE producer=?',('local-01-qfthin',)).fetchall()
 need(len(rows)==len(keys)==1 and rows[0]['status']in('VERIFIED','DRYRUN'),'REGISTERED_VERIFIED_INTAKE')
 row=rows[0];need(pin(row['archive'])==ARCHIVE_PIN and pin(row['manifest'])==SIGNED_MANIFEST_PIN,'ORIGINAL704_BYTES')
 m,f=x.I.unpack(row['archive']);x.K.validate_manifest(m,now=now());x.K.verify(m,keys[0][0]);x.I.validate_contents(m,f)
 need(x.K.canonical(m)==row['manifest']and x.K.identity_hash(m)==PACKAGE and m['test']is True,'ORIGINAL_SIGNATURE_TARGET')
 diag=parse(f['evidence.json'])['diagnostic']
 need(diag['window_start']=='2026-10-27T06:30:00Z'and diag['window_end']==WINDOW_END and diag['slot_count']==24 and diag['slot_minutes']==5,'EXACT_SIGNED_AF6_WINDOW')
 need(now()<utc(WINDOW_END),'SIGNED_STRATEGY_WINDOW_OVER_NO_START')
 return m,f

def reference(x,record):
 a=x.P.CONTROL/x.A._ISOLATED_NAME;b=x.P.CONTROL/x.A._ISOLATED_PIN_NAME
 raw=read(a,200000,expected=SEAL['reference_pin']);need(read(b,65)==(pin(raw)['sha256']+'\n').encode(),'FIXED_REFERENCE_PINFILE')
 ref=x.A._isolated_reference(consumer(x),record);need(ref is not None and x.P.post_bytes(ref)==raw,'ACTUAL_STOP_BUILDER_REFERENCE')
 return ref

def unit_absent(x,name):
 u=x.P._unit(name);need(u.get('LoadState')=='not-found'and not x.P._cgroup_members(name),'ORIGINAL_UNIT_MUST_BE_ABSENT')

def authority_pins():
 names=('keyless_test_incident_r3.json','keyless_test_incident_r3.sha256','keyless_test_incident_provider_descriptor_v1.json',
  'keyless_test_incident_provider_descriptor_v1.sha256','keyless_test_incident_target_profile.json')
 return {n:pin(read(OLD_CONTROL/n))for n in names}

def checks(x,identity_check,*,prepared=None,expected_healthy=None,expected_old_gate_sha=None):
 guard(identity_check,reserve_image=False);sources(x);row,record=record_row(x)
 if prepared is not None:need(row==prepared,'ACTUAL_PREPARED_UNCHANGED')
 ref=reference(x,record)
 with x.P.readonly_db(DB,0)as c:x.A._isolated_history_guard(consumer(x),record,c,ref,stage='native_slot',uid=65532)
 unit_absent(x,PARENT);unit_absent(x,CHILD)
 state=BASE/PACKAGE/'state'
 for name in('trades.dryrun.sqlite','entry_attempts.sqlite3','loaded_runtime.json','account_request.json'):
  need(not os.path.lexists(state/name),'AF6_NEVER_STARTED_REQUIRED')
 need(not os.path.lexists(BASE/PACKAGE/'control/native_isolated_start_attempt.json'),'AF6_START_ALREADY_ATTEMPTED')
 old=parse(read(CONFIG,expected=CFG_PIN));lim=dict(old['limits']);lim.update(release_root=str(RELEASE),local_preflight_sha256='0'*64)
 native=x.N.NativeSupervisor(consumer(x),x.N.NativeLimits(**lim),runner=x.P._native_read_command)
 native._quota(state);native.plan(record)
 hp=healthy(x);oldpins=authority_pins();oldsha=sha(encoded(oldpins))
 if expected_healthy is not None:need(hp==expected_healthy,'HEALTHY_SERVICES_CHANGED')
 if expected_old_gate_sha is not None:need(oldsha==expected_old_gate_sha,'ORIGINAL_AUTHORITY_CHANGED')
 return {'healthy':hp,'old_gate_sha256':oldsha}
