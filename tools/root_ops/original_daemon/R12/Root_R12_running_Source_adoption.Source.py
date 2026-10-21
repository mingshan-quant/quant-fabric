"""R12 fixed adoption replacing one reviewed running R11 Source; unbound.

Default preflight is read-only. A protected, fully whole-bound Main input is
mandatory. No Worker/API/account/ledger mutation; one CAS and one daemon restart.
"""
from pathlib import Path
import argparse,ast,datetime,hashlib,http.client,importlib,os,re,shlex,socket,ssl,stat,subprocess,sys,time,types,urllib.request
import json
ROOT=Path('/opt/quant-fabric')
UNIT='quant-fabric-self-operating-daemon.service'
OTHERS=('cloud-hub-api-tls.service','cloud-hub-api.service','cloud-hub-worker-transport-mux.service')
DROPIN=Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service.d/consumer-migration.conf')
DROPIN_SHA='8615c7bb1a2f1a44ad18e6cd90bc4ea7927f60128fdef82346bb951ea527650b'
FRAGMENT=Path('/etc/systemd/system/quant-fabric-self-operating-daemon.service')
FRAGMENT_SHA='a55b1180815f92df5a64a76e7f3fd55b069becbc6c4348823dfcf0be083f8c19'
EVENT=Path('/root/qf-r19-original-daemon-forward-r12-20261021-r1')
PUBLIC=ROOT/'04_reports/r19-original-daemon-forward-r12-r1'
BINDING=PUBLIC/'ADOPTION_BINDING.json'
ENTRY=PUBLIC/'self_operating_daemon.py'
OWNER=PUBLIC/'daemon-owner.json'
MAIN=ROOT/'06_services/cloud-hub-api/main.py'
MAIN_SHA='f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'
PYTHON=ROOT/'06_services/cloud-hub-api/venv/bin/python'
EXE=ROOT/'06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
EXE_SHA='c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62'
HELPER_SHA='0ca011f25f3826ea61542521616ad9d99f08c7e80551f631477d02df691beafc'
BOOT_SHA='ddcc171f35c53513182e6dd0693204af29cafefbb32ec0b5ff6d2bd73c0fad17'
IMPORT_PINS={'capacity_guard.py':'13c87d0c79559af8363125ad83d23b22d5432bfdb5232d555d6e14c7eb6a2103','jsonl_safe_reader.py':'606094b64ef344a7693f2f7816345ed504c553cff6e5a717fa4188f2d606c876','worker_dispatch_gate.py':'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87','safe_task_ingestion.py':'d32f71b8c0fa620dd70577b28cccb32e46c0a90dc331d4de1334ed59b463ffec','topology_policy.py':'bc690eb19d8c0bb264149be2386c3d267fad8750b9635c7243fcc8895b95d140'}
MAX_SOURCE=524288
BASE_FIELDS=('pid','start_ticks','cmdline_sha256','exe_sha256','unit_exec_sha256')
UNIT_KEYS=('ActiveState','SubState','MainPID','ExecStart','FragmentPath','DropInPaths','WorkingDirectory','User','Group','Type','Restart','KillMode','NeedDaemonReload')
def need(v,code):
 if not v:raise RuntimeError(code)

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()

def sha(b):return hashlib.sha256(b).hexdigest()

def enc(v):return(json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()

def shape(s):return(s.st_dev,s.st_ino,s.st_mode,s.st_uid,s.st_gid,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)

def physical(p,missing=False):
 need(p.is_absolute()and p.resolve(strict=not missing)==p,'PHYSICAL_PATH_REQUIRED')
 for q in (p.parent,*p.parent.parents):
  a=q.lstat();need(stat.S_ISDIR(a.st_mode)and not q.is_symlink()and a.st_uid==0 and not a.st_mode&0o022,'PARENT_PROTECTION')
 need(not p.is_symlink(),'SYMLINK_REFUSED')

def read(p,pin=None,size=None,cap=MAX_SOURCE,mode=None):
 physical(p);a=p.lstat();need(stat.S_ISREG(a.st_mode)and a.st_nlink==1 and a.st_uid==0 and not a.st_mode&0o022 and 0<a.st_size<=cap,'FILE_PROTECTION_OR_BOUND')
 if size is not None:need(a.st_size==size,'FILE_LENGTH')
 if mode is not None:need(a.st_gid==0 and stat.S_IMODE(a.st_mode)==mode,'FILE_OWNER_MODE')
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 try:
  need(shape(os.fstat(fd))==shape(a),'OPEN_IDENTITY');parts=[];n=0
  while True:
   b=os.read(fd,min(65536,cap+1-n))
   if not b:break
   n+=len(b);need(n<=cap,'FULL_READ_BOUND');parts.append(b)
  b=b''.join(parts);need(len(b)==a.st_size and shape(os.fstat(fd))==shape(a)==shape(p.lstat()),'FULL_READ_IDENTITY')
 finally:os.close(fd)
 if pin is not None:need(sha(b)==pin,'WHOLE_PIN_MISMATCH')
 return b,shape(a)

def dirsync(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.fsync(fd)
 finally:os.close(fd)

def frozen(p,b):
 physical(p,missing=True);need(not os.path.lexists(p),'ATTEMPT_FILE_EXISTS')
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb')as f:f.write(b);f.flush();os.fsync(f.fileno())
 read(p,sha(b),len(b),mode=0o600);dirsync(p.parent)

SOURCE_PREFLIGHT_PHASE=False
AUDIT_INSTALLED=False
def source_audit(event,args):
 if not SOURCE_PREFLIGHT_PHASE:return
 denied=event.startswith(('socket.','subprocess.','ctypes.'))or event in ('sqlite3.connect','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.chown','os.symlink','os.link','os.system','os.truncate')
 if event=='open':
  mode=args[1];flags=args[2]
  denied=denied or(type(mode)is str and any(c in mode for c in 'wax+'))or(type(flags)is int and bool(flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
 need(not denied,'SOURCE_PREFLIGHT_SIDE_EFFECT_REFUSED')
def qualified_sources(b):
 global SOURCE_PREFLIGHT_PHASE,AUDIT_INSTALLED
 if not AUDIT_INSTALLED:sys.addaudithook(source_audit);AUDIT_INSTALLED=True
 need(SOURCE_PREFLIGHT_PHASE is False,'NO_NESTED_SOURCE_PREFLIGHT')
 SOURCE_PREFLIGHT_PHASE=True
 try:return verify_sources(b)
 finally:SOURCE_PREFLIGHT_PHASE=False
def host_identity():
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}));base='http://100.100.100.200/latest/meta-data/'
 values={}
 for name in ('instance-id','region-id','eipv4'):
  with op.open(base+name,timeout=3)as response:
   raw=response.read(257);need(0<len(raw)<=256,'FIXED_IMDS_BOUND');values[name]=raw.decode().strip()
 values['hostname']=socket.gethostname()
 need(values=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85','hostname':'cloud-hub-01'},'FIXED_HOST_IDENTITY_REQUIRED');return values
class LocalTLS(http.client.HTTPSConnection):
 def connect(self):
  plain=socket.create_connection(('127.0.0.1',self.port),timeout=self.timeout)
  self.sock=self._context.wrap_socket(plain,server_hostname='47.239.19.85')
def health():
 ca=ROOT/'09_configs/cloud-hub-api/tls/worker-ca.pem';read(ca,'a2505b71aac3eaf562e59c25b208ea0df7927f83286ec6257d8852f096803c11',1549,cap=65536,mode=0o644)
 context=ssl.create_default_context(cafile=str(ca));need(context.verify_mode==ssl.CERT_REQUIRED and context.check_hostname,'ORIGINAL_TLS_VERIFICATION_REQUIRED')
 result=[]
 for port in (18443,18080):
  connection=LocalTLS('47.239.19.85',port,context=context,timeout=2)
  try:
   connection.request('GET','/health',headers={'Connection':'close'});response=connection.getresponse();raw=response.read(65537)
   need(len(raw)<=65536,'HEALTH_RESPONSE_BOUND');value=json.loads(raw)
   need(response.status==200 and type(value)is dict and value.get('status')=='ok'and value.get('service')=='cloud-hub-api','ORIGINAL_HEALTH_REQUIRED')
   result.append({'port':port,'HTTP':200,'service':'cloud-hub-api'})
  finally:connection.close()
 return result

def digest(value):return type(value)is str and re.fullmatch('[0-9a-f]{64}',value)is not None
def reference(value):
 need(type(value)is dict and set(value)=={'bytes','sha256'}and type(value['bytes'])is int and 0<value['bytes']<=MAX_SOURCE and digest(value['sha256']),'BOUND_REFERENCE_REQUIRED')
 return value
def timestamp(value):
 need(type(value)is str and value.endswith('Z'),'UTC_TIMESTAMP_REQUIRED')
 result=datetime.datetime.fromisoformat(value[:-1]+'+00:00')
 need(result.utcoffset()==datetime.timedelta(0),'UTC_TIMESTAMP_REQUIRED');return result
def binding_contract(b):
 keys={'schema','observed_at','valid_until','run_base','profile','index','daemon','owner','services'}
 need(type(b)is dict and set(b)==keys and b['schema']=='fixed_original_daemon_RUN_adoption_binding_v1','BINDING_EXACT_FIELDS')
 start,end=timestamp(b['observed_at']),timestamp(b['valid_until'])
 need(0<(end-start).total_seconds()<=120,'FINITE_BASELINE_WINDOW')
 need(type(b['run_base'])is str and re.fullmatch(r'11_packages/research_supply/run-source-[0-9a-f]{64}',b['run_base']),'CONTENT_RUN_REQUIRED')
 for key in ('profile','index','daemon','owner'):reference(b[key])
 need(type(b['services'])is dict and set(b['services'])=={UNIT,*OTHERS},'FIXED_FOUR_SERVICE_BASELINES')
 for row in b['services'].values():
  need(type(row)is dict and set(row)==set(BASE_FIELDS)and all(type(row[k])is int and row[k]>0 for k in ('pid','start_ticks'))and all(digest(row[k])for k in BASE_FIELDS[2:]),'TYPED_SERVICE_BASELINE')
 return b
def in_window(b):
 value=datetime.datetime.now(datetime.timezone.utc)
 need(timestamp(b['observed_at'])<=value<=timestamp(b['valid_until']),'FRESH_BASELINE_EXPIRED_OR_FUTURE')
def run_action(args):
 need(args in (['daemon-reload'],['restart',UNIT]),'FIXED_SERVICE_ACTION_ONLY')
 return subprocess.run(['/usr/bin/systemctl',*args],capture_output=True,timeout=30,check=True)
def unit(name):
 need(name in (UNIT,*OTHERS),'FIXED_UNIT_ONLY')
 p=subprocess.run(['/usr/bin/systemctl','show',name,'--no-pager',*['--property='+k for k in UNIT_KEYS]],capture_output=True,text=True,timeout=8,check=True)
 need(len(p.stdout.encode())<=16384,'UNIT_PUBLIC_OUTPUT_BOUND')
 row=dict(line.split('=',1)for line in p.stdout.splitlines()if'='in line)
 need(set(row)==set(UNIT_KEYS),'UNIT_PUBLIC_FIELDS');return row
def process(row):
 need(row['ActiveState']=='active'and row['SubState']=='running'and row['MainPID'].isdigit(),'SERVICE_NOT_RUNNING')
 pid=int(row['MainPID']);need(pid>0,'PID_POSITIVE');base=Path('/proc')/str(pid)
 before=(base/'stat').read_bytes();need(0<len(before)<=4096,'PROC_STAT_BOUND')
 fields=before.rsplit(b')',1)[1].split();need(len(fields)>19 and fields[0]not in (b'Z',b'X'),'LIVE_PROCESS_REQUIRED')
 cmd=(base/'cmdline').read_bytes();need(0<len(cmd)<=16384,'ARGV_BOUND')
 exe=(base/'exe').resolve(strict=True);need(exe==EXE,'FIXED_PYTHON_EXECUTABLE')
 read(exe,EXE_SHA,21730776,cap=24*1024*1024)
 after=(base/'stat').read_bytes();need(after.rsplit(b')',1)[1].split()[19]==fields[19],'PID_BIRTH_CHANGED')
 return {'pid':pid,'start_ticks':int(fields[19]),'cmdline_sha256':sha(cmd),'exe_sha256':EXE_SHA,'unit_exec_sha256':sha(row['ExecStart'].encode())},[v.decode('utf-8')for v in cmd.rstrip(b'\0').split(b'\0')]
def fixed_unit_policy(row):
 need(row['FragmentPath']==str(FRAGMENT)and row['DropInPaths']==str(DROPIN)and row['WorkingDirectory']==str(ROOT)and row['User']in ('','root')and row['Group']in ('','root')and row['Type']=='simple'and row['Restart']=='always'and row['KillMode']=='control-group'and row['NeedDaemonReload']=='no','ORIGINAL_UNIT_POLICY_REQUIRED')
def all_baselines(b):
 result={}
 for name in (UNIT,*OTHERS):
  u=unit(name);value,argv=process(u)
  need(value==b['services'][name],'SERVICE_BASELINE_CHANGED')
  if name==UNIT:fixed_unit_policy(u)
  else:need(u['NeedDaemonReload']=='no','OTHER_SERVICE_PENDING_CONFIGURATION')
  result[name]={'unit':u,'process':value,'argv':argv}
 return result
def canonical_json(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def verify_sources(b):
 base=ROOT/b['run_base'];pr,_=read(base/'profile.json',b['profile']['sha256'],b['profile']['bytes'],cap=131072);p=json.loads(pr)
 need(type(p)is dict and p.get('source_directory')==b['run_base']+'/runtime','RUN_DIRECTORY_BOUND')
 groups=p.get('profiles');need(type(groups)is dict and {k:len(v)for k,v in groups.items()}=={'control':35,'material':32,'result':34},'REVIEWED_ROLE_COUNTS')
 flat={n:h for group in groups.values()for n,h in group.items()}
 need(len(flat)==101 and sum(map(len,groups.values()))==101 and all(digest(h)for h in flat.values()),'EXACT_101_UNIQUE')
 identity=sha(canonical_json({'profiles':groups,'dependencies':p['dependencies']}))
 need(b['run_base']=='11_packages/research_supply/run-source-'+identity,'PROFILE_CONTENT_ADDRESS')
 need(flat['research_run_profile.py']==HELPER_SHA and flat['research_run_bootstrap.py']==BOOT_SHA,'ORIGINAL_LOADER_BODY_REQUIRED')
 need(all(flat.get(n)==h for n,h in IMPORT_PINS.items()),'REVIEWED_FIVE_IMPORT_PINS')
 raws={};total=0
 for name,pin in flat.items():
  part=Path(name);need(not part.is_absolute()and'..'not in part.parts and part.as_posix()==name,'SOURCE_RELATIVE_NAME')
  raw,_=read(base/'runtime'/name,pin);total+=len(raw);need(total<=4194304,'RUN_FOUR_MIB_BOUND');raws[name]=raw
 ir,_=read(base/'TYPED_IMPLEMENTATION_PINS.json',b['index']['sha256'],b['index']['bytes'],cap=131072);index=json.loads(ir)
 need(type(index)is dict and type(index.get('members'))is dict and len(index['members'])==100,'EXACT_INDEX100')
 for name,pin in flat.items():
  if name=='qf_typed_migration_r2/loaded.py':continue
  module=name[:-3].removesuffix('/__init__').replace('/','.')
  need(index['members'].get(module)=={'bytes':len(raws[name]),'path':'runtime/'+name,'sha256':pin},'INDEX_MEMBER_BINDING')
 tree=ast.parse(raws['qf_typed_migration_r2/loaded.py']);assign=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='INDEX_SHA'for t in n.targets))
 need(ast.literal_eval(assign.value)==sha(ir),'LOADED_INDEX_PIN')
 read(MAIN,MAIN_SHA,277265)
 raw,_=read(ENTRY,b['daemon']['sha256'],b['daemon']['bytes']);compile(raw,str(ENTRY),'exec',dont_inherit=True)
 owner_raw,_=read(OWNER,b['owner']['sha256'],b['owner']['bytes'],cap=131072);owners=json.loads(owner_raw)
 expected={'schema_version':'research_consumer_owner_scope_v1','entrypoints':{str(ENTRY):b['daemon']['sha256']},'import_modules':{'main':{'path':str(MAIN),'sha256':MAIN_SHA}}}
 need(owners==expected and canonical_json(owners)==canonical_json(expected),'EXACT_THIN_OWNER')
 # Original helper and Finder; never import actual API or execute daemon entry.
 helper=types.ModuleType('_qf_original_daemon_preflight_profile');helper.__file__=str(base/'runtime/research_run_profile.py')
 exec(compile(raws['research_run_profile.py'],helper.__file__,'exec',dont_inherit=True),helper.__dict__)
 directory,actual=helper.verify(ROOT,p,groups['control'],loaded=False);need(directory==base/'runtime'and actual==flat,'ORIGINAL_PROFILE_QUALIFICATION')
 finder=helper.install(ROOT,p,groups['control'],owners['import_modules']);loaded=[]
 try:
  for name,pin in IMPORT_PINS.items():
   module=importlib.import_module(name[:-3]);loader=getattr(module,'__loader__',None)
   need(type(loader).__name__=='RunLoader'and loader.path==directory/name and loader.pin==pin and getattr(module,'_QF_VERIFIED_SOURCE_SHA',None)==pin,'FIVE_IMPORT_LOADED_IDENTITY');loaded.append(name)
 finally:
  sys.meta_path.remove(finder)
 # No second verify(loaded=True) after removing Finder; freshly hash all Source again.
 for name,pin in flat.items():read(base/'runtime'/name,pin,len(raws[name]))
 read(ENTRY,b['daemon']['sha256'],b['daemon']['bytes']);read(OWNER,b['owner']['sha256'],b['owner']['bytes']);read(MAIN,MAIN_SHA,277265)
 return {'profile_sha256':sha(pr),'index_sha256':sha(ir),'Source101_whole':True,'Source_bytes':total,'five_imports':loaded,'API_imported':False,'daemon_executed':False}
def expected_argv(b):
 base=ROOT/b['run_base']
 return [str(PYTHON),'-B',str(base/'runtime/research_run_bootstrap.py'),'--root',str(ROOT),'--profile',str(base/'profile.json'),'--profile-sha256',b['profile']['sha256'],'--owner-scope',str(OWNER),'--owner-scope-sha256',b['owner']['sha256'],'--entry',str(ENTRY),'--entry-sha256',b['daemon']['sha256']]
def dropin_bytes(b):return ('[Service]\nExecStart=\nExecStart='+shlex.join(expected_argv(b))+'\n').encode()
def execstart_argv(row):
 match=re.search(r'argv\[\]=(.*?) ; ignore_errors=',row['ExecStart']);need(match is not None,'SYSTEMD_PUBLIC_ARGV_SHAPE');return shlex.split(match.group(1))
def event_status():
 if not os.path.lexists(EVENT):return {'status':'NO_ATTEMPT'}
 physical(EVENT);a=EVENT.lstat();need(stat.S_ISDIR(a.st_mode)and a.st_uid==0 and a.st_gid==0 and stat.S_IMODE(a.st_mode)==0o700,'EVENT_PROTECTION')
 result=EVENT/'RESULT.json'
 if not os.path.lexists(result):return {'status':'HOLD_INCOMPLETE_ATTEMPT_DO_NOT_REPLAY'}
 raw,_=read(result,cap=65536,mode=0o600);value=json.loads(raw)
 need(type(value)is dict and value.get('schema')=='original_daemon_single_adoption_result_v1','RESULT_SCHEMA')
 return {'status':'ATTEMPT_FINAL_NO_REPLAY','result':value}
def read_binding(pin):
 need(digest(pin),'BOUND_BINDING_SHA_REQUIRED');raw,_=read(BINDING,pin,cap=65536)
 return binding_contract(json.loads(raw)),sha(raw)
def preflight(b,adoption_sha):
 binding_contract(b);in_window(b);check_running_adoption(b,adoption_sha)
 need(event_status()['status']=='NO_ATTEMPT','STATUS_FIRST_ALREADY_ATTEMPTED')
 read(FRAGMENT,FRAGMENT_SHA,556,cap=65536);before,identity=read(DROPIN,DROPIN_SHA,861,cap=65536)
 host=host_identity();health_before=health();baselines=all_baselines(b);sources=qualified_sources(b);in_window(b)
 need(all_baselines(b)==baselines,'FRESH_SERVICE_CUT_CHANGED')
 raw,last=read(DROPIN,DROPIN_SHA,861,cap=65536);need(raw==before and last==identity,'DROPIN_CUT_CHANGED')
 check_running_adoption(b,adoption_sha)
 return {'adoption_decision_sha256':adoption_sha,'status':'PREFLIGHT_SOURCE_AND_BASELINE_PASS_NO_MUTATION','sources':sources,'baseline':baselines,'host':host,'health':health_before,'dropin_before_sha256':sha(before),'dropin_after_sha256':sha(dropin_bytes(b)),'API_loaded':False,'research_authority':False}
def cas_dropin(before,oldidentity,new):
 need(read(DROPIN,DROPIN_SHA,861,cap=65536)==(before,oldidentity),'DROPIN_PRECOMMIT_CHANGED')
 temp=DROPIN.parent/'.r19-original-daemon-dropin-once.tmp';need(not os.path.lexists(temp),'CAS_TEMP_ALREADY_EXISTS')
 fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 try:
  with os.fdopen(fd,'wb',closefd=False)as f:f.write(new);f.flush();os.fsync(f.fileno())
  os.fchown(fd,0,0);os.fchmod(fd,0o644);os.fsync(fd)
 finally:os.close(fd)
 read(temp,sha(new),len(new),cap=65536,mode=0o644)
 need(read(DROPIN,DROPIN_SHA,861,cap=65536)==(before,oldidentity),'DROPIN_FINAL_PRECOMMIT_CHANGED')
 os.replace(temp,DROPIN);dirsync(DROPIN.parent);read(DROPIN,sha(new),len(new),cap=65536,mode=0o644)
def preserved_services(b,baseline):
 for name in OTHERS:
  u=unit(name);value,_=process(u);same_static_unit(u,baseline[name]['unit'])
  need(all(value[k]==b['services'][name][k]for k in PROCESS_FIELDS),'PRESERVED_PROCESS_CHANGED')
  need(static_exec(u['ExecStart'])==static_exec(baseline[name]['unit']['ExecStart']),'PRESERVED_STATIC_EXEC_CHANGED')
def public_error(error):
 # Only literal need() codes from this exact Source are public; no raw exceptions.
 codes={n.args[1].value for n in ast.walk(ast.parse(Path(__file__).read_bytes()))if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='need'and len(n.args)>1 and isinstance(n.args[1],ast.Constant)and type(n.args[1].value)is str}
 return str(error)if type(error)is RuntimeError and str(error)in codes else 'UNMAPPED_EXCEPTION'
def operate(action,b,binding_sha,adoption_sha):
 need(action in {'preflight','apply','status'},'FIXED_OPERATION')
 status=event_status()
 if action=='status'or status['status']!='NO_ATTEMPT':return status
 summary=preflight(b,adoption_sha)
 if action=='preflight':return summary
 # Once this directory exists any future invocation is status-only, never replay.
 physical(EVENT,missing=True);os.mkdir(EVENT,0o700);dirsync(EVENT.parent);os.umask(0o077)
 phase='EVENT_CREATED'
 try:
  before,oldidentity=read(DROPIN,DROPIN_SHA,861,cap=65536);new=dropin_bytes(b)
  frozen(EVENT/'dropin.before',before)
  frozen(EVENT/'PREIMAGE.json',enc({'binding_sha256':binding_sha,'baseline':summary['baseline'],'dropin_identity':list(oldidentity),'old_sha256':sha(before),'new_sha256':sha(new),'utc':now()}))
  frozen(EVENT/'INTENT.json',enc({'schema':'original_daemon_single_adoption_intent_v1','unit':UNIT,'binding_sha256':binding_sha,'new_dropin_sha256':sha(new),'utc':now(),'replay_allowed':False,'running_Source_adoption_decision_sha256':adoption_sha,'old_candidate_status':'RUNNING_R11_REPLACED_NOT_RESEARCH_SUCCESS'}))
  in_window(b);need(host_identity()==summary['host'],'FINAL_HOST_CHANGED');health();need(all_baselines(b)==summary['baseline'],'FINAL_SERVICE_PRECOMMIT_CHANGED')
  adoption_contract(json_ref(ADOPTION,adoption_sha),b);in_window(b)
  cas_dropin(before,oldidentity,new);phase='DROPIN_CAS_COMMITTED'
  frozen(EVENT/'CAS.json',enc({'status':phase,'new_sha256':sha(new),'utc':now()}))
  frozen(EVENT/'RELOAD_ATTEMPT.json',enc({'action':'daemon-reload','utc':now()}));run_action(['daemon-reload']);phase='DAEMON_RELOAD_RETURNED'
  u=unit(UNIT);fixed_unit_policy(u);old,_=process(u)
  need({k:old[k]for k in BASE_FIELDS if k!='unit_exec_sha256'}=={k:b['services'][UNIT][k]for k in BASE_FIELDS if k!='unit_exec_sha256'},'DAEMON_CHANGED_BEFORE_RESTART')
  need(execstart_argv(u)==expected_argv(b),'RELOADED_ARGV_NOT_EXACT');preserved_services(b,summary['baseline'])
  remaining_restart_last_guard(b,adoption_sha)
  frozen(EVENT/'RESTART_ATTEMPT.json',enc({'action':'restart','unit':UNIT,'utc':now()}));run_action(['restart',UNIT]);phase='SINGLE_RESTART_RETURNED'
  # Observation is bounded and never retries a service action.
  deadline=time.monotonic()+30;last=None
  while time.monotonic()<deadline:
   u=unit(UNIT)
   if u['ActiveState']=='active'and u['SubState']=='running':
    value,argv=process(u)
    need(argv==expected_argv(b)and static_exec(u['ExecStart'])=={'path':str(PYTHON),'argv':argv,'ignore_errors':'no'},'NEW_DAEMON_ARGV_NOT_EXACT')
    need((value['pid'],value['start_ticks'])!=(b['services'][UNIT]['pid'],b['services'][UNIT]['start_ticks']),'OLD_DAEMON_PROCESS_RETAINED')
    fixed_unit_policy(u);preserved_services(b,summary['baseline']);health();read(DROPIN,sha(new),len(new),cap=65536)
    last=value;break
   time.sleep(1)
  need(last is not None,'NEW_DAEMON_OBSERVATION_TIMEOUT')
  outcome={'schema':'original_daemon_single_adoption_result_v1','status':'SINGLE_SERVICE_STARTED_WAIT_REAL_HOOK_AND_CONSUMPTION_PROOF','phase':phase,'unit':UNIT,'new_process':last,'binding_sha256':binding_sha,'dropin_sha256':sha(new),'utc':now(),'API_or_Worker_restart':False,'loaded_business_and_research_acceptance':False,'running_Source_adoption_decision_sha256':adoption_sha,'old_candidate_status':'RUNNING_R11_REPLACED_NOT_RESEARCH_SUCCESS'}
 except Exception as error:
  outcome={'schema':'original_daemon_single_adoption_result_v1','status':'HOLD_RECONCILE_THIS_ATTEMPT_NO_RETRY_NO_ROLLBACK','phase':phase,'error_class':type(error).__name__,'error_code':public_error(error),'utc':now(),'automatic_retry':False,'automatic_rollback':False}
 frozen(EVENT/'RESULT.json',enc(outcome));return outcome
EXEC_KEYS={'pid', 'argv[]', 'start_time', 'stop_time', 'code', 'path', 'status', 'ignore_errors'}
RUNTIME_UNIT_FIELDS={'ExecStart', 'MainPID', 'ActiveState', 'NeedDaemonReload', 'SubState'}
PROCESS_FIELDS=('pid', 'start_ticks', 'cmdline_sha256', 'exe_sha256')
def static_exec(raw):
    need(type(raw) is str and raw.startswith('{ ') and raw.endswith(' }') and raw.count('{') == raw.count('}') == 1, 'SINGLE_EXECSTART_REQUIRED')
    parts = raw[2:-2].split(' ; ')
    out = {}
    for part in parts:
        need('=' in part, 'EXECSTART_FIELD')
        k, v = part.split('=', 1)
        need(k in EXEC_KEYS and k not in out, 'EXECSTART_DUPLICATE_OR_UNKNOWN_FIELD')
        out[k] = v
    need(set(out) == EXEC_KEYS and out['ignore_errors'] == 'no' and out['path'].startswith('/opt/quant-fabric/'), 'EXECSTART_EXACT_STATIC_FIELDS')
    args = shlex.split(out['argv[]'])
    need(bool(args) and args[0] == out['path'] and ('{' not in out['path']) and ('}' not in out['path']), 'EXECSTART_PATH_ARGV')
    return {'path': out['path'], 'argv': args, 'ignore_errors': out['ignore_errors']}


OLD_EVENT=Path('/root/qf-r19-original-daemon-forward-r11-20261021-r1')
OLD_PUBLIC=ROOT/'04_reports/r19-original-daemon-forward-r11-r1'
ADOPTION=PUBLIC/'Main-adopt-reviewed-running-Source.json'
OLD_BINDING_SHA='3473b839f872b52976b8ebaba9b19bf6cead5f9119ebaf51ac98061756083ec7'
OLD_RESULT_PIN=(1046,'f5336d8a997455b6e2b035a8ac0fa2a88e61702cb49cbe0418b15d248d69689a')
OLD_STATIC_BASELINE_SHA='7e343714b78c80271e604e849952bcba9f54d61308c7ea1f1049e5ae0fdd9b39'
OLD_PROCESS={'cmdline_sha256': '119dbf406ffc158ccf11fbb2d9001c1f5bf1f2192b14292f96172835f38d212a', 'exe_sha256': 'c0b74b270ea823c760917e64fbde1945e67ba739d97fa716a48a5b69e6505d62', 'pid': 2020156, 'start_ticks': 124801366, 'unit_exec_sha256': '897d9e8c748dfe580d92e4b88b84b83c1219488fa04006a018374680ef020bce'}
FIXED_RUN='11_packages/research_supply/run-source-341b36e4f95b64cd95fc8a971c63151d5b9cb221b9a4248526b47f2403b93ae7'
FIXED_PROFILE={'bytes':26442,'sha256':'1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6'}
FIXED_INDEX={'bytes':20684,'sha256':'4d20ac795311da601c793e70110b5ee72b6ab0ce48f3432316075c9dbf18d2c9'}
def json_ref(path,pin,size=None):
 raw,_=read(path,pin,size,cap=131072,mode=0o600);return json.loads(raw)
def same_static_unit(current,before):
 need(set(current)==set(before)==set(UNIT_KEYS),'STATIC_UNIT_FIELDSET')
 need(all(current[k]==before[k]for k in current if k not in RUNTIME_UNIT_FIELDS),'STATIC_UNIT_POLICY_CHANGED')
 need(current['ActiveState']=='active'and current['SubState']=='running'and current['NeedDaemonReload']=='no','STATIC_UNIT_NOT_READY')
def static_baseline(rows):
 result={}
 for name,row in rows.items():
  u=row['unit'];result[name]={k:v for k,v in u.items()if k not in RUNTIME_UNIT_FIELDS}
  if name!=UNIT:result[name]['ExecStart']=static_exec(u['ExecStart'])
 return result
def old_running_case():
 size,pin=OLD_RESULT_PIN;r=json_ref(OLD_EVENT/'RESULT.json',pin,size)
 need(r['status']=='SINGLE_SERVICE_STARTED_WAIT_REAL_HOOK_AND_CONSUMPTION_PROOF'and r['phase']=='SINGLE_RESTART_RETURNED'and r['new_process']==OLD_PROCESS and r['dropin_sha256']==DROPIN_SHA,'OLD_R11_RUNNING_RESULT_EXACT')
 b=json_ref(OLD_PUBLIC/'ADOPTION_BINDING.json',OLD_BINDING_SHA);binding_contract(b)
 need(r['binding_sha256']==OLD_BINDING_SHA and b['daemon']=={'bytes':191732,'sha256':'692ac6ef8134750b92f3ed01af73c2970f8557d84ee13985cc412c635154bf4c'}and b['owner']=={'bytes':445,'sha256':'cb83760abba1e13bc5d7b2263167a4e64b7886faf28913bc3bd1b3fb477b6762'},'OLD_RUNNING_SOURCE_OWNER_BINDING')
 pre=json_ref(OLD_EVENT/'PREIMAGE.json',None);restart=json_ref(OLD_EVENT/'RESTART_ATTEMPT.json',None)
 need(pre['binding_sha256']==OLD_BINDING_SHA and sha(canonical_json(static_baseline(pre['baseline'])))==OLD_STATIC_BASELINE_SHA and restart['action']=='restart'and restart['unit']==UNIT,'OLD_R11_STATIC_AND_RESTART_RECORD')
 current=dict(b,services=dict(b['services']));current['services'][UNIT]=dict(OLD_PROCESS)
 return current,pre['baseline']
def adoption_contract(d,b):
 fields={'schema','decided_by','observed_at','valid_until','old_binding_sha256','old_RESULT_sha256','old_dropin_sha256','old_daemon_sha256','old_owner_sha256','disposition','new_case','new_daemon_sha256','new_owner_sha256','new_profile_sha256','new_generation','new_revision','services'}
 need(type(d)is dict and set(d)==fields and d['schema']=='Main_R12_running_daemon_reviewed_Source_adoption_v1'and d['decided_by']=='Main /root','EXACT_RUNNING_ADOPTION_DECISION_REQUIRED')
 need(d['old_binding_sha256']==OLD_BINDING_SHA and d['old_RESULT_sha256']==OLD_RESULT_PIN[1]and d['old_dropin_sha256']==DROPIN_SHA and d['old_daemon_sha256']=='692ac6ef8134750b92f3ed01af73c2970f8557d84ee13985cc412c635154bf4c'and d['old_owner_sha256']=='cb83760abba1e13bc5d7b2263167a4e64b7886faf28913bc3bd1b3fb477b6762'and d['disposition']=='REPLACE_RUNNING_R11_SOURCE_AFTER_NAMEERROR_NOT_RESEARCH_SUCCESS'and d['new_case']=='r19-daemon-forward-r12'and type(d['new_generation'])is int and d['new_generation']==12 and d['new_revision']=='r19ft921k','FIXED_RUNNING_R11_ADOPTION_ONLY')
 need(b['run_base']==FIXED_RUN and b['profile']==FIXED_PROFILE and b['index']==FIXED_INDEX and d['new_daemon_sha256']==b['daemon']['sha256']and d['new_owner_sha256']==b['owner']['sha256']and d['new_profile_sha256']==FIXED_PROFILE['sha256'],'NEW_REVIEWED_TARGET_EXACT')
 start,end=timestamp(d['observed_at']),timestamp(d['valid_until']);need(0<(end-start).total_seconds()<=120 and start<=datetime.datetime.now(datetime.timezone.utc)<=end,'ADOPTION_NEW_WINDOW_EXPIRED_OR_FUTURE')
 need(type(d['services'])is dict and set(d['services'])=={UNIT,*OTHERS},'ADOPTION_FOUR_SERVICE_SET')
 for row in d['services'].values():need(type(row)is dict and set(row)==set(BASE_FIELDS)and all(type(row[k])is int and row[k]>0 for k in('pid','start_ticks'))and all(digest(row[k])for k in BASE_FIELDS[2:]),'ADOPTION_TYPED_SERVICES')
 return d
def check_running_adoption(b,pin,after_reload=False):
 need(digest(pin),'ADOPTION_DECISION_WHOLE_REQUIRED');d=json_ref(ADOPTION,pin);adoption_contract(d,b);old,baseline=old_running_case()
 for name in(UNIT,*OTHERS):
  u=unit(name);p,argv=process(u);same_static_unit(u,baseline[name]['unit'])
  need(all(p[k]==old['services'][name][k]for k in PROCESS_FIELDS),'OLD_PROCESS_IDENTITY_CHANGED')
  if after_reload:
   need(all(p[k]==d['services'][name][k]for k in PROCESS_FIELDS),'ADOPTION_PROCESS_CUT_CHANGED')
  else:need(p==d['services'][name]and p==b['services'][name],'ADOPTION_FRESH_CUT_CHANGED')
  if name==UNIT:
   expected=expected_argv(b)if after_reload else expected_argv(old)
   if not after_reload:
    need(len(expected)==17,'OLD_ARGV_SHAPE');expected[10]=str(OLD_PUBLIC/'daemon-owner.json');expected[14]=str(OLD_PUBLIC/'self_operating_daemon.py')
   need(static_exec(u['ExecStart'])=={'path':str(PYTHON),'argv':expected,'ignore_errors':'no'},'EXPECTED_DAEMON_STATIC_DEFINITION')
  else:need(static_exec(u['ExecStart'])==static_exec(baseline[name]['unit']['ExecStart']),'PRESERVED_ORIGINAL_STATIC_EXEC_CHANGED')
 return d

def remaining_restart_last_guard(b,pin):
 check_running_adoption(b,pin,after_reload=True)
 # The full protected decision and both clocks are rechecked after all service reads.
 d=json_ref(ADOPTION,pin);adoption_contract(d,b);in_window(b)
 need(not os.path.lexists(EVENT/'RESTART_ATTEMPT.json'),'NEW_CASE_RESTART_ALREADY_ATTEMPTED')
def root_budget():
 need(os.geteuid()==0,'ROOT_REQUIRED');import resource
 memory={}
 for line in Path('/proc/meminfo').read_text().splitlines():
  key,value=line.split(':',1)
  if key in{'MemTotal','MemAvailable'}:memory[key]=int(value.split()[0])*1024
 need((memory['MemAvailable']-928*1024**2)*4>=memory['MemTotal'],'FULL_TREE_928MiB_HEADROOM25_REQUIRED')
 resource.setrlimit(resource.RLIMIT_AS,(672*1024**2,672*1024**2));resource.setrlimit(resource.RLIMIT_CPU,(60,60))
 if hasattr(os,'sched_getaffinity'):os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--operation',choices=('preflight','apply','status'),default='preflight');parser.add_argument('--binding-sha256',default=None);parser.add_argument('--adoption-decision-sha256',default=None);args=parser.parse_args();root_budget()
 need(os.geteuid()==0 and sys.flags.isolated and sys.flags.no_site and sys.flags.ignore_environment and sys.dont_write_bytecode,'ROOT_ISOLATED_OPERATOR_REQUIRED')
 if args.operation=='status':value=operate('status',None,None,None)
 else:
  b,pin=read_binding(args.binding_sha256);value=operate(args.operation,b,pin,args.adoption_decision_sha256)
 print(json.dumps(value,sort_keys=True,allow_nan=False));return 0
if __name__=='__main__':raise SystemExit(main())
