"""Actual Source definitions, tempFS CAS, explicit Root/systemd/health fixtures."""
from pathlib import Path,PosixPath
import ast,copy,datetime,hashlib,json,os,stat,sys,tempfile,types,unittest
D=Path(__file__).resolve().parents[1];R=D
_ci_values=__import__('runpy').run_path(str(Path(__file__).resolve().parents[1]/'tests/source_fixtures/owned_v2/gen13_m/synthetic_support.py'))
class _Support:
 def __getattr__(self,k):return _ci_values[k]
_ci=_Support()

SOURCE=D/'tools/root_ops/original_daemon/gen13_m/Root_gen13_m_daemon_single_adoption.Source.py'
FRESH=R/'actual-Root-gen13m-original-four-units-14keys-RO-r1/01-fixed-four-unit14keys-and-fresh-process-cut-RO.stdout.json'
OLD_BINDING=R/'actual-Root-r12-original-daemon-binding-r1/ADOPTION_BINDING.json'
OLD_RESULT=R/'actual-Root-r12-original-daemon-apply-r1/01-original-operator-apply.stdout.json'
def load():
 m=types.ModuleType('original_m_operator_Source_not_main');m.__file__=str(SOURCE)
 exec(compile(SOURCE.read_bytes(),str(SOURCE),'exec',dont_inherit=True),m.__dict__)
 m.DROPIN_SHA=m.sha(b'x'*861)
 m.OLD_BINDING_SHA=m.sha(m.enc(_ci.old_binding(m)))
 _raw=m.enc(_ci.old_result(m));m.OLD_RESULT_PIN=(len(_raw),m.sha(_raw))
 return m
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
  self.temp=tempfile.TemporaryDirectory(prefix='m-original-finite-tempFS-');m=self.m=load();m.Path=FPath;m.os=FOS()
  self.root=FPath(self.temp.name).resolve();m.ROOT=self.root/'qf';m.ROOT.mkdir()
  m.PUBLIC=m.ROOT/'04_reports/r19-original-daemon-forward-r13m-r1';m.PUBLIC.mkdir(parents=True);m.OLD_PUBLIC=m.ROOT/'04_reports/r19-original-daemon-forward-r12-r1';m.OLD_PUBLIC.mkdir()
  m.EVENT=self.root/'new-event';m.OLD_EVENT=self.root/'old-event';m.OLD_EVENT.mkdir(mode=0o700)
  m.ENTRY=m.PUBLIC/'self_operating_daemon.py';m.OWNER=m.PUBLIC/'daemon-owner.json';m.BINDING=m.PUBLIC/'ADOPTION_BINDING.json';m.ADOPTION=m.PUBLIC/'Main-adopt-reviewed-running-Source.json';m.CURRENT=m.PUBLIC/'CURRENT_PREIMAGE.json'
  m.DROPIN=self.root/'etc/consumer-migration.conf';m.DROPIN.parent.mkdir();m.FRAGMENT=self.root/'etc/daemon.service';m.FRAGMENT.write_bytes(b'fixture fragment')
  original=_ci.fresh_units(m);self.units={n:copy.deepcopy(v['properties'])for n,v in original['units'].items()}
  self.procs={n:({k:v['process'][k]for k in m.PROCESS_FIELDS},list(v['process']['argv']))for n,v in original['units'].items()}
  self.units[m.UNIT].update(FragmentPath=str(m.FRAGMENT),DropInPaths=str(m.DROPIN),WorkingDirectory=str(m.ROOT))
  self.old=_ci.old_binding(m);argv=m.expected_argv(self.old);argv[10]=str(m.OLD_PUBLIC/'daemon-owner.json');argv[14]=str(m.OLD_PUBLIC/'self_operating_daemon.py')
  self.procs[m.UNIT]=(self.procs[m.UNIT][0],argv);self.units[m.UNIT]['ExecStart']=self.exec(argv)
  for n,u in self.units.items():self.procs[n][0]['unit_exec_sha256']=m.sha(u['ExecStart'].encode())
  # Explicit synthetic binding/history/units. No Root records or current state copied.
  self.put(m.OLD_PUBLIC/'ADOPTION_BINDING.json',m.enc(self.old))
  result=_ci.old_result(m);self.put(m.OLD_EVENT/'RESULT.json',m.enc(result))
  self.put(m.OLD_EVENT/'PREIMAGE.json',m.enc({'binding_sha256':m.OLD_BINDING_SHA,'new_sha256':m.DROPIN_SHA}))
  self.put(m.OLD_EVENT/'RESTART_ATTEMPT.json',m.enc({'action':'restart','unit':m.UNIT}))
  oldSource=D/'runtime/hub/self_operating_daemon.py'
  for item,data in [(m.OLD_DAEMON,oldSource.read_bytes())]:self.put(m.ROOT/item['path'],data)
  # Owner original bytes were not downloaded here; original read is invoked for
  # all other files. This one exact historical owner read is an explicit fixture.
  original_read=m.read
  def read(p,pin=None,size=None,cap=m.MAX_SOURCE,mode=None):
   if p==m.ROOT/m.OLD_OWNER['path']:
    assert pin==m.OLD_OWNER['sha256'] and size==m.OLD_OWNER['bytes'];return b'fixture owner',()
   if p==m.FRAGMENT:return b'fixture fragment',m.shape(p.lstat())
   if str(p)in {x['path']for x in m.ORIGINAL_UNIT_FRAGMENTS}:
    row=next(x for x in m.ORIGINAL_UNIT_FRAGMENTS if x['path']==str(p));assert pin==row['sha256']and size==row['bytes'];return b'fixture static source',()
   return original_read(p,pin,size,cap,mode)
  m.read=read
  raw=next(x['public_raw_text']for x in original['units'][m.UNIT]['static_sources']if 'public_raw_text'in x);m.DROPIN.write_text(raw);m.DROPIN.chmod(0o644)
  instant=m.datetime.datetime.now(m.datetime.timezone.utc)
  start=(instant-m.datetime.timedelta(seconds=1)).isoformat().replace('+00:00','Z');end=(instant+m.datetime.timedelta(seconds=110)).isoformat().replace('+00:00','Z')
  self.current={'schema':'Main_current_R12_daemon_preimage_for_m_v1','observed_at':start,'valid_until':end,
   'old_run_base':m.OLD_RUN,'old_profile':m.OLD_PROFILE,'old_index':m.OLD_INDEX,'old_daemon':m.OLD_DAEMON,'old_owner':m.OLD_OWNER,'old_dropin':{'bytes':861,'sha256':m.DROPIN_SHA},
   'services':{n:{'unit':copy.deepcopy(u),'process':copy.deepcopy(self.procs[n][0]),'argv':list(self.procs[n][1])}for n,u in self.units.items()}}
  self.put(m.CURRENT,m.enc(self.current));self.currentpin=m.sha(m.CURRENT.read_bytes())
  self.b={'schema':'fixed_original_daemon_RUN_adoption_binding_v1','observed_at':start,'valid_until':end,'run_base':m.FIXED_RUN,'profile':m.FIXED_PROFILE,'index':m.FIXED_INDEX,'daemon':m.FIXED_NEW_SOURCE,'owner':m.FIXED_NEW_OWNER,'services':{n:copy.deepcopy(p[0])for n,p in self.procs.items()}}
  self.decision={'schema':'Main_gen13_m_running_daemon_Source_adoption_v1','decided_by':'Main /root','observed_at':start,'valid_until':end,'old_preimage_sha256':self.currentpin,'old_dropin_sha256':m.DROPIN_SHA,'old_daemon_sha256':m.OLD_DAEMON['sha256'],'old_owner_sha256':m.OLD_OWNER['sha256'],'disposition':'REPLACE_EXPIRED_R12_HOOK_WITH_REVIEWED_M_BOUND_SOURCE_NOT_ACCEPTANCE','new_case':'r19-daemon-forward-r13m','new_daemon_sha256':m.FIXED_NEW_SOURCE['sha256'],'new_owner_sha256':m.FIXED_NEW_OWNER['sha256'],'new_profile_sha256':m.FIXED_PROFILE['sha256'],'new_generation':13,'new_revision':'r19ft921m','services':copy.deepcopy(self.b['services'])}
  self.write_decision();self.actions=[]
  m.unit=lambda n:copy.deepcopy(self.units[n]);m.process=lambda u:copy.deepcopy(self.procs[next(n for n in self.units if self.units[n]['MainPID']==u['MainPID'])])
  m.host_identity=lambda:{'explicit_fixture':'IMDS'};m.health=lambda:[{'explicit_fixture':'TLS'}];m.qualified_sources=lambda b:{'explicit_fixture':'Source qualification separately reviewed'}
  def action(a):
   self.actions.append(list(a))
   if a==['daemon-reload']:
    self.units[m.UNIT]['ExecStart']=self.exec(m.expected_argv(self.b))
    for n in m.OTHERS:self.units[n]['ExecStart']=self.units[n]['ExecStart'].replace('start_time=[','start_time=[reloaded ')
    for n in self.units:self.procs[n][0]['unit_exec_sha256']=m.sha(self.units[n]['ExecStart'].encode())
   elif a==['restart',m.UNIT]:self.units[m.UNIT]['MainPID']='99999';self.procs[m.UNIT]=(dict(self.procs[m.UNIT][0],pid=99999,start_ticks=999999,cmdline_sha256=m.sha(b'new m daemon')),m.expected_argv(self.b))
   else:raise AssertionError(a)
  m.run_action=action
 def exec(self,argv):return '{ path='+str(self.m.PYTHON)+' ; argv[]='+self.m.shlex.join(argv)+' ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }'
 def put(self,p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o600)
 def write_decision(self):self.put(self.m.ADOPTION,self.m.enc(self.decision));self.pin=self.m.sha(self.m.ADOPTION.read_bytes())
 def close(self):self.temp.cleanup()
class Tests(unittest.TestCase):
 def setUp(self):self.f=Fixture();self.m=self.f.m;self.b=self.f.b
 def tearDown(self):self.f.close()
 def test_synthetic_R12_history_expected_whole(self):self.assertEqual(self.m.original_R12_history()['new_process']['pid'],2023852)
 def test_current_cut_and_only_new_TLS_tuple(self):
  self.m.check_running_adoption(self.b,self.f.pin);self.assertEqual(self.b['services']['cloud-hub-api-tls.service']['pid'],40002)
 def test_original_old_result_modified_refuses(self):
  self.f.put(self.m.OLD_EVENT/'RESULT.json',b'{}')
  with self.assertRaises(RuntimeError):self.m.original_R12_history()
 def test_old_restart_record_missing_refuses(self):
  (self.m.OLD_EVENT/'RESTART_ATTEMPT.json').unlink()
  with self.assertRaises(FileNotFoundError):self.m.original_R12_history()
 def test_every_main_finite_field_drift_refuses(self):
  for k,v in [('new_generation',True),('new_generation',12),('new_revision','r19ft921l'),('new_daemon_sha256','f'*64),('new_owner_sha256','f'*64),('old_dropin_sha256','f'*64)]:
   d=copy.deepcopy(self.f.decision);d[k]=v
   with self.assertRaises(RuntimeError):self.m.adoption_contract(d,self.b)
 def test_every_current_process_identity_field_refuses(self):
  for name in self.f.procs:
   for k in self.m.PROCESS_FIELDS:
    prior=self.f.procs[name][0][k];self.f.procs[name][0][k]=prior+1 if type(prior)is int else 'f'*64
    with self.assertRaises(RuntimeError):self.m.check_running_adoption(self.b,self.f.pin)
    self.f.procs[name][0][k]=prior
 def test_all_nonruntime_unit_policy_fields_refuse(self):
  for name in self.f.units:
   for k in set(self.m.UNIT_KEYS)-self.m.RUNTIME_UNIT_FIELDS:
    prior=self.f.units[name][k];self.f.units[name][k]=prior+'x'
    with self.assertRaises(RuntimeError):self.m.check_running_adoption(self.b,self.f.pin)
    self.f.units[name][k]=prior
 def test_unbound_Main_decision_refuses(self):
  with self.assertRaises(RuntimeError):self.m.adoption_contract({},self.b)
 def test_preflight_no_mutation(self):
  before=self.m.DROPIN.read_bytes();out=self.m.operate('preflight',self.b,'a'*64,self.f.pin)
  self.assertIn('NO_MUTATION',out['status']);self.assertFalse(self.m.EVENT.exists());self.assertEqual(before,self.m.DROPIN.read_bytes());self.assertEqual(self.f.actions,[])
 def test_single_CAS_reload_restart_and_repeat_status_only(self):
  old={p.name:p.read_bytes()for p in self.m.OLD_EVENT.iterdir()};out=self.m.operate('apply',self.b,'a'*64,self.f.pin)
  self.assertEqual(out['status'],'SINGLE_SERVICE_STARTED_WAIT_REAL_HOOK_AND_CONSUMPTION_PROOF');self.assertEqual(self.f.actions,[['daemon-reload'],['restart',self.m.UNIT]])
  self.assertEqual(old,{p.name:p.read_bytes()for p in self.m.OLD_EVENT.iterdir()});self.assertEqual(self.m.operate('apply',None,None,None)['status'],'ATTEMPT_FINAL_NO_REPLAY');self.assertEqual(len(self.f.actions),2)
 def test_incomplete_event_never_replayed(self):
  self.m.EVENT.mkdir(mode=0o700);self.assertEqual(self.m.operate('apply',None,None,None)['status'],'HOLD_INCOMPLETE_ATTEMPT_DO_NOT_REPLAY');self.assertEqual(self.f.actions,[])
 def test_reload_error_no_restart_or_rollback(self):
  def fail(args):self.f.actions.append(args);raise RuntimeError('SECRET_NEVER_EXPORT')
  self.m.run_action=fail;out=self.m.operate('apply',self.b,'a'*64,self.f.pin)
  self.assertTrue(out['status'].startswith('HOLD_'));self.assertEqual(out['error_code'],'UNMAPPED_EXCEPTION');self.assertNotIn('SECRET',json.dumps(out));self.assertEqual(self.f.actions,[['daemon-reload']])
 def test_restart_error_status_first_no_retry(self):
  action=self.m.run_action
  def fail(args):
   if args[0]=='restart':self.f.actions.append(args);raise TimeoutError('SECRET')
   action(args)
  self.m.run_action=fail;out=self.m.operate('apply',self.b,'a'*64,self.f.pin);self.assertTrue(out['status'].startswith('HOLD_'));self.m.operate('apply',None,None,None);self.assertEqual(len(self.f.actions),2)
 def test_precommit_dropin_drift_refuses_no_event(self):
  self.m.DROPIN.write_bytes(b'wrong')
  with self.assertRaises(RuntimeError):self.m.operate('apply',self.b,'a'*64,self.f.pin)
  self.assertEqual(self.f.actions,[])
 def test_expired_Main_prevents_mutation(self):
  self.f.decision['valid_until']='2026-01-01T00:00:00Z';self.f.write_decision()
  with self.assertRaises(RuntimeError):self.m.operate('apply',self.b,'a'*64,self.f.pin)
  self.assertFalse(self.m.EVENT.exists())
 def test_late_Main_expiry_after_reload_blocks_restart(self):
  old=self.m.check_running_adoption
  def check(b,pin,after_reload=False):
   value=old(b,pin,after_reload)
   if after_reload:self.f.decision['valid_until']='2026-01-01T00:00:00Z';self.f.write_decision()
   return value
  self.m.check_running_adoption=check;out=self.m.operate('apply',self.b,'a'*64,self.f.pin);self.assertTrue(out['status'].startswith('HOLD_'));self.assertEqual(self.f.actions,[['daemon-reload']]);self.assertFalse((self.m.EVENT/'RESTART_ATTEMPT.json').exists())
 def test_current_tuple_not_blessed_by_changed_Main(self):
  self.b['services'][self.m.OTHERS[0]]['pid']+=1;self.f.decision['services']=copy.deepcopy(self.b['services']);self.f.write_decision()
  with self.assertRaises(RuntimeError):self.m.check_running_adoption(self.b,self.f.pin)
 def test_ready60_external90_budget_source(self):
  s=SOURCE.read_text();self.assertIn('deadline=time.monotonic()+60;last=None',s);self.assertIn('1073741824',s);self.assertIn("'wall_seconds':90",s);self.assertEqual(len(self.m.UNIT_KEYS),13)
 def test_new_case_will_not_start_old_l_or_k(self):
  self.assertEqual(self.m.FIXED_NEW_SOURCE['sha256'],'938615d47d063f44cfeb30fb998a1223f6e33233ad644d80699b8ee601df71fa');self.assertIn('r13m-r1',str(self.m.PUBLIC));self.assertNotEqual(self.m.FIXED_PROFILE,self.m.OLD_PROFILE)
if __name__=='__main__':
 result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
 print(json.dumps({'schema':'m_original_single_daemon_Source_local_tests_v1','methods':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'real_tempFS_CAS_OEXCL_fsync':True,'Root_metadata_systemd_TLS_IMDS_and_Source_qualification':'EXPLICIT_FIXTURES','Root_production_actions':False}))
 raise SystemExit(not result.wasSuccessful())
