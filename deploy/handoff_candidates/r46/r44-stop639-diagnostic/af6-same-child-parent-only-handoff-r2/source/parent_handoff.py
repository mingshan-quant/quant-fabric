"""One fixed AF6 parent handoff. No child command, DB writer or cold refresh.
Import is inert; MAIN_SEAL=None rejects before any Root operation.
"""
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json,os,stat,subprocess,time

MAIN_SEAL=None
NEW_HEAD='184a726b72d5c19c281a5752d5112e5a9f84c5b8'
NEW_A={'bytes':67278,'sha256':'b80fc02b7d405fe632f9938e600afa86aa556f2627ea919deaf25e7e6d65b1d1'}
CHILD_PID,CHILD_BIRTH=3209920,173023173
PARENT_PID,PARENT_BIRTH=3210301,173030584
LOADED={'bytes':2428,'sha256':'1aa15d57a6672af8e3cc6ae83ee0c1816ee5ac3d841955c457873bbed6295dba'}
CONFIG={'bytes':3523,'sha256':'3aa60d5982dedd92d0d1747ddca711f3bb8eefdb4fa5b833abc3eac1264fdc32'}
OLD_HEAD='592e7b8497180de0d237bbecf38522992dafbe5c'
OLD_MANIFEST={'bytes':25286,'sha256':'a8876868ba9e8abe991d68309caf23d42f321166dc54f781df0e3c643f3041e5'}
OLD_CUSTODY={'bytes':1015,'sha256':'12ef4f4fa5c0adbf15ce9d6ebd4a0448fa3f31b4f301a5121a1c678821c81ca7'}
OLD_WRAPPER=Path('/opt/quant-fabric/10_scripts/r44_af6_exec62_fixed_controller_parent_once.py')
OLD_WRAPPER_PIN={'bytes':1721,'sha256':'079d747e58a82aec9b0b3ccbae5053d6048c03d41baa9e64de048ff08f061048'}
OLD_INTENT={'bytes':3038,'sha256':'eadcb5d5624fbb385e56308f356cc5a1c65c2e4a7cfc72da8ef7fe7187571499'}
FRAGMENT=Path('/run/systemd/transient/qf-native-supervisor.service')
FRAGMENT_PIN={'bytes':1456,'sha256':'c49e3ef7805082c0145d635a6612f6dc0ffb3908c49244dcdcb5cc40d346d045'}
WRAPPER=Path('/opt/quant-fabric/10_scripts/r44_af6_exec62_controller184_parent_once.py')
WORK_NAME='R44_AF6_SAME_CHILD_PARENT184_HANDOFF_ONCE'
ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}

def need(ok,reason):
 if not ok:raise ValueError(reason)

def once(b):
 """Single bounded state machine. A partial or unknown result is query-only."""
 with b.lock():
  need(not b.exists(),'EXISTING_HANDOFF_QUERY_ONLY')
  first=b.before()
  b.prepare_wrapper()
  b.intent(first)
  try:
   b.before_stop(first)
   b.stop_once()
   b.wait_absent()
   final=b.after_stop(first)
   b.start_intent(final)
   b.before_start(final)
   b.start_once()
   return b.submitted(final)
  except Exception as exc:
   b.failure(type(exc).__name__)
   raise

class RootBackend:
 def __init__(self,P,M,x,sdk):
  self.P,self.M,self.x,self.sdk=P,M,x,sdk;self.work=P.E/WORK_NAME
  self.stopped=self.started=False
 def lock(self):return self.P.locked()
 def exists(self):return os.path.lexists(self.work)
 def write(self,name,value):self.P.exclusive(self.work/name,self.P.encoded(value));self.M.syncdir(self.work)
 def child(self,*,history):
  P,M,x=self.P,self.M,self.x
  row,r=P.record_row(x,('RUNNING','UNVERIFIED'))
  raw=P.read(P.CONFIG,expected=CONFIG);cfg=P.parse(raw)
  need(cfg['selected_package_sha256']==P.PACKAGE and cfg['limits']['release_root']==str(P.RELEASE)
   and cfg['limits']['memory_bytes']==768*1024**2 and cfg['limits']['cpu_millis']==500
   and cfg['limits']['pids']==64 and cfg['limits']['uid']==65532,'EXACT_EXECUTION62_LIMITS')
  native=x.N.NativeSupervisor(P.consumer(x),x.N.NativeLimits(**cfg['limits']),runner=x.P._native_read_command)
  plan=native.plan(r);ref=P.reference(x,r)
  with x.P.readonly_db(P.DB,0)as c:
   def authority(conn,record):
    need(record==r,'EXACT_AF6_RUNTIME_RECORD')
    x.C.Consumer._check_prepared(SimpleNamespace(directory=P.BASE,db=P.DB),record)
    if history:x.A._isolated_history_guard(P.consumer(x),record,conn,ref,stage='view',uid=65532)
    return record
   def inventory(members):
    if history:need(set(members)==x.A._isolated_kernel(ref,r,'view',65532),'EXACT_CHILD_INVENTORY')
    else:self.pre_inventory(members)
   proxy=SimpleNamespace(warm=False,record=r,authority=authority,doc={'effective_source_commit':P.HEAD},
    d={'native_config':CONFIG,'target':{'plan_sha256':plan['plan_sha256']}},N=x.N,clock=P.now,inventory_processes=inventory)
   runtime=x.P.RootProvider.target_runtime(proxy,c,'view')
  identity=runtime['identity']
  need((identity['pid'],identity['birth'])==(CHILD_PID,CHILD_BIRTH)
   and identity['loaded_sha256']==LOADED['sha256'],'SAME_ORIGINAL_CHILD_ONLY')
  P.read(P.BASE/P.PACKAGE/'state/loaded_runtime.json',50000,owner=65532,expected=LOADED)
  need(x.P._proc_read(Path('/proc')/str(CHILD_PID)/'cmdline').rstrip(b'\0').split(b'\0')==[v.encode()for v in plan['bwrap_argv']],
   'FULL_ORIGINAL_CHILD_BWRAP_ARGV')
  gate=P.parse(P.read(P.BASE/P.PACKAGE/'control/entry_gate.json'))
  hb=P.parse(P.read(P.BASE/P.PACKAGE/'state/guardian_heartbeat.json',50000,owner=65532))
  need(all(gate.get(k)==r[k]for k in('run_id','package_sha256'))and gate.get('new_entries_allowed')is False
   and hb.get('new_entries_allowed')is False and hb.get('run_id')==P.RUN
   and 0<=(P.now()-P.utc(hb['at'])).total_seconds()<=30,'CURRENT_CLOSED_CHILD_REQUIRED')
  native._firewall();native._quota(P.BASE/P.PACKAGE/'state')
  native._verify_unit(native._inspect(plan['unit']),plan)
  need(x.P._birth(CHILD_PID)==CHILD_BIRTH,'CHILD_CHANGED_AT_TAIL')
  self.native=native;self.record=r;self.plan=plan
  return {'identity':identity,'record':P.pin(x.K.canonical(r)),'config':P.pin(raw),
   'gate':gate,'heartbeat':hb,'cold_proof_unchanged':P.pin(x.K.canonical(cfg['preflight']))}
 def pre_inventory(self,members):
  """Before stop only, recognize the one fixed old parent; no history waiver."""
  x=self.x;members=set(members);seen=set()
  paths=[p for p in Path('/proc').iterdir()if p.name.isdigit()];need(len(paths)<=8192,'PROCESS_BOUND')
  for p in paths:
   try:cmd=x.P._proc_read(p/'cmdline');status=x.P._proc_read(p/'status').decode()
   except FileNotFoundError:continue
   uid=next((r.split()[1:]for r in status.splitlines()if r.startswith('Uid:')),None)
   need(uid is not None and len(uid)==4,'PROCESS_UID_UNKNOWN')
   if '65532'in uid:
    need(uid==['65532']*4 and int(p.name)in members,'EXTRA_UID_WRITER');seen.add(int(p.name))
   if b'executor.freqtrade_native_supervisor'in cmd:
    need(int(p.name)in members or int(p.name)in(PARENT_PID,os.getpid()),'EXTRA_SUPERVISOR')
  need(seen==members and x.P._birth(PARENT_PID)==PARENT_BIRTH,'EXACT_PRESTOP_INVENTORY')
 def parent(self):
  P,x=self.P,self.x;u=x.P._unit(P.PARENT)
  need(u.get('LoadState')=='loaded'and u.get('ActiveState')=='active'and u.get('SubState')=='running'
   and u.get('MainPID')==str(PARENT_PID)and u.get('ControlPID')=='0'and x.P._birth(PARENT_PID)==PARENT_BIRTH,
   'EXACT_OLD_PARENT_IDENTITY')
  # Acquire only the original singleton; extra members are never authorized.
  deadline=time.monotonic()+3.0
  while True:
   need(time.monotonic()<deadline,'EXACT_PARENT_ONLY_DEADLINE')
   need(x.P._birth(PARENT_PID)==PARENT_BIRTH,'OLD_PARENT_BIRTH_DURING_ACQUISITION')
   members=x.P._cgroup_members(P.PARENT)
   need(x.P._birth(PARENT_PID)==PARENT_BIRTH,'OLD_PARENT_BIRTH_DURING_ACQUISITION')
   need(type(members)is set and all(type(pid)is int and pid>0 for pid in members)
    and PARENT_PID in members,'EXACT_PARENT_ONLY_ABNORMAL')
   remaining=deadline-time.monotonic()
   need(remaining>0,'EXACT_PARENT_ONLY_DEADLINE')
   if members=={PARENT_PID}:break
   time.sleep(min(.05,remaining))
  expected={'MemoryMax':'134217728','MemoryLimit':'134217728','MemorySwapMax':'0','TasksMax':'32',
   'NoNewPrivileges':'yes','Restart':'no','Transient':'yes','DropInPaths':'','FragmentPath':str(FRAGMENT)}
  need(all(u.get(k)==v for k,v in expected.items()),'ORIGINAL_PARENT_PROPERTIES')
  P.read(FRAGMENT,expected=FRAGMENT_PIN);P.read(OLD_WRAPPER,expected=OLD_WRAPPER_PIN)
  cmd=x.P._proc_read(Path('/proc')/str(PARENT_PID)/'cmdline').rstrip(b'\0').split(b'\0')
  need(cmd==[self.M.PYTHON.encode(),b'-B',b'-m',b'executor.freqtrade_native_supervisor',b'--supervise-fixed'],'OLD_PARENT_ARGV')
  env=x.P._proc_read(Path('/proc')/str(PARENT_PID)/'environ').rstrip(b'\0').split(b'\0')
  expected_env={b'PATH=/usr/bin:/bin',b'LANG=C.UTF-8',b'PYTHONDONTWRITEBYTECODE=1',('PYTHONPATH='+str(P.R/'06_services/research-executor-v1/releases'/OLD_HEAD)).encode()}
  need(set(env)==expected_env,'OLD_PARENT_SOURCE_ENVIRONMENT')
  parent=x.N.NativeSupervisor(P.consumer(x),replace(self.native.limits,memory_bytes=128*1024**2,cpu_millis=250,pids=32),runner=x.P._native_read_command)
  parent._cgroup(PARENT_PID,'/system.slice/'+P.PARENT)
  need(x.P._birth(PARENT_PID)==PARENT_BIRTH,'OLD_PARENT_BIRTH_TAIL')
  return {'pid':PARENT_PID,'birth':PARENT_BIRTH,'unit':u,'fragment':FRAGMENT_PIN,'wrapper':OLD_WRAPPER_PIN}
 def ledgers(self):
  P,x=self.P,self.x;result={}
  for name,path,uid in [('root',P.DB,0)]+[(n,P.BASE/P.PACKAGE/'state'/n,65532)for n in('trades.dryrun.sqlite','entry_attempts.sqlite3')]:
   with x.P.readonly_db(path,uid)as c:value=x.P.dump_connection(c)
   result[name]=P.pin(x.P.post_bytes(value))
  return result
 def before(self):
  P,M,x=self.P,self.M,self.x;started=time.monotonic();at=P.now()
  P.guard(P.identity,reserve_image=False);P.sources(x);M.sdk(P,self.sdk)
  P._release_files(P.R/'06_services/research-executor-v1/releases'/OLD_HEAD,OLD_MANIFEST,OLD_CUSTODY)
  child=self.child(history=False);parent=self.parent();ledgers=self.ledgers()
  old=P.parse(P.read(P.ADOPTION/'PARENT.intent.json',expected=OLD_INTENT));argv=old['argv']
  expected=M.parent_argv(P);cut=expected.index('--')
  expected=expected[:cut+1]+['/usr/bin/env','-i','PATH=/usr/bin:/bin','LANG=C.UTF-8','PYTHONDONTWRITEBYTECODE=1',M.PYTHON,'-I','-B',str(OLD_WRAPPER)]
  need(argv==expected,'ORIGINAL749_PARENT_ARGV')
  self.argv=argv[:-1]+[str(WRAPPER)];self.wrapper=M.wrapper_bytes(P)
  need(self.ledgers()==ledgers,'BEFORE_LEDGER_CHANGED');M.tail(P,started,at)
  self.started_at,self.clock_at=started,at
  return {'child':child,'parent':parent,'ledgers':ledgers,'source':P.source_identity(),'old_intent':OLD_INTENT,'new_argv':self.argv}
 def prepare_wrapper(self):
  P=self.P;P.protected_directory(WRAPPER.parent)
  if os.path.lexists(WRAPPER):need(P.read(WRAPPER)==self.wrapper,'NEW_FIXED_WRAPPER_CHANGED')
  else:P.exclusive(WRAPPER,self.wrapper,0o500);self.M.syncdir(WRAPPER.parent)
 def intent(self,first):
  self.work.mkdir(mode=0o700);self.M.syncdir(self.work.parent)
  self.write('HANDOFF.intent.json',{'kind':'EXACT_OLD_PARENT_ONLY_ONE_ATTEMPT','at':self.P.stamp(),'before':first,'child_actuator':False,'LIVE':False})
 def before_stop(self,first):
  self.parent();current=self.child(history=False)
  need(current['identity']==first['child']['identity']and self.ledgers()==first['ledgers'],'PRESTOP_CHILD_OR_LEDGER_CHANGED')
  self.parent();self.native._verify_unit(self.native._inspect(self.plan['unit']),self.plan)
  need(self.x.P._birth(CHILD_PID)==CHILD_BIRTH,'CHILD_CHANGED_BEFORE_STOP')
  self.M.tail(self.P,self.started_at,self.clock_at)
 def stop_once(self):
  need(not self.stopped,'STOP_ALREADY_SENT_QUERY_ONLY');self.stopped=True
  q=subprocess.run(['/usr/bin/systemctl','stop',self.P.PARENT],capture_output=True,timeout=10,env=ENV,close_fds=True)
  self.write('STOP.returned.json',{'returncode':q.returncode,'stdout':self.P.pin(q.stdout),'stderr':self.P.pin(q.stderr)})
  need(q.returncode==0,'STOP_UNKNOWN_QUERY_ONLY')
 def absent(self):
  u=self.x.P._unit(self.P.PARENT)
  need(u.get('LoadState')=='not-found'and u.get('MainPID')=='0'and u.get('ControlPID')=='0'
   and not self.x.P._cgroup_members(self.P.PARENT),'PARENT_NOT_GONE_QUERY_ONLY')
  try:need(self.x.P._birth(PARENT_PID)!=PARENT_BIRTH,'OLD_PARENT_STILL_ALIVE')
  except FileNotFoundError:pass
 def wait_absent(self):
  # Read acquisition only; stop is never reissued. Unknown status remains refusal.
  deadline=time.monotonic()+5
  while True:
   try:self.absent();return
   except ValueError as exc:
    if str(exc)not in('PARENT_NOT_GONE_QUERY_ONLY','OLD_PARENT_STILL_ALIVE'):raise
    need(time.monotonic()<deadline,'PARENT_EXIT_DEADLINE_QUERY_ONLY')
    need(self.x.P._birth(CHILD_PID)==CHILD_BIRTH,'CHILD_CHANGED_WHILE_PARENT_EXITS')
    time.sleep(.1)
 def after_stop(self,first):
  P,M,x=self.P,self.M,self.x;started=time.monotonic();at=P.now()
  P.sources(x);M.sdk(P,self.sdk);self.absent();child=self.child(history=True)
  need(child['identity']==first['child']['identity'],'CHILD_CHANGED_AFTER_STOP')
  ledgers=self.ledgers();need(ledgers==first['ledgers'],'FULL_ROOT_OR_TARGET_LEDGER_CHANGED')
  health=P.healthy(x);fresh=P.guard(P.identity,reserve_image=False)
  need(fresh['RAM']['MemAvailable']-134217728>=fresh['RAM']['MemTotal']//4,'PARENT_RESERVE25')
  self.absent();M.tail(P,started,at);self.started_at,self.clock_at=started,at
  return {'child':child,'ledgers':ledgers,'health':health,'source':P.source_identity(),'new_wrapper':P.pin(self.wrapper)}
 def start_intent(self,final):self.write('PARENT_START.intent.json',{'at':self.P.stamp(),'argv':self.argv,'after_stop':final,'RUNNING_claimed':False})
 def before_start(self,final):
  P=self.P;self.absent();P.sources(self.x)
  need(P.read(WRAPPER)==self.wrapper and P.pin(P.read(P.CONFIG))==CONFIG,'FINAL_SOURCE_OR_CONFIG_CHANGED')
  current=self.child(history=True)
  need(current['identity']==final['child']['identity']and self.ledgers()==final['ledgers']and P.healthy(self.x)==final['health'],'FINAL_FULL_GUARDS_CHANGED')
  self.absent();self.native._verify_unit(self.native._inspect(self.plan['unit']),self.plan)
  need(self.x.P._birth(CHILD_PID)==CHILD_BIRTH,'CHILD_CHANGED_BEFORE_PARENT_START')
  self.M.tail(P,self.started_at,self.clock_at)
 def start_once(self):
  need(self.stopped and not self.started,'PARENT_START_ONCE_ONLY');self.started=True
  q=subprocess.run(self.argv,capture_output=True,timeout=20,env=ENV,close_fds=True)
  self.write('START.returned.json',{'returncode':q.returncode,'stdout':self.P.pin(q.stdout),'stderr':self.P.pin(q.stderr)})
  need(q.returncode==0,'START_UNKNOWN_QUERY_ONLY')
 def submitted(self,final):
  out={'kind':'PARENT_SUBMITTED_NOT_HEALTH_OR_RUNNING','at':self.P.stamp(),'same_child_before_submit':final['child']['identity'],
   'source':self.P.source_identity(),'child_actuator':False,'cold_proof_refreshed':False,'DB_writes':False,'LIVE':False}
  self.write('SUBMITTED.json',out);return out
 def failure(self,kind):
  self.write('FAILURE.json',{'at':self.P.stamp(),'exception_type':kind,'stop_submitted':self.stopped,'start_submitted':self.started,'disposition':'QUERY_ONLY_NO_RETRY','RUNNING_claimed':False})

def run(P,M,x,sdk):
 need(type(MAIN_SEAL)is dict and MAIN_SEAL.get('action')=='EXACT_AF6_PARENT_HANDOFF_ONCE','DEFAULT_OFF_MAIN_SEAL_REQUIRED')
 need(P.CONTROLLER_HEAD==NEW_HEAD and P.CONTROLLER_ACCOUNT_ROOT_PIN==NEW_A,'FIXED_NEW_CONTROLLER_REQUIRED')
 need(MAIN_SEAL.get('source_identity')==P.source_identity(),'ACTUAL_NEW_CONTROLLER_CUSTODY_REQUIRED')
 return once(RootBackend(P,M,x,sdk))
