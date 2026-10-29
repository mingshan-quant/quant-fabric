"""Public synthetic preclaim contracts, independent of sealed originals.

The private 34-case run used real sealed index/231/checkpoint bytes with synthetic
operations. Public cases generate small marked fixtures; neither run certifies
actual Hub reconciliation. Hash substitutions affect only this isolated test
CAS module, never the production source or installed publisher pins.
"""
import copy,fcntl,importlib.util,io,json,os,sys,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[1]
FIXTURE_TMP_ROOT=Path.home().resolve()
def module(name,path):
 s=importlib.util.spec_from_file_location(name,str(path));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
C=module('r51_preclaim_fixture_cas',BASE/'tools/r51_main_cas.py')
G=module('r51_preclaim_fixture_collector',BASE/'tools/r51_root_preclaim.py')
PRODUCTION_CAS_PINS={k:getattr(C,k)for k in ('INDEX_SHA','ORIGINAL_SHA','CHECKPOINT_SHA')}
class FixtureCAS:
 def __init__(self,state,custody):self.STATE=state;self.CUSTODY=custody;self.uid=os.getuid()
 def __getattr__(self,k):return getattr(C,k)
 def open_directory(self,path,owner_uid=0,private=False):return C.open_directory(path,self.uid,private)
 def read_leaf(self,fd,name,limit,owner_uid=0,**kwargs):return C.read_leaf(fd,name,limit,self.uid,**kwargs)
 def safe_stat(self,s,owner_uid=0,**kw):return C.safe_stat(s,self.uid,**kw)
 def lock_state(self,fd,owner_uid=0,**kw):return C.lock_state(fd,self.uid,**kw)
 def custody_object(self,root,relative,expected,owner_uid=0):return C.custody_object(root,relative,expected,self.uid)
 def validate_preflight(self,d,task,req,custody,uid,now):return C.validate_preflight(d,task,req,custody,self.uid,now)
class Publisher(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=str(FIXTURE_TMP_ROOT));self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.state=self.root/'state';self.state.mkdir(mode=0o700);self.custody=self.root/'custody'
  index=C.canonical({'fixture_marker':'PUBLIC_SYNTHETIC_NOT_ORIGINAL_INDEX'})
  checkpoint=C.canonical({'fixture_marker':'PUBLIC_SYNTHETIC_NOT_ORIGINAL_CHECKPOINT',
     'Main_engineering':'QUIESCENT_RE_FROZEN_AFTER_A0'})
  original=C.canonical({'schema':'original_Mission_operating_ledger_v1','revision':231,
     'updated_utc':C.stamp(time.time()-1),'last_delta':{'sha256':C.sha(checkpoint)},
     'R46':{'closeout':{'machine_CAS_lease':'NOT_IMPLEMENTED_NOT_CLAIMED'}},
     'fixture_marker':'PUBLIC_SYNTHETIC_NOT_AN_ORIGINAL_OR_RUNTIME_LEDGER',
     'opaque_preserved_fields':{'nested':[1,{'sentinel':True}],'unicode':'合同夹具'}})
  self.addCleanup(self.assert_fixture_pins_restored)
  pins=patch.multiple(C,INDEX_SHA=C.sha(index),ORIGINAL_SHA=C.sha(original),CHECKPOINT_SHA=C.sha(checkpoint))
  pins.start();self.addCleanup(pins.stop)
  for rel,raw in((C.INDEX,index),(C.ORIGINAL,original),(C.CHECKPOINT,checkpoint)):
   f=self.custody/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(raw);f.chmod(0o600)
  C.restore_original(self.state,self.custody,os.getuid());self.c=FixtureCAS(self.state,self.custody);self.initial=(self.state/C.LEDGER).read_bytes()
 def assert_fixture_pins_restored(self):
  self.assertEqual({k:getattr(C,k)for k in PRODUCTION_CAS_PINS},PRODUCTION_CAS_PINS)
 def bundle(self,c):return {'scope':'SYNTHETIC_FIXTURE_NOT_REAL_PROOF','source_pins':{},'samples':[],'NEXT_STAGES_entries':['SYNTHETIC']}
 def validate(self,req):
  fd=C.open_directory(self.state,os.getuid(),True)
  try:return C.validate_preflight(fd,'r51-fixture-task',req,self.custody,os.getuid(),time.time())
  finally:os.close(fd)
 def publish(self):return G.run(self.c,'r51-fixture-task',True,self.bundle)
 def test_check_writes_nothing_and_no_claim_request(self):
  before=set(os.listdir(str(self.state)));r=G.run(self.c,'r51-fixture-task',False,self.bundle)
  self.assertEqual(before,set(os.listdir(str(self.state))));self.assertIsNone(r['claim_request'])
 def test_four_fixed_targets_valid_and_authority_unchanged(self):
  before=set(os.listdir(str(self.state)));r=self.publish();new=set(os.listdir(str(self.state)))-before
  self.assertEqual({x for x in new if not x.startswith('.preclaim-')},{x[0]for x in C.OBSERVATIONS.values()}|{C.PREFLIGHT})
  self.assertEqual((self.state/C.LEDGER).read_bytes(),self.initial);self.validate(r['claim_request'])
 def test_unknown_collection_nonallow_not_authority_write(self):
  def blocked(c):raise C.Denied('SYNTHETIC_UNKNOWN')
  with self.assertRaises(C.Denied):G.run(self.c,'r51-fixture-task',True,blocked)
  self.assertEqual(json.loads((self.state/C.PREFLIGHT).read_text())['decision'],'UNKNOWN');self.assertEqual((self.state/C.LEDGER).read_bytes(),self.initial)
 def test_old_allow_revoked_before_failed_fresh_collection(self):
  old=self.publish()['claim_request'];self.validate(old)
  def blocked(c):
   self.assertEqual(json.loads((self.state/C.PREFLIGHT).read_text())['decision'],'IN_PROGRESS')
   with self.assertRaises(C.Denied):self.validate(old)
   raise C.Denied('SYNTHETIC_COLLECTION_FAILED')
  with self.assertRaises(C.Denied):G.run(self.c,'r51-fixture-task',True,blocked)
  with self.assertRaises(C.Denied):self.validate(old)
  self.assertEqual(json.loads((self.state/C.PREFLIGHT).read_text())['decision'],'UNKNOWN')
 def test_failure_after_allow_write_revokes_new_allow_too(self):
  real=G.put_document;interrupted=[]
  def fail(c,d,name,raw,attempt):
   real(c,d,name,raw,attempt);obj=json.loads(raw)
   if obj.get('decision')=='ALLOW_CLAIM':
    interrupted.append({'schema':C.REQUEST_SCHEMA,'expected_revision':231,'expected_sha256':C.ORIGINAL_SHA,'preflight_sha256':C.sha(raw),'nonce':obj['nonce']});raise OSError('SYNTHETIC_POST_WRITE_FAILURE')
  with patch.object(G,'put_document',side_effect=fail):
   with self.assertRaises(OSError):self.publish()
  self.assertEqual(len(interrupted),1)
  with self.assertRaises(C.Denied):self.validate(interrupted[0])
 def test_partial_stdout_failure_revokes_new_allow_before_unlock(self):
  partial=[]
  def output(r):
   partial.append(r['claim_request']);self.validate(partial[0])
   fd=os.open(str(self.state/C.LOCK),os.O_RDWR)
   try:
    with self.assertRaises(BlockingIOError):fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   finally:os.close(fd)
   raise C.Denied('SYNTHETIC_output_deadline')
  with self.assertRaisesRegex(C.Denied,'output_deadline'):G.run(self.c,'r51-fixture-task',True,self.bundle,output=output)
  self.assertEqual(len(partial),1)
  with self.assertRaises(C.Denied):self.validate(partial[0])
  self.assertEqual(json.loads((self.state/C.PREFLIGHT).read_text())['decision'],'UNKNOWN')
  self.assertEqual((self.state/C.LEDGER).read_bytes(),self.initial)
 def test_changed_authority_or_pending_revokes_old_allow(self):
  old=self.publish()['claim_request'];(self.state/C.PENDING).write_bytes(b'');(self.state/C.PENDING).chmod(0o600)
  with self.assertRaisesRegex(C.Denied,'pending_ledger_write'):self.publish()
  with self.assertRaises(C.Denied):self.validate(old)
  (self.state/C.PENDING).unlink();(self.state/C.LEDGER).write_bytes(self.initial+b' ')
  with self.assertRaisesRegex(C.Denied,'authority_changed'):self.publish()
 def test_busy_lock_mutates_nothing(self):
  fd=os.open(str(self.state/C.LOCK),os.O_RDWR);before={x.name:x.read_bytes() for x in self.state.iterdir()}
  try:
   fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   with self.assertRaisesRegex(C.Denied,'transaction_busy'):self.publish()
   self.assertEqual(before,{x.name:x.read_bytes() for x in self.state.iterdir()})
  finally:os.close(fd)
 def test_interrupted_unique_temp_preserved_retry_can_publish(self):
  real=C.write_all;once=[False]
  def partial(fd,raw):
   if not once[0] and json.loads(raw).get('schema')==C.OBSERVATIONS['inflight'][1]:
    once[0]=True;os.write(fd,raw[:11]);raise KeyboardInterrupt('SYNTHETIC_INTERRUPTION')
   return real(fd,raw)
  with patch.object(C,'write_all',side_effect=partial):
   with self.assertRaises(KeyboardInterrupt):self.publish()
  temps=list(self.state.glob('.preclaim-*.tmp'));self.assertEqual(len(temps),1);saved=temps[0].read_bytes()
  r=self.publish();self.validate(r['claim_request']);self.assertEqual(temps[0].read_bytes(),saved)
  self.assertTrue(any(x['bytes']==11 for x in r['raw_inputs']['prior_publication_artifacts']));self.assertEqual((self.state/C.LEDGER).read_bytes(),self.initial)
 def test_zero_byte_crash_temp_no_permanent_block(self):
  f=self.state/('.preclaim-'+'a'*32+'-x.tmp');f.write_bytes(b'');f.chmod(0o600)
  r=self.publish();self.validate(r['claim_request']);self.assertEqual(f.read_bytes(),b'')
 def test_artifact_bound_revokes_old_allow_fails_closed(self):
  old=self.publish()['claim_request']
  for i in range(33):
   f=self.state/('.preclaim-fixture-%02d.tmp'%i);f.write_bytes(b'');f.chmod(0o600)
  with self.assertRaisesRegex(C.Denied,'artifact_bound'):self.publish()
  with self.assertRaises(C.Denied):self.validate(old)
 def test_symlink_leftover_not_recovery_material(self):
  (self.state/'.preclaim-fixture.tmp').symlink_to(self.state/C.LEDGER)
  with self.assertRaises((OSError,C.Denied)):self.publish()
 def test_exact_raw_bundle_sha_no_different_snapshot_substitution(self):
  r=self.publish();body=C.canonical(r['raw_inputs']);self.assertEqual(C.sha(body),r['raw_inputs_sha256'])
  proof=json.loads((self.state/C.OBSERVATIONS['last_call'][0]).read_bytes());self.assertEqual(proof['source_refs'][0]['sha256'],C.sha(body))
  other=copy.deepcopy(r['raw_inputs']);other['different_snapshot']=True;self.assertNotEqual(proof['source_refs'][0]['sha256'],C.sha(C.canonical(other)))
 def numeric_pid_bundle(self,c):
  # Match actual samples[].rows int PID keys, with lexical/numeric order disagreement.
  rows={2:{'pid':2,'uid':0,'fixture':'PUBLIC_SYNTHETIC_PID_ROW'},
        10:{'pid':10,'uid':0,'fixture':'PUBLIC_SYNTHETIC_PID_ROW'},
        974:{'pid':974,'uid':0,'fixture':'PUBLIC_SYNTHETIC_PID_ROW'},
        3757614:{'pid':3757614,'uid':0,'fixture':'PUBLIC_SYNTHETIC_PID_ROW'}}
  return {'scope':'SYNTHETIC_PID_KEY_ROUNDTRIP_NOT_NATIVE_EVIDENCE','source_pins':{},
   'samples':[{'rows':rows},{'rows':copy.deepcopy(rows)}],'NEXT_STAGES_entries':['SYNTHETIC']}
 def test_numeric_PID_map_check_full_wire_roundtrip_preserves_declared_hash(self):
  before={f.name:f.read_bytes()for f in self.state.iterdir()}
  r=G.run(self.c,'r51-fixture-task',False,self.numeric_pid_bundle)
  wire=C.canonical(r);parsed=C.decode(wire)
  self.assertEqual(C.sha(C.canonical(parsed['raw_inputs'])),parsed['raw_inputs_sha256'])
  self.assertEqual(C.canonical(parsed),wire)
  self.assertEqual(list(parsed['raw_inputs']['samples'][0]['rows']),['10','2','3757614','974'])
  self.assertEqual(parsed['raw_inputs']['samples'][0]['rows']['10']['pid'],10)
  self.assertEqual(before,{f.name:f.read_bytes()for f in self.state.iterdir()})
  self.assertIsNone(parsed['claim_request'])
 def test_numeric_PID_map_publish_full_wire_roundtrip_binds_all_source_refs(self):
  output=[]
  result=G.run(self.c,'r51-fixture-task',True,self.numeric_pid_bundle,output=lambda r:output.append(C.canonical(r)))
  self.assertEqual(len(output),1);parsed=C.decode(output[0])
  body_sha=C.sha(C.canonical(parsed['raw_inputs']))
  self.assertEqual(body_sha,parsed['raw_inputs_sha256'])
  self.assertEqual(C.canonical(parsed),output[0])
  self.assertEqual(parsed['raw_inputs'],result['raw_inputs'])
  for name in [entry[0]for entry in C.OBSERVATIONS.values()]+[C.PREFLIGHT]:
   raw=(self.state/name).read_bytes()
   self.assertEqual(C.sha(raw),parsed['evidence_sha256'][name])
   doc=C.decode(raw)
   if name!=C.PREFLIGHT:
    self.assertEqual(doc['source_refs'][0]['sha256'],body_sha)
    self.assertEqual(doc['task_id'],'r51-fixture-task')
    self.assertEqual(doc['nonce'],parsed['claim_request']['nonce'])
  self.assertEqual(C.sha((self.state/C.PREFLIGHT).read_bytes()),parsed['claim_request']['preflight_sha256'])
  self.validate(parsed['claim_request'])
  self.assertEqual((self.state/C.LEDGER).read_bytes(),self.initial)
  self.assertEqual(parsed['state'],'PUBLISHED_FOUR_EVIDENCE_FILES_NOT_CLAIMED')
 def test_missing_current_trigger_never_uses_historical_zero(self):
  with patch.object(G,'MAIN_TRIGGER_POLICY',None):
   with self.assertRaisesRegex(C.Denied,'current_Main_trigger_sources_NOT_READY'):G.check_main_triggers(self.c)
class Processes(unittest.TestCase):
 def setUp(self):
  self.policy=copy.deepcopy(G.ROOT_IDENTITIES)
  if self.policy[3209920]['cgroup'] is None:self.policy[3209920]['cgroup']='SYNTHETIC_cgroup/'+next(u for u,v in G.UNITS.items() if v[0]==3209920)
  q=patch.object(G,'ROOT_IDENTITIES',self.policy);q.start();self.addCleanup(q.stop);self.c=C
 def rows(self):
  r=copy.deepcopy(self.policy);r[os.getpid()]={'pid':os.getpid(),'uid':0,'ppid':3705031,'birth':123,'comm':'platform-python','exe':G.OBSERVER_EXE,'cgroup':r[3705031]['cgroup'],'argv_sha256':C.sha(b'SYNTHETIC_observer')};return r
 def check(self,r):return G.check_processes(self.c,{'rows':r})
 def unknown(self,comm,exe,ppid=1):return {'pid':999999,'uid':0,'ppid':ppid,'birth':987,'comm':comm,'exe':exe,'cgroup':'unknown','argv_sha256':C.sha(b'SYNTHETIC_unknown')}
 def test_known_system_business_workbench_observer_allow(self):self.check(self.rows())
 def test_old_collector_transient_not_permanent_exemptions(self):self.assertNotIn(3705501,G.ROOT_IDENTITIES);self.assertNotIn(3705505,G.ROOT_IDENTITIES)
 def test_platform_python_unknown_rejected(self):
  r=self.rows();r[999999]=self.unknown('platform-python',G.OBSERVER_EXE)
  with self.assertRaisesRegex(C.Denied,'unclassified_root_userspace'):self.check(r)
 def test_renamed_shell_python_native_worker_rejected(self):
  for comm,exe in [('main-control','/tmp/main-control'),('worker-control','/tmp/worker-control'),('sleep','/usr/bin/sleep')]:
   with self.subTest(exe=exe):
    r=self.rows();r[999999]=self.unknown(comm,exe)
    with self.assertRaisesRegex(C.Denied,'unclassified_root_userspace'):self.check(r)
 def test_business_same_pid_birth_cgroup_new_exec_or_argv_rejected(self):
  for key,value in [('exe','/tmp/main-control'),('argv_sha256',C.sha(b'python old_main.py'))]:
   r=self.rows();r[3210301][key]=value
   with self.assertRaisesRegex(C.Denied,'approved_role_exec_or_identity_CHANGED'):self.check(r)
 def test_business_birth_reuse_rejected(self):
  r=self.rows();r[3210301]['birth']+=1
  with self.assertRaisesRegex(C.Denied,'business_binding_CHANGED'):self.check(r)
 def test_intermediate_old_main_ancestor_rejected(self):
  r=self.rows();r[999999]=self.unknown('python','/usr/bin/python',3705031);r[os.getpid()]['ppid']=999999
  with self.assertRaisesRegex(C.Denied,'unreviewed_observer_parent'):self.check(r)
 def test_shell_birth_uid_argv_parent_checked_before_exemption(self):
  for key,value in [('birth',999),('uid',1000),('argv_sha256',C.sha(b'bash old_main.sh')),('ppid',999999)]:
   r=self.rows();r[3705031][key]=value
   with self.assertRaisesRegex(C.Denied,'Workbench_identity_CHANGED'):self.check(r)
 def test_fake_sshd_title_wrong_exe_rejected(self):
  r=self.rows();r[999999]=self.unknown('sshd','/tmp/fake-sshd',974);r[999999]['cgroup']=r[974]['cgroup']
  with self.assertRaisesRegex(C.Denied,'unclassified_root_userspace'):self.check(r)
 def test_exact_sshd_preauth_leaf_allowed_authenticated_worker_not(self):
  r=self.rows();r[999999]=self.unknown('sshd','/usr/sbin/sshd',974);r[999999]['cgroup']=r[974]['cgroup']
  with patch('builtins.open',return_value=io.BytesIO(b'sshd: [preauth]\0')):self.check(r)
  with patch('builtins.open',return_value=io.BytesIO(b'sshd: root@pts/9\0')):
   with self.assertRaisesRegex(C.Denied,'unclassified_root_userspace'):self.check(r)
 def test_new_business_timer_pid_exact_entry_allows_but_changed_argv_rejects(self):
  unit,argv=next(iter(G.BUSINESS_DYNAMIC_ROLES.items()));r=self.rows();r[999999]=self.unknown('python',os.path.realpath(argv[0]));r[999999]['cgroup']='1:name=systemd:/system.slice/'+unit;r[999999]['argv_sha256']=C.sha(b'\0'.join(x.encode()for x in argv)+b'\0')
  self.check(r);r[999999]['argv_sha256']=C.sha(b'python old_main.py')
  with self.assertRaisesRegex(C.Denied,'unclassified_root_userspace'):self.check(r)
 def test_extra_workbench_child_unknown(self):
  r=self.rows();r[999999]=self.unknown('main-control','/tmp/main-control',3705031)
  with self.assertRaises(C.Denied):self.check(r)
 def test_observer_wrong_exe_rejected(self):
  r=self.rows();r[os.getpid()]['exe']='/tmp/fake-platform-python'
  with self.assertRaisesRegex(C.Denied,'observer_identity_UNKNOWN'):self.check(r)
 def test_absolute_systemctl_clean_env(self):
  p=types.SimpleNamespace(returncode=0,communicate=lambda timeout:(b'OK',b''))
  with patch.object(G.subprocess,'Popen',return_value=p) as spawn:self.assertEqual(G.command(C,['systemctl','list-jobs']),'OK')
  args,kw=spawn.call_args;self.assertEqual(args[0][0],'/usr/bin/systemctl');self.assertEqual(kw['env'],{'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC'});self.assertEqual(kw['stdin'],G.subprocess.DEVNULL)
 def test_bootstrap_hash_owner_checks_survive_optimized_python(self):
  with tempfile.TemporaryDirectory(dir=str(FIXTURE_TMP_ROOT)) as td:
   source=Path(td).resolve()/'bad_cas.py';source.write_bytes(b'raise RuntimeError("never execute")');source.chmod(0o600);real=G.os.fstat
   def root_stat(fd):
    s=real(fd);return types.SimpleNamespace(st_uid=0,st_mode=s.st_mode,st_nlink=s.st_nlink,st_size=s.st_size)
   with patch.object(G,'CAS_PATH',source),patch.object(G.os,'fstat',side_effect=root_stat):
    with self.assertRaisesRegex(ValueError,'CAS_source_hash'):G.load_cas()
   def wrong_stat(fd):
    s=root_stat(fd);s.st_uid=12345;return s
   with patch.object(G,'CAS_PATH',source),patch.object(G.os,'fstat',side_effect=wrong_stat):
    with self.assertRaisesRegex(ValueError,'unsafe_CAS_'):G.load_cas()
class CurrentTriggers(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=str(FIXTURE_TMP_ROOT));self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.cron=self.root/'cron';self.cron.mkdir(mode=0o700)
  self.raw=b'SYNTHETIC_FIXED_BUSINESS_CRON';self.source=self.root/'main-cron';self.source.write_bytes(self.raw);self.source.chmod(0o600)
  self.policy=copy.deepcopy(G.MAIN_TRIGGER_POLICY);self.policy['files']=[(str(self.source),len(self.raw),C.sha(self.raw))];self.policy['cron_directories']={str(self.cron):[]}
  self.c=FixtureCAS(self.root,self.root);q=patch.object(G,'MAIN_TRIGGER_POLICY',self.policy);q.start();self.addCleanup(q.stop)
  self.api_calls=[];q=patch.object(G,'busctl_array',side_effect=self.array_evidence);q.start();self.addCleanup(q.stop)
 def array_evidence(self,c,unit,key):
  # Native239 shape is independent of MAIN_TRIGGER_POLICY and omitted show keys.
  values={'EnvironmentFiles':'a(sb) 0\n','ExecStartPre':'a(sasbttttuii) 0\n','ExecStartPost':'a(sasbttttuii) 0\n'}
  self.api_calls.append((unit,key));raw=values[key]
  return {'argv':['SYNTHETIC_READONLY_BUSCTL',unit,key],'returncode':0,'stdout':raw,'stderr':'','stdout_sha256':C.sha(raw.encode())}
 def command(self,c,args):
  if args[1]=='list-unit-files':return ''.join(k+' '+v+'\n'for k,v in self.policy['timer_unit_files'].items())
  if args[1]=='list-timers':return ''.join('synthetic time '+k+' '+k[:-6]+'.service\n'for k in self.policy['active_timers'])
  if args[1]=='show':return ''.join(k+'='+self.policy['loaded_units'][args[2]][k]+'\n'for k in args[4::2])
  raise AssertionError('unexpected command')
 def test_current_existing_business_timers_need_not_be_zero(self):
  with patch.object(G,'command',side_effect=self.command):r=G.check_main_triggers(self.c)
  self.assertIn('quant-fabric-autonomy-sleep-wake.timer',r['active_timers']);self.assertIn('quant-fabric-worker-immunity-monitor.timer',r['active_timers'])
  self.assertEqual(len(self.api_calls),6);self.assertEqual(set(r['loaded_array_api']),set(G.SERVICE_ARRAY_OBJECTS))
  for unit,props in r['loaded_array_api'].items():
   self.assertEqual(props['EnvironmentFiles']['stdout'],'a(sb) 0\n')
   self.assertEqual(props['ExecStartPre']['stdout'],'a(sasbttttuii) 0\n')
   self.assertEqual(props['ExecStartPost']['stdout'],'a(sasbttttuii) 0\n')
 def test_missing_array_is_never_empty_without_successful_typed_API(self):
  with patch.object(G,'command',side_effect=self.command),patch.object(G,'busctl_array',side_effect=C.Denied('SYNTHETIC_API_UNAVAILABLE_UNKNOWN')):
   with self.assertRaisesRegex(C.Denied,'API_UNAVAILABLE'):G.check_main_triggers(self.c)
 def test_nonempty_wrong_signature_trailing_or_failed_array_proof_rejects(self):
  for key in ('EnvironmentFiles','ExecStartPre','ExecStartPost'):
   expected='a(sb) 0\n'if key=='EnvironmentFiles'else'a(sasbttttuii) 0\n'
   for stdout,rc,stderr in ((expected,1,''),(expected,0,'warning\n'),('as 0\n',0,''),
       (expected.rstrip('\n'),0,''),(expected+'\n',0,''),(expected+'UNVERIFIED\n',0,''),
       ('a(sb) 1 "/tmp/old-main" false\n',0,''),('a(sasbttttuii) 1 "/tmp/old-main"\n',0,'')):
    with self.subTest(key=key,stdout=stdout,rc=rc,stderr=stderr):
     original=self.array_evidence
     def invalid(c,unit,prop):
      result=original(c,unit,prop)
      if prop==key:result.update(stdout=stdout,returncode=rc,stderr=stderr)
      return result
     with patch.object(G,'command',side_effect=self.command),patch.object(G,'busctl_array',side_effect=invalid):
      with self.assertRaisesRegex(C.Denied,'loaded_business_trigger_definition_CHANGED'):G.check_main_triggers(self.c)
 def test_missing_duplicate_and_additional_scalar_keys_are_not_defaulted(self):
  original=self.command
  for change in ('missing','duplicate','extra'):
   with self.subTest(change=change):
    def invalid(c,args):
     raw=original(c,args)
     if args[1]=='show':
      if change=='missing':return ''.join(x+'\n'for x in raw.splitlines()if not x.startswith('NeedDaemonReload='))
      if change=='duplicate':return raw+'NeedDaemonReload=no\n'
      return raw+'ExecStartPre=/tmp/old-main\n'
     return raw
    with patch.object(G,'command',side_effect=invalid):
     with self.assertRaisesRegex(C.Denied,'loaded_business_trigger_definition_CHANGED'):G.check_main_triggers(self.c)
 def test_new_idle_engineering_timer_rejected_even_no_pid_or_job(self):
  original=self.command
  def changed(c,args):return original(c,args)+('old-main-engineering.timer enabled\n'if args[1]=='list-unit-files'else'')
  with patch.object(G,'command',side_effect=changed):
   with self.assertRaisesRegex(C.Denied,'timer_inventory_CHANGED'):G.check_main_triggers(self.c)
 def test_new_cron_entry_rejected_without_waiting_for_process(self):
  (self.cron/'old-main').write_bytes(b'SYNTHETIC_ENGINEERING_CRON')
  with patch.object(G,'command',side_effect=self.command):
   with self.assertRaisesRegex(C.Denied,'cron_inventory_CHANGED'):G.check_main_triggers(self.c)
 def test_changed_trigger_source_or_loaded_precommand_rejected(self):
  self.source.write_bytes(self.raw+b' changed')
  with self.assertRaisesRegex(C.Denied,'trigger_source_CHANGED'):G.check_main_triggers(self.c)
  self.source.write_bytes(self.raw);original=self.array_evidence
  def changed(c,unit,key):
   result=original(c,unit,key)
   if key=='ExecStartPre':result['stdout']='a(sasbttttuii) 1 "/tmp/old-main"\n'
   return result
  with patch.object(G,'command',side_effect=self.command),patch.object(G,'busctl_array',side_effect=changed):
   with self.assertRaisesRegex(C.Denied,'loaded_business_trigger_definition_CHANGED'):G.check_main_triggers(self.c)
 def test_business_start_job_allowed_unknown_main_job_rejected(self):
  r=G.classify_jobs(C,'123 quant-fabric-worker-immunity-monitor.service start running\n');self.assertEqual(len(r),1)
  with self.assertRaisesRegex(C.Denied,'unclassified_systemd_job'):G.classify_jobs(C,'124 old-main-engineering.service start waiting\n')
class BoundedBusctl(unittest.TestCase):
 def invoke(self,code,unit='quant-fabric-autonomy-sleep-wake.service',key='EnvironmentFiles'):
  original=G.subprocess.Popen;self.children=[];self.calls=[]
  def local_child(argv,**kwargs):
   self.calls.append((argv,kwargs));p=original([sys.executable,'-I','-B','-S','-c',code],**kwargs);self.children.append(p);return p
  with patch.object(G.subprocess,'Popen',side_effect=local_child):return G.busctl_array(C,unit,key)
 def test_actual_child_native_empty_shape_fixed_argv_clean_environment_and_EOF(self):
  result=self.invoke('import sys;assert sys.stdin.buffer.read()==b"";sys.stdout.write("a(sb) 0\\n")')
  self.assertEqual(result['stdout'],'a(sb) 0\n');self.assertEqual(result['returncode'],0);self.assertEqual(result['stderr'],'')
  argv,kw=self.calls[0]
  self.assertEqual(argv,['/usr/bin/busctl','--system','--no-pager','get-property','org.freedesktop.systemd1',
   '/org/freedesktop/systemd1/unit/quant_2dfabric_2dautonomy_2dsleep_2dwake_2eservice','org.freedesktop.systemd1.Service','EnvironmentFiles'])
  self.assertEqual(kw['env'],{'PATH':'/usr/bin:/bin','LC_ALL':'C','LANG':'C','TZ':'UTC'})
  self.assertEqual(result['stdout_sha256'],C.sha(b'a(sb) 0\n'));self.assertIsNotNone(self.children[0].returncode)
 def test_both_fixed_objects_and_three_property_signatures_have_native_shapes(self):
  for unit in G.SERVICE_ARRAY_OBJECTS:
   for key in ('EnvironmentFiles','ExecStartPre','ExecStartPost'):
    with self.subTest(unit=unit,key=key):
     raw='a(sb) 0\n'if key=='EnvironmentFiles'else'a(sasbttttuii) 0\n'
     result=self.invoke('import sys;sys.stdout.write('+repr(raw)+')',unit,key)
     self.assertEqual(result['stdout'],raw);self.assertEqual(self.calls[0][0][-1],key)
     self.assertEqual(self.calls[0][0][-3],G.SERVICE_ARRAY_OBJECTS[unit])
 def test_other_unit_property_or_bus_action_rejects_before_spawn(self):
  for unit,key in (('old-main.service','EnvironmentFiles'),('quant-fabric-autonomy-sleep-wake.service','ExecStart'),
                   ('quant-fabric-autonomy-sleep-wake.service','SetUnitProperties')):
   with patch.object(G.subprocess,'Popen')as spawn:
    with self.assertRaisesRegex(C.Denied,'fixed_bus_property_only'):G.busctl_array(C,unit,key)
    spawn.assert_not_called()
 def test_nonzero_or_stderr_warning_real_children_reject(self):
  for code in ('import sys;sys.stdout.write("a(sb) 0\\n");sys.exit(1)',
               'import sys;sys.stdout.write("a(sb) 0\\n");sys.stderr.write("warning\\n")'):
   with self.assertRaisesRegex(C.Denied,'busctl_failed'):self.invoke(code)
   self.assertIsNotNone(self.children[0].returncode)
 def test_real_stdout_or_stderr_overflow_stops_and_reaps_local_readonly_child(self):
  for stream in ('stdout','stderr'):
   with self.assertRaisesRegex(C.Denied,'busctl_output_bound'):
    self.invoke('import sys,time;sys.'+stream+'.write("x"*20000);sys.'+stream+'.flush();time.sleep(30)')
   self.assertIsNotNone(self.children[0].returncode)
 def test_real_stalled_child_has_monotonic_deadline_and_is_reaped(self):
  start=time.monotonic()
  with self.assertRaisesRegex(C.Denied,'busctl_timeout'):self.invoke('import time;time.sleep(30)')
  self.assertLess(time.monotonic()-start,8);self.assertIsNotNone(self.children[0].returncode)
class Publication(unittest.TestCase):
 def test_current_schedule_dropin_is_exact_observed_business_timer_source(self):
  raw=b'[Timer]\nOnUnitActiveSec=\nOnUnitActiveSec=30min\nRandomizedDelaySec=60\n'
  path='/etc/systemd/system/quant-fabric-worker-immunity-monitor.timer.d/v7-schedule.conf'
  self.assertIn((path,69,'0a74ba374f201932025196b62b4ea4d591a9824ec295285847d0f836186efc05'),G.MAIN_TRIGGER_POLICY['files'])
  self.assertEqual(C.sha(raw),'0a74ba374f201932025196b62b4ea4d591a9824ec295285847d0f836186efc05')
  self.assertEqual(G.MAIN_TRIGGER_POLICY['loaded_units']['quant-fabric-worker-immunity-monitor.timer']['DropInPaths'],path)
 def test_production_source_hashes_and_pins_unchanged(self):
  self.assertEqual(C.sha((BASE/'tools/r51_root_preclaim.py').read_bytes()),'3b18c2665b02ec87029159689e46256afde8bdbcf3c4379b75100ad648835658')
  self.assertEqual(C.sha((BASE/'tools/r51_main_cas.py').read_bytes()),'18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38')
  expected={'INDEX_SHA':'89cf26412cfdf51c70a612d1acc8964846a962856afce54ee6e54985b2811534',
    'ORIGINAL_SHA':'870304f3fe8858971ba9c5abfb2bb346ee148031542e4f8de1eb5d5a91b6b15b',
    'CHECKPOINT_SHA':'21ea460cdc30d3cd473b481c5cc3774f7b413c9d888c60f488036cebb055510e'}
  self.assertEqual(PRODUCTION_CAS_PINS,expected)
  self.assertEqual({k:getattr(C,k)for k in expected},expected)
  self.assertEqual(G.CAS_SHA,'18b623991655905271aa0f6ff53cbc85a203352a557e015acd710b01f22a6e38')
  self.assertEqual(G.ROOT_IDENTITY_SOURCE_SHA,'56ce5aa5ebaa3db29daa0c9dd53f7cb1302d6fd7ab8df9b36d42d8e268ed82de')
  self.assertEqual(G.MAIN_TRIGGER_POLICY['source_sha256'],['c5ac5633fff0ebab72efda8ce875a3bc18a82d5c8a223f5574f7a0f879610acf','c35c6be89ee856fce45587dce5da79d0c1e8f9ec22749518ab19701ea5424479',
   '5479525f07468da61bb74a160279ce81c3e1d9950255683f21ca8546a6862b43',
   '6390dde88d781451048953edb2f83d545f401b5643181d10b561b9942ae01ade',
   '4bce8a91f2fecb1cc9bb8192955444517c8e7a1cea1652228a5c45b53ea82f52'])
  self.assertEqual(G.PINS['historical_control_supplement'],('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R46_HANDOFF_SOURCE_CUSTODY/SOURCE_AUDIT_SUPPLEMENT.json',
   11177,'cb034b4eb12c1b452b84ef65be04caa5e163d743dbdb4ccc5387878df879dbd5'))
if __name__=='__main__':unittest.main(verbosity=2)
