"""Inert Node-only fault boundary; no Loop implementation, FT or registration.
R runner_context/loaded are injected only to force this exception boundary.
Root's separate ARM E1 harness covers the real unpatched R/S composition.
"""
from pathlib import Path
import importlib.util,json,os,subprocess,sys,tempfile,unittest,hashlib
from unittest.mock import patch
ROOT=Path(os.environ.get('QF_REFUSAL_TEST_SOURCE_ROOT',Path(__file__).resolve().parents[1]))
AFTER=Path(os.environ.get('QF_REFUSAL_TEST_NODE_AFTER',ROOT/'producer/node_runtime_v1.py'))
sys.path[:0]=[str(ROOT),str(ROOT/'core/producer'),str(ROOT/'core/runner'),str(ROOT/'producer')]
import supply_core as S
from qf.research import runtime_context_v1 as R
spec=importlib.util.spec_from_file_location('node_refusal_inert',AFTER);N=importlib.util.module_from_spec(spec);spec.loader.exec_module(N)
LOADED={'source_commit':'c'*40,'source_tag':'r53-mini-inert-refusal','manifest_sha256':'d'*64,'engine_image':N.LOCAL_IMAGE,'loaded_files':{}}
class Refusal(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.item=self.root/'items/1';self.item.mkdir(parents=True)
  for name in('runner.stdout.txt','runner.stderr.txt'):(self.item/name).write_bytes(b'')
  self.job={'item':'1','param_id':'INERT','candidate_hash':'a'*64,'attempt_id':'b'*64,'status':'RESEARCHING','pid':99999999,'born':1.0}
  self.save();self.patcher=patch.object(R,'loaded_execution',return_value=LOADED);self.patcher.start();self.addCleanup(self.patcher.stop)
 def save(self):S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job]}})
 def make(self,reason='local_resource_admission_wait:CPU_TARGET_BUSY'):
  # Fresh independent child: only actual S lock/fsync/exclusive writer is used.
  program="""import importlib.util,json,os,pathlib,sys,types
from unittest.mock import patch
sys.path[:0]=json.loads(sys.argv[1]);root=pathlib.Path(sys.argv[2])
import supply_core as S,psutil
from producer import runtime_context_v1 as R
sp=importlib.util.spec_from_file_location('node_refusal_child',sys.argv[3]);N=importlib.util.module_from_spec(sp);sp.loader.exec_module(N)
state=json.loads((root/'state/continuation.json').read_bytes());job=state['supply']['jobs'][0];job.update(pid=os.getpid(),born=psutil.Process().create_time());S.atomic(root/'state/continuation.json',state)
os.environ['QF_JOB_ATTEMPT']=job['attempt_id']
loop=types.SimpleNamespace(_local_job_binding=lambda r,j:None,_local_runtime=lambda r:(R,object()))
with patch.dict(sys.modules,loop=loop),patch.object(N,'_inside_local_check'),patch.object(R,'loaded_execution',return_value=json.loads(sys.argv[4])),patch.object(R,'runner_context',side_effect=BlockingIOError(sys.argv[5])):
 try:code=N._inside_worker(root,'1')
 except BlockingIOError:code=23
print('INERT_ONLY optimize='+str(sys.flags.optimize)+' code='+str(code),flush=True)
raise SystemExit(code)
"""
  argv=[sys.executable,'-I','-B',*['-O']*sys.flags.optimize,'-c',program,json.dumps(sys.path),str(self.root),str(AFTER),json.dumps(LOADED),reason]
  result=subprocess.run(argv,capture_output=True,timeout=15)
  self.job=json.loads((self.root/'state/continuation.json').read_bytes())['supply']['jobs'][0]
  if os.environ.get('QF_REFUSAL_TEST_EVIDENCE'):
   evidence=Path(os.environ['QF_REFUSAL_TEST_EVIDENCE'])/self._testMethodName;evidence.mkdir(parents=True)
   for name,raw in(('stdout',result.stdout),('stderr',result.stderr)):(evidence/name).write_bytes(raw)
   (evidence/'COMMAND.json').write_text(json.dumps({'argv':argv,'exit_code':result.returncode,'pid':self.job['pid'],'born':self.job['born'],'scope':'INERT Node exception boundary; R runner_context/loaded and Loop are explicit mocks; actual S lock/fsync/exclusive and real process exit'},sort_keys=True)+'\n')
   path=self.item/'worker_refusal.json'
   if path.exists():(evidence/'worker_refusal.json').write_bytes(path.read_bytes())
  self.assertIn(('optimize='+str(sys.flags.optimize)).encode(),result.stdout)
  return result
 def test_real_child_resource_refusal_and_none_recovery(self):
  self.assertEqual(self.make().returncode,75)
  for code in(75,None):
   value=N.local_worker_refusal(self.root,self.job,code);raw=(self.item/'worker_refusal.json').read_bytes();self.assertEqual(value['receipt_sha256'],hashlib.sha256(raw).hexdigest());self.assertEqual(value['pid'],self.job['pid']);self.assertEqual(value['born'],self.job['born']);self.assertEqual(value['kind'],'LOCAL_RESOURCE_NO_EXECUTION')
  self.assertEqual(set(p.name for p in self.item.iterdir()),{'runner.stdout.txt','runner.stderr.txt','worker_refusal.json'})
 def test_reserved_child_waits_on_actual_research_lock_before_admission(self):
  import concurrent.futures,time
  with concurrent.futures.ThreadPoolExecutor(max_workers=1)as pool:
   with S.lock(self.root/'state/.core-research.lock'):
    future=pool.submit(self.make)
    time.sleep(.5)
    self.assertFalse(future.done(),'lock contention must not turn into an unknown execution')
    self.assertFalse((self.item/'worker_refusal.json').exists())
   self.assertEqual(future.result(timeout=15).returncode,75)
  self.assertEqual(N.local_worker_refusal(self.root,self.job,75)['reason'],
                   'local_resource_admission_wait:CPU_TARGET_BUSY')
 def test_unrelated_blocking_error_never_writes_refusal(self):
  self.assertEqual(self.make('core_lock_held').returncode,23);self.assertIsNone(N.local_worker_refusal(self.root,self.job,None))
 def test_bad_source_identity_exit_and_live_unknown_are_rejected(self):
  self.assertEqual(self.make().returncode,75);path=self.item/'worker_refusal.json';raw=path.read_bytes()
  for field,bad in [('attempt_id','e'*64),('pid',self.job['pid']+1),('born',self.job['born']+.001),('loaded',{'forged':True}),('reason','core_lock_held'),('created_at','invalid')]:
   value=json.loads(raw);value[field]=bad;path.write_bytes(S.canonical(value))
   with self.assertRaisesRegex(ValueError,'local_worker_refusal_invalid'):N.local_worker_refusal(self.root,self.job,75)
  path.write_bytes(raw)
  for code in(0,1,True):
   with self.assertRaises(ValueError):N.local_worker_refusal(self.root,self.job,code)
  saved=dict(self.job);self.job['pid']=True;self.save();value=json.loads(raw);value['pid']=1;path.write_bytes(S.canonical(value))
  with patch.object(S,'process_alive',return_value=False):
   with self.assertRaises(ValueError):N.local_worker_refusal(self.root,self.job,75)
  self.job=saved;self.save();path.write_bytes(raw)
  for status in(True,None):
   with patch.object(S,'process_alive',return_value=status):
    with self.assertRaises(ValueError):N.local_worker_refusal(self.root,self.job,75)
 def test_any_execution_artifact_or_link_stays_unknown(self):
  self.assertEqual(self.make().returncode,75)
  for name in('execution','stages','main.local_intent.json','result.json','other.txt'):
   path=self.item/name;path.mkdir()if name in('execution','stages')else path.write_bytes(b'{}')
   with self.assertRaises(ValueError):N.local_worker_refusal(self.root,self.job,75)
   path.rmdir()if path.is_dir()else path.unlink()
  path=self.item/'worker_refusal.json';raw=path.read_bytes();path.unlink();target=self.root/'elsewhere.json';target.write_bytes(raw);path.symlink_to(target)
  with self.assertRaises(ValueError):N.local_worker_refusal(self.root,self.job,75)
if __name__=='__main__':unittest.main()
