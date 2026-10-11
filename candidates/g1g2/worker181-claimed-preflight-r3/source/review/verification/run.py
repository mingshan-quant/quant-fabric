from pathlib import Path
import os,sys,json,tempfile,unittest
OUT=Path(__file__).resolve().parent
BASE=OUT.parents[2]
SNAP=BASE/'verification/d-claimed-shared-preserving-source-snapshot-r3'
sys.dont_write_bytecode=True
SCRATCH=Path('/tmp/d-shared180-review-'+str(os.getpid()));SCRATCH.mkdir();tempfile.tempdir=str(SCRATCH)
BLOCKED=[]
def permitted(path,dir_fd=None):
 if not isinstance(path,int) and not Path(path).is_absolute() and type(dir_fd) is int and dir_fd>=0:path=Path(os.readlink('/proc/self/fd/'+str(dir_fd)))/path
 if isinstance(path,int):path=os.readlink('/proc/self/fd/'+str(path))
 return any(Path(path).resolve().is_relative_to(p) for p in (OUT,SCRATCH))
def audit(event,args):
 if event in ('socket.connect','socket.bind','socket.getaddrinfo') or event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn','os.fork','sqlite3.connect'):
  BLOCKED.append(event);raise RuntimeError('blocked '+event)
 if event=='open':
  path,mode,flags=args
  if (isinstance(mode,str) and any(v in mode for v in 'wax+')) or flags&(1|2|64|512|1024):
   if not permitted(path):BLOCKED.append(event);raise RuntimeError('write_outside')
 if event in ('os.remove','os.rmdir','os.mkdir','os.chmod','os.utime','os.truncate') and not permitted(args[0],args[1] if event in ('os.remove','os.rmdir') and len(args)>1 else args[2] if event in ('os.chmod','os.mkdir') and len(args)>2 else None):
  BLOCKED.append(event);raise RuntimeError('mutate_outside')
 if event in ('os.rename','os.link','os.symlink') and not all(permitted(p) for p in args[:2]):
  BLOCKED.append(event);raise RuntimeError('mutate_outside')
sys.addaudithook(audit)


sys.path[:0]=[str(SNAP/'install')]
import qf_d_ft2026_8_unadopted_preflight_v3 as pre
import ast,types,hashlib
from unittest.mock import patch
from types import SimpleNamespace
LIB=SNAP/'install';closure=json.loads((SNAP/'metadata/INSTALL_CLOSURE.json').read_bytes())
# Only the fixed original Shared class, not author copy/staging or unrelated fixtures.
tree=ast.parse((SNAP/'verification/run.py').read_bytes());shared=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Shared')
exec(compile(ast.Module(body=[shared],type_ignores=[]),str(SNAP/'verification/run.py'),'exec'),globals())
class Independent(Shared):
 def test_shared_module_path_mixture_refuses(self):
  with patch.object(pre.original_process,'__file__',str(SCRATCH/'qf_process_scope.py')):
   with self.assertRaisesRegex(ValueError,'shared_path_or_pin'):pre.shared_sources(self.binding())
 def test_original_registry_api_added_never_known_zero(self):
  with patch.object(pre.compute.jobs,'read_live_job_snapshot',lambda:[],create=True):
   with self.assertRaisesRegex(ValueError,'registry_contract_changed'):pre.compute.collect(SimpleNamespace(_runtime_instance_id='gen',_runtime_source_hash='1'*64))
 def test_wire_write_selector_rejected_before_package(self):
  task={'task_type':'system_observability','params':dict(D_source_preflight=pre.MODE,D_storage_readonly='worker_D_local_facts_r2',D_project_observer=pre.readonly.MODE,read_only=True,no_model_call=True,live_forbidden=True,deploy_forbidden=True,D_first_adopt=False)}
  with self.assertRaisesRegex(ValueError,'explicit_readonly_preflight_contract_required'):pre.run(SimpleNamespace(),task)
 def test_original_cost_core_tree_literals_equal_exact_shared_rows(self):
  for name,constant in [('qf_freqtrade_cost_consumer.before.py','TREE_PINS'),('qf_freqtrade_core_maintenance.before.py','TREE_PROVIDER_PINS')]:
   t=ast.parse((SNAP/'evidence/metadata/engine-consumer-pin-r2'/name).read_bytes());n=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(v,ast.Name) and v.id==constant for v in n.targets));self.assertEqual(ast.literal_eval(n.value),pre.SHARED_PINS)
  for n,sha in pre.SHARED_PINS.items():self.assertEqual(hashlib.sha256((LIB/n).read_bytes()).hexdigest(),sha)
 def test_actual_jobs_source_oversize_refuses_before_whole_read(self):
  p=SCRATCH/'oversize_jobs.py';p.write_bytes((LIB/'qf_process_scope.py').read_bytes()+b' ')
  with patch.object(pre.compute.jobs,'__file__',str(p)):
   with self.assertRaisesRegex(ValueError,'native_source_byte_bound'):pre.compute.collect(SimpleNamespace(_runtime_instance_id='gen',_runtime_source_hash='1'*64))
 def test_actual_self_source_oversize_refuses_before_whole_read(self):
  p=SCRATCH/'oversize_job_reader.py';p.write_bytes(b' '*16385)
  with patch.object(pre.compute,'__file__',str(p)):
   with self.assertRaisesRegex(ValueError,'native_source_byte_bound'):pre.compute.collect(SimpleNamespace(_runtime_instance_id='gen',_runtime_source_hash='1'*64))
 def test_actual_original_read_deadline_refuses(self):
  with patch.object(pre.compute.time,'monotonic',side_effect=[100,103]):
   with self.assertRaisesRegex(ValueError,'native_source_time_bound'):pre.compute.collect(SimpleNamespace(_runtime_instance_id='gen',_runtime_source_hash='1'*64))
cases=[Shared(n) for n in Shared.__dict__ if n.startswith('test_')]+[Independent(n) for n in Independent.__dict__ if n.startswith('test_')]
with (OUT/'unittest.txt').open('x') as f:r=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.TestSuite(cases))
v={'run':r.testsRun,'pass':r.testsRun-len(r.failures)-len(r.errors),'failures':len(r.failures),'errors':len(r.errors),'author_selected_shared_cases':8,'new_independent_cases':7,'blocked_effect_attempts':BLOCKED,'network':0,'Provider':0,'DB':0,'actual_child':0,'Windows':False,'fixture_boundary':'Actual fixed shared_sources/module_source/Job unavailable collect and actual NativePages.call; only native bounded_process return is explicit boundary fixture, no process created. Original cost/core pin literal AST compared directly, full prepare/_recheck not independently executed.'}
with (OUT/'RESULTS.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
print(json.dumps(v));raise SystemExit(not r.wasSuccessful())
