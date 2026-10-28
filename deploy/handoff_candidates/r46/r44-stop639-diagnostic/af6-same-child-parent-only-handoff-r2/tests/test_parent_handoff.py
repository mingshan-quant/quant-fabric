"""Synthetic orchestration and actual fixed-code seams; no host/network commands."""
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
import ast,importlib.util,json,sys,tempfile,unittest
HERE=Path(__file__).resolve().parents[1]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
H=load('handoff',HERE/'source/parent_handoff.py')
G=load('generator',HERE/'generate_fixed.py')

class Fake:
 def __init__(self,root,fail=None):self.root=root;self.fail=fail;self.calls=[];self.stops=self.starts=0
 def mark(self,name):
  self.calls.append(name)
  if self.fail==name:raise ValueError('synthetic_'+name)
 def lock(self):return nullcontext()
 def exists(self):return(self.root/'intent').exists()
 def before(self):self.mark('before');return {'child':(3209920,173023173),'ledger':'same'}
 def prepare_wrapper(self):self.mark('wrapper')
 def intent(self,v):self.mark('intent');(self.root/'intent').write_text(json.dumps(v))
 def before_stop(self,v):self.mark('same_child_and_ledger_before_stop')
 def stop_once(self):self.stops+=1;self.mark('stop')
 def wait_absent(self):self.mark('old_parent_absent')
 def after_stop(self,v):self.mark('full_history_and_child_after_stop');return v
 def start_intent(self,v):self.mark('start_intent')
 def before_start(self,v):self.mark('full_fresh_tail_before_start')
 def start_once(self):self.starts+=1;self.mark('start')
 def submitted(self,v):self.mark('submitted');return {'RUNNING_claimed':False}
 def failure(self,kind):(self.root/'failure').write_text(kind)

class Orchestration(unittest.TestCase):
 def setUp(self):self.t=tempfile.TemporaryDirectory(dir=HERE/'tmp');self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
 def test_success_exact_order_and_no_running_claim(self):
  b=Fake(self.root);self.assertFalse(H.once(b)['RUNNING_claimed'])
  self.assertEqual((b.stops,b.starts),(1,1));self.assertEqual(b.calls,['before','wrapper','intent','same_child_and_ledger_before_stop','stop','old_parent_absent','full_history_and_child_after_stop','start_intent','full_fresh_tail_before_start','start','submitted'])
 def test_default_none_no_backend_operations(self):
  with patch.object(H,'RootBackend')as ctor:
   with self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):H.run(None,None,None,None)
   ctor.assert_not_called()
 def test_repeat_after_success_is_query_only(self):
  H.once(Fake(self.root));b=Fake(self.root)
  with self.assertRaisesRegex(ValueError,'QUERY_ONLY'):H.once(b)
  self.assertEqual((b.stops,b.starts),(0,0))
 def test_restart_after_stop_unknown_no_retry(self):
  b=Fake(self.root,'stop')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(1,0));self.assertTrue((self.root/'failure').exists())
  again=Fake(self.root)
  with self.assertRaises(ValueError):H.once(again)
  self.assertEqual((again.stops,again.starts),(0,0))
 def test_start_unknown_never_relaunches(self):
  b=Fake(self.root,'start')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(1,1))
  with self.assertRaises(ValueError):H.once(Fake(self.root))
 def test_child_or_ledger_change_before_stop_no_actuator(self):
  b=Fake(self.root,'same_child_and_ledger_before_stop')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(0,0))
 def test_old_parent_not_gone_no_new_parent(self):
  b=Fake(self.root,'old_parent_absent')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(1,0))
 def test_history_or_child_change_after_stop_no_start(self):
  b=Fake(self.root,'full_history_and_child_after_stop')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(1,0))
 def test_expired_full_sample_tail_no_start(self):
  b=Fake(self.root,'full_fresh_tail_before_start')
  with self.assertRaises(ValueError):H.once(b)
  self.assertEqual((b.stops,b.starts),(1,0))

class FixedSource(unittest.TestCase):
 def inputs(self):return {'controller_manifest':(HERE/'original/CONTROLLER_MANIFEST.json').read_bytes(),'controller_custody':(HERE/'original/CONTROLLER_CUSTODY.json').read_bytes(),'action':'EXACT_AF6_PARENT_HANDOFF_ONCE'}
 def test_default_generator_missing_input_refuses(self):
  for v in(None,{},dict(self.inputs(),extra=True)):
   with self.assertRaises(ValueError):G.generate(v)
 def test_wrong_custody_or_manifest_refuses(self):
  for key in ('controller_manifest','controller_custody'):
   v=self.inputs();v[key]+=b'\n'
   with self.assertRaisesRegex(ValueError,'PIN'):G.generate(v)
 def test_real750_752_source_generation_compiles_without_execution(self):
  out=G.generate(self.inputs())
  for name,raw in out.items():
   if name.endswith('.py'):compile(raw,name,'exec')
  self.assertIn(b'184a726b',out['source/ordinary_context.py'])
  self.assertIn(b'proof_pins',out['driver.py']);self.assertIn(b"'proof_pins':None",out['driver.py'])
  self.assertNotIn(b'--launch-fixed',out['driver.py'])
 def test_generated_only_context_constants_change(self):
  raw=(HERE/'source/ordinary_context.py').read_bytes();new=G.generate(self.inputs())['source/ordinary_context.py']
  def functions(b):return {n.name:ast.dump(n,include_attributes=False)for n in ast.parse(b).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
  self.assertEqual(functions(raw),functions(new))
 def test_original_stage_wrapper_verifies_both_full27_and_new_source(self):
  out=G.generate(self.inputs());p={};exec(compile(out['source/ordinary_context.py'],'context','exec'),p)
  P=NS(**p);m={};exec(compile(out['source/ordinary_stages.py'],'stages','exec'),m)
  wrapper=m['wrapper_bytes'](P);compile(wrapper,'physical_wrapper','exec')
  self.assertIn(H.NEW_HEAD.encode(),wrapper);self.assertIn(b'62c387ea',wrapper)
  self.assertIn(b'assert len(ef)==27',wrapper);self.assertIn(b'assert len(files)==27',wrapper)
 def test_original749_751_caps_bindings_and_source_pins(self):
  a=json.loads((HERE/'original/ROOT749.json').read_bytes());f=(HERE/'original/PARENT751.unit.txt').read_bytes()
  self.assertEqual(G.pin(f),H.FRAGMENT_PIN);self.assertEqual(a['parent']['birth'],H.PARENT_BIRTH)
  argv=a['intent']['argv'];self.assertIn('--property=MemoryMax=134217728',argv);self.assertIn('--property=CPUQuota=25%',argv)
  self.assertEqual(len([s for s in argv if s.startswith('--property=BindReadOnlyPaths=')]),1)
  self.assertEqual(f.count(b'BindReadOnlyPaths='),2);self.assertEqual(argv[-1],str(H.OLD_WRAPPER))
 def test_no_cold_refresh_zero_history_override_or_DB_writer(self):
  raw=(HERE/'source/parent_handoff.py').read_bytes();tree=ast.parse(raw)
  attributes={n.func.attr for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)}
  self.assertFalse({'_preflight','start_or_resume','proof_bundle','loaded_sample','zero_target','execute','commit','rollback'}&attributes)
  self.assertIn('_isolated_history_guard',attributes);self.assertIn('target_runtime',attributes)
  self.assertIn(b'RootProvider.target_runtime',raw)
 def test_original_runtime_view_has_no_cold_TTL_branch(self):
  # Actual pinned provider method: TTL call lives only under native_slot.
  raw=(HERE/'original/keyless_test_incident_root_source_v1.py').read_bytes()
  self.assertEqual(G.pin(raw),{'bytes':83082,'sha256':'6adbc4539da627a9ebd49d05132d755a80a8cf863e8790861bc43fbe3d7098b8'})
  tree=ast.parse(raw)
  method=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='target_runtime')
  branches=[n for n in ast.walk(method)if isinstance(n,ast.If)and any(isinstance(k,ast.Call)and isinstance(k.func,ast.Attribute)and k.func.attr=='_preflight'for k in ast.walk(n))]
  self.assertEqual(len(branches),1);self.assertEqual(ast.unparse(branches[0].test),"stage == 'native_slot'")

class Actuators(unittest.TestCase):
 def backend(self):
  b=object.__new__(H.RootBackend);b.P=NS(PARENT='qf-native-supervisor.service',pin=G.pin);b.stopped=b.started=False;b.logs=[]
  b.write=lambda n,v:b.logs.append((n,v));b.argv=json.loads((HERE/'original/ROOT749.json').read_bytes())['intent']['argv'][:-1]+[str(H.WRAPPER)]
  return b
 def test_real_backend_stop_only_original_parent_once(self):
  b=self.backend()
  with patch.object(H.subprocess,'run',return_value=NS(returncode=0,stdout=b'',stderr=b''))as run:
   b.stop_once()
   self.assertEqual(run.call_args.args[0],['/usr/bin/systemctl','stop','qf-native-supervisor.service'])
   with self.assertRaises(ValueError):b.stop_once()
   self.assertEqual(run.call_count,1)
 def test_stop_exception_is_not_retried(self):
  b=self.backend()
  with patch.object(H.subprocess,'run',side_effect=TimeoutError)as run:
   with self.assertRaises(TimeoutError):b.stop_once()
   with self.assertRaises(ValueError):b.stop_once()
   self.assertEqual(run.call_count,1)
 def test_start_unknown_is_not_retried(self):
  b=self.backend();b.stopped=True
  with patch.object(H.subprocess,'run',return_value=NS(returncode=1,stdout=b'',stderr=b'unknown'))as run:
   with self.assertRaises(ValueError):b.start_once()
   with self.assertRaises(ValueError):b.start_once()
   self.assertEqual(run.call_count,1);self.assertEqual(run.call_args.args[0],b.argv)
 def test_start_before_parent_stop_rejected(self):
  b=self.backend()
  with patch.object(H.subprocess,'run')as run:
   with self.assertRaises(ValueError):b.start_once()
   run.assert_not_called()

@dataclass
class Limits:
 memory_bytes:int=768*1024**2
 cpu_millis:int=500
 pids:int=64

class ActualParentMethod(unittest.TestCase):
 def setUp(self):
  self.u={'LoadState':'loaded','ActiveState':'active','SubState':'running','MainPID':str(H.PARENT_PID),'ControlPID':'0',
   'MemoryMax':'134217728','MemoryLimit':'134217728','MemorySwapMax':'0','TasksMax':'32','NoNewPrivileges':'yes',
   'Restart':'no','Transient':'yes','DropInPaths':'','FragmentPath':str(H.FRAGMENT)}
  self.birth=H.PARENT_BIRTH;self.members={H.PARENT_PID};self.limits=[]
  self.env=b'PATH=/usr/bin:/bin\0LANG=C.UTF-8\0PYTHONDONTWRITEBYTECODE=1\0PYTHONPATH=/opt/quant-fabric/06_services/research-executor-v1/releases/'+H.OLD_HEAD.encode()+b'\0'
  python='/opt/quant-fabric/06_services/freqtrade/venv/bin/python'
  def proc(path):
   if path.name=='environ':return self.env
   self.assertEqual(path.name,'cmdline');return python.encode()+b'\0-B\0-m\0executor.freqtrade_native_supervisor\0--supervise-fixed\0'
  def native(c,limits,runner):
   self.limits.append(limits);return NS(_cgroup=lambda pid,group:self.assertEqual((pid,group),(H.PARENT_PID,'/system.slice/qf-native-supervisor.service')))
  self.b=object.__new__(H.RootBackend);self.b.P=NS(PARENT='qf-native-supervisor.service',R=Path('/opt/quant-fabric'),consumer=lambda x:None,read=lambda *a,**k:b'fixed')
  self.b.M=NS(PYTHON=python);self.b.native=NS(limits=Limits())
  self.b.x=NS(P=NS(_unit=lambda n:dict(self.u),_birth=lambda p:self.birth,_cgroup_members=lambda n:self.members,
   _proc_read=proc,_native_read_command=lambda *a,**k:None),N=NS(NativeSupervisor=native))
 def test_actual_method_exact_parent_and_kernel_cap(self):
  self.assertEqual(self.b.parent()['birth'],H.PARENT_BIRTH)
  self.assertEqual(self.limits,[Limits(memory_bytes=128*1024**2,cpu_millis=250,pids=32)])
 def test_changed_birth_is_not_old_parent(self):
  self.birth+=1
  with self.assertRaisesRegex(ValueError,'IDENTITY'):self.b.parent()
 def test_extra_process_is_not_admitted_as_parent(self):
  self.members.add(999999)
  with self.assertRaisesRegex(ValueError,'PARENT_ONLY'):self.b.parent()
 def test_actual_unit_cap_namespace_source_deviations_refuse(self):
  for key,value in (('MemoryMax','268435456'),('MemorySwapMax','1'),('TasksMax','64'),('NoNewPrivileges','no'),('DropInPaths','/unknown.conf')):
   with self.subTest(key=key):
    old=self.u[key];self.u[key]=value
    with self.assertRaisesRegex(ValueError,'PROPERTIES'):self.b.parent()
    self.u[key]=old
 def test_other_source_environment_refused(self):
  self.env=self.env.replace(H.OLD_HEAD.encode(),H.NEW_HEAD.encode())
  with self.assertRaisesRegex(ValueError,'ENVIRONMENT'):self.b.parent()

 def clock(self):
  state=[0.0]
  def sleep(seconds):state[0]+=seconds
  return state,patch.object(H.time,'monotonic',side_effect=lambda:state[0]),patch.object(H.time,'sleep',side_effect=sleep)
 def test_short_reader_then_original_singleton_acquired(self):
  state,mono,sleep=self.clock();seen=[]
  def members(unit):
   answer={H.PARENT_PID,999999}if len(seen)<2 else{H.PARENT_PID};seen.append(answer);return answer
  self.b.x.P._cgroup_members=members
  with mono,sleep,patch.object(H.subprocess,'run')as run:
   self.assertEqual(self.b.parent()['birth'],H.PARENT_BIRTH);run.assert_not_called()
  self.assertEqual(len(seen),3);self.assertAlmostEqual(state[0],.1)
 def test_persistent_extra_refused_within_three_seconds(self):
  state,mono,sleep=self.clock();self.members.add(999999)
  with mono,sleep,patch.object(H.subprocess,'run')as run:
   with self.assertRaisesRegex(ValueError,'EXACT_PARENT_ONLY_DEADLINE'):self.b.parent()
   run.assert_not_called()
  self.assertLessEqual(state[0],3.0);self.assertGreaterEqual(state[0],3.0)
 def test_parent_birth_changes_during_acquisition_immediate_refusal(self):
  state,mono,sleep=self.clock()
  def members(unit):self.birth+=1;return{H.PARENT_PID}
  self.b.x.P._cgroup_members=members
  with mono,sleep,patch.object(H.subprocess,'run')as run:
   with self.assertRaisesRegex(ValueError,'BIRTH_DURING_ACQUISITION'):self.b.parent()
   run.assert_not_called()
  self.assertEqual(state[0],0)
 def test_singleton_read_completes_after_deadline_refused(self):
  state,mono,sleep=self.clock()
  def members(unit):state[0]+=3.01;return{H.PARENT_PID}
  self.b.x.P._cgroup_members=members
  with mono,sleep:
   with self.assertRaisesRegex(ValueError,'EXACT_PARENT_ONLY_DEADLINE'):self.b.parent()
  self.assertEqual(self.limits,[])
 def test_abnormal_missing_parent_or_bad_member_refuses_immediately(self):
  for members in(set(),{999999},{H.PARENT_PID,'999999'},[H.PARENT_PID]):
   state,mono,sleep=self.clock();self.members=members
   with self.subTest(members=members),mono,sleep:
    with self.assertRaisesRegex(ValueError,'EXACT_PARENT_ONLY_ABNORMAL'):self.b.parent()
   self.assertEqual(state[0],0)
 def test_member_read_error_is_not_retried(self):
  state,mono,sleep=self.clock();calls=[]
  def members(unit):calls.append(unit);raise OSError('synthetic proc failure')
  self.b.x.P._cgroup_members=members
  with mono,sleep:
   with self.assertRaises(OSError):self.b.parent()
  self.assertEqual(len(calls),1);self.assertEqual(state[0],0)
 def test_cross_version_work_same_and_new_physical_stage(self):
  self.assertEqual(H.WORK_NAME,'R44_AF6_SAME_CHILD_PARENT184_HANDOFF_ONCE')
  self.assertIn(b'R44_AF6_PARENT184_FIXED_HANDOFF_STAGE_R2',(HERE/'driver.py').read_bytes())
  self.assertIn(b'M.tail(P,self.started_at,self.clock_at)',(HERE/'source/parent_handoff.py').read_bytes())

if __name__=='__main__':unittest.main(verbosity=2)
