"""Finite R11 operator tests. Real tempFS CAS/OEXCL/fsync; Root metadata, systemd,
IMDS, health, old private records and Source qualification are explicit fixtures.
Public old unit examples/old binding are actual local Root readbacks. No Root IO.
"""
from pathlib import Path,PosixPath
import ast,copy,datetime,hashlib,json,os,stat,sys,tempfile,types,unittest
D=Path(__file__).resolve().parents[1];R=D
SOURCE=D/'tools/root_ops/original_daemon/Root_R11_forward_unstarted_candidate.Source.py'
OLD_BINDING=D/'tests/source_fixtures/owned_v2/R11/historical-public-binding.original.json'
OLD_PREFLIGHT=D/'tests/source_fixtures/owned_v2/R11/historical-unit-input.fixture.json'
def load():
 m=types.ModuleType('r11_operator');m.__file__=str(SOURCE);raw=SOURCE.read_bytes();exec(compile(raw,str(SOURCE),'exec',dont_inherit=True),m.__dict__);return m
class RootStat:
 def __init__(self,s,directory=False):
  for k in ('st_dev','st_ino','st_mode','st_uid','st_gid','st_nlink','st_size','st_mtime_ns','st_ctime_ns'):setattr(self,k,getattr(s,k))
  self.st_uid=self.st_gid=0
  if directory:self.st_mode&=~0o022
class FPath(PosixPath):
 def lstat(self):
  s=super().lstat();return RootStat(s,stat.S_ISDIR(s.st_mode))
class FOS:
 def __getattr__(self,k):return getattr(os,k)
 def fstat(self,fd):return RootStat(os.fstat(fd))
 def fchown(self,fd,u,g):assert(u,g)==(0,0)
 def geteuid(self):return 0
class Fixture:
 def __init__(self):
  self.temp=tempfile.TemporaryDirectory(prefix='r11-finite-tempFS-');m=self.m=load();m.Path=FPath;m.os=FOS();self.root=FPath(self.temp.name).resolve();m.ROOT=self.root/'qf';m.ROOT.mkdir()
  m.PUBLIC=m.ROOT/'04_reports/r11';m.PUBLIC.mkdir(parents=True);m.OLD_PUBLIC=m.ROOT/'04_reports/old';m.OLD_PUBLIC.mkdir()
  m.EVENT=self.root/'new-event';m.OLD_EVENT=self.root/'old-event';m.OLD_EVENT.mkdir(mode=0o700)
  m.ENTRY=m.PUBLIC/'self_operating_daemon.py';m.OWNER=m.PUBLIC/'daemon-owner.json';m.BINDING=m.PUBLIC/'ADOPTION_BINDING.json';m.SUPERSEDE=m.PUBLIC/'Main-supersede-unstarted-candidate.json'
  m.DROPIN=self.root/'etc/consumer-migration.conf';m.DROPIN.parent.mkdir();m.FRAGMENT=self.root/'etc/daemon.service';m.FRAGMENT.write_bytes(b'fixture fragment')
  old=json.loads(OLD_BINDING.read_bytes());baseline=copy.deepcopy(json.loads(OLD_PREFLIGHT.read_bytes())['baseline'])
  # Actual public unit/process examples, fixture filesystem locations only.
  baseline[m.UNIT]['unit'].update(FragmentPath=str(m.FRAGMENT),DropInPaths=str(m.DROPIN),WorkingDirectory=str(m.ROOT))
  self.old=old;self.baseline=baseline;self.units={n:copy.deepcopy(r['unit'])for n,r in baseline.items()};self.procs={n:(copy.deepcopy(r['process']),list(r['argv']))for n,r in baseline.items()}
  oldargv=m.expected_argv(old);oldargv[10]=str(m.OLD_PUBLIC/'daemon-owner.json');oldargv[14]=str(m.OLD_PUBLIC/'self_operating_daemon.py')
  self.units[m.UNIT]['ExecStart']=self.exec(oldargv)
  for n in self.units:self.procs[n][0]['unit_exec_sha256']=m.sha(self.units[n]['ExecStart'].encode())
  instant=m.datetime.datetime.now(m.datetime.timezone.utc)
  self.b=copy.deepcopy(old);self.b.update(observed_at=(instant-m.datetime.timedelta(seconds=1)).isoformat().replace('+00:00','Z'),valid_until=(instant+m.datetime.timedelta(seconds=110)).isoformat().replace('+00:00','Z'),run_base=m.FIXED_RUN,profile=copy.deepcopy(m.FIXED_PROFILE),index=copy.deepcopy(m.FIXED_INDEX),daemon={'bytes':10,'sha256':'a'*64},owner={'bytes':10,'sha256':'b'*64},services={n:copy.deepcopy(p[0])for n,p in self.procs.items()})
  self.decision={'schema':'Main_R11_supersede_unstarted_daemon_candidate_v1','decided_by':'Main /root','observed_at':self.b['observed_at'],'valid_until':self.b['valid_until'],'old_binding_sha256':m.OLD_BINDING_SHA,'old_RESULT_sha256':m.OLD_RECORD_PINS['RESULT.json'][1],'old_INTENT_sha256':m.OLD_RECORD_PINS['INTENT.json'][1],'old_dropin_sha256':m.DROPIN_SHA,'old_restart_not_attempted':True,'disposition':'SUPERSEDE_UNSTARTED_CANDIDATE_NOT_ACTIVATION_SUCCESS','new_case':'r19-daemon-forward-r11','new_daemon_sha256':'a'*64,'new_owner_sha256':'b'*64,'new_profile_sha256':m.FIXED_PROFILE['sha256'],'new_generation':11,'new_revision':'r19ft921j','services':copy.deepcopy(self.b['services'])}
  # Synthetic private journal with same schema. Production pins unchanged in Source.
  oldraw=m.enc(old);self.put(m.OLD_PUBLIC/'ADOPTION_BINDING.json',oldraw);m.OLD_BINDING_SHA=m.sha(oldraw)
  data={'RESULT.json':{'status':'HOLD_RECONCILE_THIS_ATTEMPT_NO_RETRY_NO_ROLLBACK','phase':'DAEMON_RELOAD_RETURNED','error_code':'PRESERVED_SERVICE_CHANGED'},'INTENT.json':{'binding_sha256':m.OLD_BINDING_SHA,'replay_allowed':False},'PREIMAGE.json':{'binding_sha256':m.OLD_BINDING_SHA,'baseline':baseline},'CAS.json':{'new_sha256':m.DROPIN_SHA},'RELOAD_ATTEMPT.json':{'action':'daemon-reload'}}
  for n,v in data.items():self.put(m.OLD_EVENT/n,m.enc(v))
  m.OLD_RECORD_PINS={n:((m.OLD_EVENT/n).stat().st_size,m.sha((m.OLD_EVENT/n).read_bytes()))for n in data}
  self.decision.update(old_binding_sha256=m.OLD_BINDING_SHA,old_RESULT_sha256=m.OLD_RECORD_PINS['RESULT.json'][1],old_INTENT_sha256=m.OLD_RECORD_PINS['INTENT.json'][1])
  self.write_decision();m.DROPIN.write_bytes(b'x'*877);m.DROPIN_SHA=m.sha(m.DROPIN.read_bytes());self.decision['old_dropin_sha256']=m.DROPIN_SHA
  # Update synthetic CAS to fixture preimage and repin before invoking actual gates.
  self.put(m.OLD_EVENT/'CAS.json',m.enc({'new_sha256':m.DROPIN_SHA}));m.OLD_RECORD_PINS['CAS.json']=((m.OLD_EVENT/'CAS.json').stat().st_size,m.sha((m.OLD_EVENT/'CAS.json').read_bytes()));self.write_decision()
  self.actions=[];m.unit=lambda n:copy.deepcopy(self.units[n]);m.process=lambda u:copy.deepcopy(self.procs[next(n for n in self.units if self.units[n]['MainPID']==u['MainPID'])])
  m.host_identity=lambda:{'fixture':'IMDS'};m.health=lambda:[{'fixture':'TLS'}];m.qualified_sources=lambda b:{'fixture':'Source qualification separately unchanged'}
  actualread=m.read
  def read(p,pin=None,size=None,cap=m.MAX_SOURCE,mode=None):
   if p==m.FRAGMENT:return b'fixture fragment',m.shape(p.lstat())
   return actualread(p,pin,size,cap,mode)
  m.read=read
  def action(a):
   self.actions.append(list(a))
   if a==['daemon-reload']:
    self.units[m.UNIT]['ExecStart']=self.exec(m.expected_argv(self.b))
    # Legal runtime ExecStart changes on preserved service without process changes.
    for n in m.OTHERS:self.units[n]['ExecStart']=self.units[n]['ExecStart'].replace('start_time=[','start_time=[reloaded ')
    for n in self.units:self.procs[n][0]['unit_exec_sha256']=m.sha(self.units[n]['ExecStart'].encode())
   elif a==['restart',m.UNIT]:
    self.units[m.UNIT]['MainPID']='99999';self.procs[m.UNIT]=(dict(self.procs[m.UNIT][0],pid=99999,start_ticks=999999,cmdline_sha256=m.sha(b'new j daemon')),m.expected_argv(self.b))
   else:raise AssertionError(a)
  m.run_action=action
 def exec(self,argv):return '{ path='+str(self.m.PYTHON)+' ; argv[]='+self.m.shlex.join(argv)+' ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }'
 def put(self,p,b):p.write_bytes(b);p.chmod(0o600)
 def write_decision(self):self.put(self.m.SUPERSEDE,self.m.enc(self.decision));self.pin=self.m.sha(self.m.SUPERSEDE.read_bytes())
 def close(self):self.temp.cleanup()
class Tests(unittest.TestCase):
 def setUp(self):self.f=Fixture();self.m=self.f.m;self.b=self.f.b
 def tearDown(self):self.f.close()
 def reject(self,fn,code):
  with self.assertRaisesRegex(RuntimeError,code):fn()
 def test_actual_old_binding_pin_and_public_units(self):
  m=load();self.assertEqual(m.sha(OLD_BINDING.read_bytes()),m.OLD_BINDING_SHA)
  for x in json.loads(OLD_PREFLIGHT.read_bytes())['baseline'].values():self.assertEqual(m.static_exec(x['unit']['ExecStart'])['ignore_errors'],'no')
 def test_default_missing_main_ref(self):self.reject(lambda:self.m.check_supersession(self.b,None),'SUPERSEDE_DECISION_WHOLE_REQUIRED');self.assertFalse(self.m.EVENT.exists())
 def test_template_not_authority(self):self.reject(lambda:self.m.supersede_contract({},self.b),'EXACT_SUPERSEDE_DECISION')
 def test_typed_generation_and_true(self):
  for k,v in [('new_generation',True),('new_generation',11.0),('old_restart_not_attempted',1),('new_revision','r19ft921i')]:
   d=copy.deepcopy(self.f.decision);d[k]=v;self.reject(lambda:self.m.supersede_contract(d,self.b),'FIXED_UNSTARTED')
 def test_expired_future_and_excess_window(self):
  for a,b in [('2026-01-01T00:00:00Z','2026-01-01T00:01:00Z'),('2099-01-01T00:00:00Z','2099-01-01T00:01:00Z'),('2026-01-01T00:00:00Z','2026-01-01T00:02:01Z')]:
   d=copy.deepcopy(self.f.decision);d.update(observed_at=a,valid_until=b);self.reject(lambda:self.m.supersede_contract(d,self.b),'SUPERSEDE_NEW_WINDOW')
 def test_static_runtime_fields_may_change(self):
  v=json.loads(OLD_PREFLIGHT.read_bytes())['baseline'][self.m.OTHERS[0]]['unit']['ExecStart'];self.assertEqual(self.m.static_exec(v),self.m.static_exec(v.replace('pid=2013296','pid=0').replace('status=0/0','status=2/2')))
 def test_static_unknown_duplicate_multi_path_ignore_refused(self):
  v=self.f.exec([str(self.m.PYTHON),'-B'])
  for w in [v.replace(' ; pid=0',' ; unknown=0'),v.replace(' ; pid=0',' ; path=/opt/evil'),v+' '+v,v.replace('ignore_errors=no','ignore_errors=yes'),v.replace('path=/opt/','path=/tmp/'),v.replace('pid=0','pid={ evil }')]:
   with self.assertRaises(RuntimeError):self.m.static_exec(w)
 def test_each_process_identity_field_refuses(self):
  for n in (self.m.UNIT,*self.m.OTHERS):
   for k in self.m.PROCESS_FIELDS:
    old=self.f.procs[n][0][k];self.f.procs[n][0][k]=old+1 if type(old)is int else 'f'*64
    self.reject(lambda:self.m.check_supersession(self.b,self.f.pin),'OLD_PROCESS_IDENTITY_CHANGED');self.f.procs[n][0][k]=old
 def test_every_static_unit_policy_change_refuses(self):
  for n in(self.m.UNIT,*self.m.OTHERS):
   for k in set(self.m.UNIT_KEYS)-self.m.RUNTIME_UNIT_FIELDS:
    old=self.f.units[n][k];self.f.units[n][k]=old+'x';self.reject(lambda:self.m.check_supersession(self.b,self.f.pin),'STATIC_UNIT_POLICY_CHANGED');self.f.units[n][k]=old
 def test_other_exec_static_argv_change_refuses(self):
  n=self.m.OTHERS[0];self.f.units[n]['ExecStart']=self.f.units[n]['ExecStart'].replace('run-tls.sh ; ignore','run-tls.sh --evil ; ignore');self.f.procs[n][0]['unit_exec_sha256']=self.m.sha(self.f.units[n]['ExecStart'].encode());self.b['services'][n]['unit_exec_sha256']=self.f.procs[n][0]['unit_exec_sha256'];self.f.decision['services']=copy.deepcopy(self.b['services']);self.f.write_decision()
  self.reject(lambda:self.m.check_supersession(self.b,self.f.pin),'PRESERVED_ORIGINAL_STATIC_EXEC_CHANGED')
 def test_old_restart_present_refuses(self):self.f.put(self.m.OLD_EVENT/'RESTART_ATTEMPT.json',b'{}');self.reject(lambda:self.m.check_supersession(self.b,self.f.pin),'OLD_RESTART_ALREADY_ATTEMPTED')
 def test_old_private_record_modified_refuses(self):self.f.put(self.m.OLD_EVENT/'CAS.json',b'{}');self.reject(lambda:self.m.old_unstarted_case(),'FILE_LENGTH|WHOLE_PIN')
 def test_preflight_has_no_mutation(self):
  before=self.m.DROPIN.read_bytes();v=self.m.operate('preflight',self.b,'a'*64,self.f.pin);self.assertIn('NO_MUTATION',v['status']);self.assertEqual(self.f.actions,[]);self.assertFalse(self.m.EVENT.exists());self.assertEqual(before,self.m.DROPIN.read_bytes())
 def test_one_CAS_reload_restart_old_records_unchanged_and_repeat_noop(self):
  old={p.name:p.read_bytes()for p in self.m.OLD_EVENT.iterdir()};v=self.m.operate('apply',self.b,'a'*64,self.f.pin)
  self.assertEqual(v['status'],'SINGLE_SERVICE_STARTED_WAIT_REAL_HOOK_AND_CONSUMPTION_PROOF');self.assertEqual(self.f.actions,[['daemon-reload'],['restart',self.m.UNIT]]);self.assertFalse(v['loaded_business_and_research_acceptance']);self.assertEqual(old,{p.name:p.read_bytes()for p in self.m.OLD_EVENT.iterdir()})
  self.assertEqual(self.m.operate('apply',None,None,None)['status'],'ATTEMPT_FINAL_NO_REPLAY');self.assertEqual(len(self.f.actions),2)
 def test_incomplete_case_status_first_no_replay(self):
  self.m.EVENT.mkdir(mode=0o700);self.assertEqual(self.m.operate('apply',None,None,None)['status'],'HOLD_INCOMPLETE_ATTEMPT_DO_NOT_REPLAY');self.assertEqual(self.f.actions,[])
 def test_reload_error_never_restarts_no_rollback(self):
  def fail(a):self.f.actions.append(a);raise RuntimeError('SECRET_DO_NOT_PRINT')
  self.m.run_action=fail;v=self.m.operate('apply',self.b,'a'*64,self.f.pin);self.assertIn('HOLD_',v['status']);self.assertEqual(v['error_code'],'UNMAPPED_EXCEPTION');self.assertNotIn('SECRET',json.dumps(v));self.assertEqual(self.f.actions,[['daemon-reload']]);self.assertEqual(self.m.DROPIN.read_bytes(),self.m.dropin_bytes(self.b))
 def test_restart_error_no_retry(self):
  old=self.m.run_action
  def action(a):
   if a[0]=='restart':self.f.actions.append(a);raise TimeoutError('SECRET')
   return old(a)
  self.m.run_action=action;v=self.m.operate('apply',self.b,'a'*64,self.f.pin);self.assertEqual(v['error_code'],'UNMAPPED_EXCEPTION');self.assertEqual(len(self.f.actions),2);self.m.operate('apply',None,None,None);self.assertEqual(len(self.f.actions),2)
 def test_late_main_expiry_blocks_restart_after_reload(self):
  old=self.m.check_supersession
  def check(b,pin,after_reload=False):
   v=old(b,pin,after_reload)
   if after_reload:self.f.decision['valid_until']='2026-01-01T00:00:00Z';self.f.write_decision()
   return v
  self.m.check_supersession=check;v=self.m.operate('apply',self.b,'a'*64,self.f.pin);self.assertIn('HOLD_',v['status']);self.assertEqual(self.f.actions,[['daemon-reload']]);self.assertFalse((self.m.EVENT/'RESTART_ATTEMPT.json').exists())
 def test_main_ttl_rechecked_after_service_reads_even_same_bytes(self):
  seen=[];old=self.m.supersede_contract
  def contract(d,b):seen.append(True);return old(d,b)
  self.m.supersede_contract=contract;self.m.run_action(['daemon-reload']);self.f.actions=[];self.m.remaining_restart_last_guard(self.b,self.f.pin);self.assertEqual(len(seen),2)
 def test_new_restart_marker_already_exists_refuses(self):
  self.m.EVENT.mkdir(mode=0o700);self.f.put(self.m.EVENT/'RESTART_ATTEMPT.json',b'{}');self.m.run_action(['daemon-reload']);self.reject(lambda:self.m.remaining_restart_last_guard(self.b,self.f.pin),'ANY_RESTART_ALREADY_ATTEMPTED')
 def test_default_main_status_four_arguments_ast(self):
  t=ast.parse(SOURCE.read_bytes());f=next(n for n in t.body if isinstance(n,ast.FunctionDef)and n.name=='main');calls=[n for n in ast.walk(f)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='operate'];self.assertTrue(any(len(n.args)==4 and isinstance(n.args[0],ast.Constant)and n.args[0].value=='status'for n in calls))
if __name__=='__main__':
 v=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests));print(json.dumps({'schema':'R11_finite_forward_operator_local_checks_v1','methods':v.testsRun,'errors':len(v.errors),'failures':len(v.failures),'real_tempFS_CAS_OEXCL_fsync':True,'actual_old_public_unit_and_binding_inputs':True,'Root_metadata_systemd_IMDS_TLS_private_records_and_qualification':'EXPLICIT_FIXTURE','production_actions':False},sort_keys=True));raise SystemExit(not v.wasSuccessful())
