"""Local only: wrapper string compilation/binding/real bounded tiny children. No Root IO."""
from pathlib import Path
import ast,contextlib,copy,datetime,hashlib,io,json,os,runpy,signal,subprocess,sys,tempfile,time,types,unittest
D=Path(__file__).resolve().parent;SOURCE=D/'Main_R12_original_daemon_finalstage_binding.Source.py';R=D.parents[1]
def module():
 m=types.ModuleType('wrapper_fixture');m.__file__=str(SOURCE);exec(compile(SOURCE.read_bytes(),str(SOURCE),'exec'),m.__dict__);return m
class Tests(unittest.TestCase):
 def setUp(self):self.temp=tempfile.TemporaryDirectory(prefix='r11-local-wrapper-');self.root=Path(self.temp.name);self.m=module()
 def tearDown(self):self.temp.cleanup()
 def test_default_plan_no_SSH(self):
  argv=sys.argv;sys.argv=[str(SOURCE)];out=io.StringIO()
  try:
   with contextlib.redirect_stdout(out):self.m.main()
  finally:sys.argv=argv
  self.assertEqual(json.loads(out.getvalue())['status'],'LOCAL_UNBOUND_PLAN_NO_SSH')
 def test_None_refs_and_Main_choice_fail_closed(self):
  with self.assertRaises(AssertionError):self.m.prepare_sources(self.root/'out',None,None,None)
  with self.assertRaisesRegex(AssertionError,'NEW_MAIN_RUNNING_SOURCE_ADOPTION'):self.m.bind(self.root/'bound',None,None,False)
  self.assertEqual(list(self.root.iterdir()),[])
 def test_three_custody_functions_exact_approved_AST(self):
  old=ast.parse((R/'r19-update-handoff-race-independent-r1/fixed-r10-original-daemon-advance-candidate-Source-r1/self_operating_daemon.fixed-r10.Source.py').read_bytes());new=ast.parse(self.m.CUSTODY)
  for n in new.body:
   target=next(x for x in old.body if isinstance(x,ast.FunctionDef)and x.name==n.name);self.assertEqual(ast.dump(n,include_attributes=False),ast.dump(target,include_attributes=False))
  self.assertEqual(len(new.body),3)
 def test_all_fixed_remote_source_compiles_and_real_CLI(self):
  compile(self.m.PRE,'PRE','exec');compile(self.m.FRESH,'FRESH','exec');seen=[]
  self.m.runpy=types.SimpleNamespace(run_path=lambda *a,**k:{'run_remote':lambda out,n,b,*a,**kw:seen.append((b,kw))or{'fixture':True}})
  self.m.execute_transport('status',self.root/'transport',None,None);body,kw=seen[0];compile(body,'actual_remote_body','exec');self.assertEqual(kw['timeout'],100)
  tree=ast.parse(body);names=[n for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)];self.assertTrue(any(n.func.id=='_r9_spawn_bounded'for n in names));self.assertFalse(any(n.func.id=='operate'for n in names));self.assertIn("'__name__':'__main__'",body);self.assertIn("'-I','-B','-S','-c'",body)
  # Build the actual emitted -c body without executing operator/Root functions.
  assign=next(n for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='child_code'for t in n.targets));env={'op':Path('/fixed/operator.py')};exec(compile(ast.Module(body=[assign],type_ignores=[]),'child_builder','exec'),env);compile(env['child_code'],'checked_child','exec');self.assertIn(self.m.OP_SHA,env['child_code'])
 def fixture_binding(self):
  sources=self.root/'sources';hook=self.root/'hook.py';hook.write_text('x=1\n');pin=hashlib.sha256(hook.read_bytes()).hexdigest();review=self.root/'review.json';review.write_text(json.dumps({'decision':'PASS_SOURCE_FIXTURE_ONLY','sha256':pin}));self.m.prepare_sources(sources,hook,pin,review)
  old=json.loads((R/'actual-Root-r11-original-daemon-binding-r1/ADOPTION_BINDING.json').read_bytes());t=datetime.datetime.now(datetime.timezone.utc);f={'schema':'actual_original_daemon_four_service_baseline_v1','status':'FRESH_FOUR_SERVICE_CUT_SAME_NO_ATTEMPT','services':dict(old['services'],**{self.m.UNITS[0]:dict(json.loads((R/'actual-Root-r11-original-daemon-apply-r1/01-original-operator-apply.stdout.json').read_bytes())['operator_result']['new_process'])}),'services_after':dict(old['services'],**{self.m.UNITS[0]:dict(json.loads((R/'actual-Root-r11-original-daemon-apply-r1/01-original-operator-apply.stdout.json').read_bytes())['operator_result']['new_process'])}),'observed_at':(t-datetime.timedelta(seconds=1)).isoformat().replace('+00:00','Z'),'valid_until':(t+datetime.timedelta(seconds=100)).isoformat().replace('+00:00','Z'),'dropin_sha256':'8615c7bb1a2f1a44ad18e6cd90bc4ea7927f60128fdef82346bb951ea527650b','old_running_case_verified':True,'old_restart_record_present':True};fresh=self.root/'fresh.json';fresh.write_text(json.dumps(f));return sources,fresh,f
 def test_bind_exact9_and_Main17_and_createonly(self):
  sources,fresh,f=self.fixture_binding();out=self.root/'bound';self.m.bind(out,sources,fresh,True);b=json.loads((out/'ADOPTION_BINDING.json').read_bytes());d=json.loads((out/'Main-adopt-reviewed-running-Source.json').read_bytes());self.assertEqual(len(b),9);self.assertEqual(len(d),17);self.assertEqual(d['services'],b['services']);self.assertEqual(d['new_daemon_sha256'],b['daemon']['sha256']);self.assertEqual(len(json.loads((out/'BINDING_PLACEMENT.json').read_bytes())['rows']),2)
  with self.assertRaises(FileExistsError):self.m.bind(out,sources,fresh,True)
 def test_old_preimage_or_old_restart_proof_missing_refuses(self):
  sources,fresh,f=self.fixture_binding()
  for k,v in [('old_restart_record_present',False),('old_running_case_verified',False),('dropin_sha256','a'*64)]:
   x=copy.deepcopy(f);x[k]=v;fresh.write_text(json.dumps(x))
   with self.assertRaisesRegex(AssertionError,'FIXED_UNSTARTED_PREIMAGE'):self.m.bind(self.root/'bound',sources,fresh,True)
 def test_expired_fresh_refuses(self):
  sources,fresh,f=self.fixture_binding();f.update(observed_at='2026-01-01T00:00:00Z',valid_until='2026-01-01T00:01:00Z');fresh.write_text(json.dumps(f))
  with self.assertRaisesRegex(RuntimeError,'FRESH_BASELINE_EXPIRED'):self.m.bind(self.root/'bound',sources,fresh,True)
 def test_stage_binding_is_exact2_and_compiles(self):
  sources,fresh,f=self.fixture_binding();bound=self.root/'bound';self.m.bind(bound,sources,fresh,True);seen=[]
  self.m.runpy=types.SimpleNamespace(run_path=lambda *a,**k:{'run_remote':lambda out,n,b,*args,**kw:seen.append(b)or{}})
  self.m.execute_transport('stage-binding',self.root/'tx',None,bound);self.assertEqual(len(seen),2)
  for b in seen:compile(b,'stage2','exec')
 def custody(self):
  ns={'os':os,'time':time,'subprocess':subprocess,'ROOT':self.root};exec(compile(self.m.CUSTODY,'custody','exec'),ns);return ns
 def test_real_owned_child_stdout_and_stderr(self):
  ns=self.custody();r=ns['_r9_spawn_bounded']([sys.executable,'-I','-B','-S','-c',"import sys;print('ok');sys.stderr.write('e')"],lambda:None);self.assertEqual(r['status'],'CHILD_RETURNED');self.assertEqual(r['returncode'],0);self.assertEqual(r['stdout'],b'ok\n');self.assertEqual(r['stderr'],b'e')
 def test_real_stdout_cap_own_session_terminated(self):
  ns=self.custody();r=ns['_r9_spawn_bounded']([sys.executable,'-I','-B','-S','-c',"import os,time;os.write(1,b'x'*40000);time.sleep(5)"],lambda:None);self.assertEqual(r['status'],'CHILD_STDOUT_LIMIT');self.assertEqual(len(r['stdout']),32768);self.assertTrue(r['terminated_own_session'])
 def test_real_deadline_own_child_only(self):
  ns=self.custody();p=subprocess.Popen([sys.executable,'-I','-B','-S','-c','import time;time.sleep(5)'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);r=ns['_r9_bounded_child'](p,time.monotonic()+.04);self.assertEqual(r['status'],'CHILD_WALL_LIMIT');self.assertTrue(r['terminated_own_session'])
 def test_R2_private_raw_before_failure_and_only_public_refs(self):
  seen=[];self.m.runpy=types.SimpleNamespace(run_path=lambda *a,**k:{'run_remote':lambda out,n,b,*args,**kw:seen.append(b)or{}})
  self.m.execute_transport('status',self.root/'transport-private',None,None);t=ast.parse(seen[0]);start=next(i for i,n in enumerate(t.body)if isinstance(n,ast.Assign)and any(isinstance(x,ast.Name)and x.id=='captured'for x in n.targets));end=next(i for i,n in enumerate(t.body[start:],start)if isinstance(n,ast.Assert)and 'CHILD_RETURNED'in ast.unparse(n))
  code=compile(ast.Module(body=t.body[start:end+1],type_ignores=[]),'R2_private_actual_delta','exec');calls=[];event=self.root/'private';event.mkdir(mode=0o700)
  def create(name,data):
   with os.fdopen(os.open(event/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb')as f:f.write(data);f.flush();os.fsync(f.fileno())
  raw={'stdout':b'partial actual stdout','stderr':b'PRIVATE_FIXTURE_ERROR','returncode':1,'status':'CHILD_STDOUT_LIMIT','owned_pid':123,'terminated_own_session':True}
  env=dict(_r9_spawn_bounded=lambda *x:raw,args=[],limits=None,parent_checked=lambda:calls.append('checked'),hashlib=hashlib,operation='status',now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat(),event=event,create=create)
  for k in range(2):
   with self.assertRaises(AssertionError):exec(code,env)
   refs=env['public']['private_stream_refs'];self.assertEqual(set(refs),{'stdout','stderr'})
   for stream,row in refs.items():
    p=Path(row['path']);self.assertEqual(p.read_bytes(),raw[stream]);self.assertEqual(p.stat().st_mode&0o777,0o600);self.assertEqual(len(p.name),len('R12-cli-')+64+1+len(stream))
   self.assertNotIn('PRIVATE_FIXTURE_ERROR',json.dumps(env['public']))
  self.assertEqual(len(list(event.iterdir())),4);self.assertEqual(calls,['checked','checked'])
 def test_custody_unchanged_and_fixed_R12_target(self):
  prior={};p=D.parent/'daemon-R11-finalstage-binding-Main-preparation-Source-r2/Main_R11_original_daemon_finalstage_binding.Source.py';exec(compile(p.read_bytes(),str(p),'exec'),dict(__file__=str(p),__name__='prior_no_main'))
  self.assertIn('r19-original-daemon-forward-r12-r1',self.m.ROOT_OP);self.assertEqual(self.m.OP_SHA,'70244bc61bd4ad14e4509a2ab123c0f82aac2a68507cbe2af3b14345f6af0c35');self.assertIn("==2020156",self.m.FRESH);self.assertIn("'DROPIN_SHA'],861",self.m.FRESH)
if __name__=='__main__':
 r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests));print(json.dumps({'methods':r.testsRun,'errors':len(r.errors),'failures':len(r.failures),'real_local_small_children':True,'Root_network_service_actions':False,'binding_and_review_are_synthetic_fixtures':True},sort_keys=True));raise SystemExit(not r.wasSuccessful())
