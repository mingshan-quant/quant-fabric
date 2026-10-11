from pathlib import Path
import ast,hashlib,json,sys,os,threading,unittest,io
from types import SimpleNamespace
from unittest.mock import patch
OUT=Path(__file__).resolve().parent
BASE=OUT.parents[2]
S=BASE/'verification/d-claimed-preflight-diagnostic-source-snapshot-v4-r1'
sys.dont_write_bytecode=True
sys.path[:0]=[str(S/'runtime'),str(S/'install')]
import qf_d_ft2026_8_unadopted_preflight_v4 as r
n=r.readonly.actual_pages
artifact=S/'integration/qf_d_ft2026_8_preflight_diagnostic_insert_v4.py'
branch=ast.parse(artifact.read_bytes()).body[1]
fn=ast.FunctionDef(name='entry',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=v) for v in ('self','task')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=ast.parse("params=task.get('params',{})\nnormalized_type=str(task.get('task_type','')).lower().replace('-','_')").body+[branch]+ast.parse("return 'LEGACY'").body,decorator_list=[])
space={};exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),str(artifact),'exec'),space);entry=space['entry']
BLOCKED=[]
def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.fork','os.posix_spawn','sqlite3.connect'):
  BLOCKED.append(event);raise RuntimeError('forbidden_effect')
 if event=='open':
  path,mode,flags=args
  if ((isinstance(mode,str) and any(v in mode for v in 'wax+')) or flags&(1|2|64|512|1024)) and not Path(path).resolve().is_relative_to(OUT):
   BLOCKED.append(event);raise RuntimeError('write_outside_review')
sys.addaudithook(audit)
class Cases(unittest.TestCase):
 def setUp(self):
  self.w=SimpleNamespace(node_id='node',_runtime_instance_id='gen',_runtime_source_hash='a'*64,_research_d_io=None,_research_d_state_lock=threading.RLock())
  self.t=dict(task_id='task',claim_id='claim',worker_generation='gen',task_type='system_observability',params=dict(D_source_preflight=r.MODE,D_storage_readonly='worker_D_local_facts_r2',D_project_observer=r.readonly.MODE,read_only=True,no_model_call=True,live_forbidden=True,deploy_forbidden=True))
 def diag(self,result):
  self.assertEqual(result['status'],'failed');self.assertNotIn('SECRET',json.dumps(result));self.assertFalse(result['details']['automatic_retry']);return result['details']['D_preflight_failure']
 def test_three_original_front_errors_have_distinct_stage_predicate(self):
  self.t['params']['read_only']=False;a=self.diag(entry(self.w,self.t));self.assertEqual((a['stage'],a['predicate']),('ENTRY_CONTRACT','explicit_readonly_preflight_contract_required'))
  self.setUp();b=self.diag(entry(self.w,self.t));self.assertEqual((b['stage'],b['predicate']),('CUSTODY','UNMAPPED'))
  self.setUp();first=ValueError('installed_manifest_identity_mismatch')
  with patch.object(r,'custody',return_value={}),patch.object(r.readonly,'package',side_effect=first):c=self.diag(entry(self.w,self.t))
  self.assertEqual((c['stage'],c['predicate']),('PACKAGE','installed_manifest_identity_mismatch'));self.assertIs(getattr(self.w,r.DIAGNOSTIC_FIELD).first_error,first)
 def test_sticky_firsterror_no_second_package_or_native_attempt(self):
  first=PermissionError('SECRET/private/token')
  with patch.object(r,'custody',return_value={}),patch.object(r.readonly,'package',side_effect=first) as package:
   a=entry(self.w,self.t);b=entry(self.w,self.t)
  self.assertEqual(a,b);self.assertEqual(package.call_count,1);self.assertTrue(self.diag(a)['first_failure_preserved'])
 def test_source_predicate_and_original_guard_do_not_become_success(self):
  def refuse(binding):r.need(False,'installed_preflight_source_CHANGED')
  with patch.object(r,'custody',return_value={}),patch.object(r.readonly,'package',return_value={}),patch.object(r,'pin_members',side_effect=refuse):d=self.diag(entry(self.w,self.t))
  self.assertEqual((d['stage'],d['predicate']),('SOURCE_PINS','installed_preflight_source_CHANGED'));self.assertFalse(d['admission_issued'])
 def native(self,reply=None,error=None):
  binding={'scope':{'project_id':'fixture-project','source':'EXPLICIT_NATIVE_FAILURE_FIXTURE','persistent_roots':['D:\\root'+str(i) for i in range(11)]},'temp':'D:\\temp'}
  with patch.object(r,'custody',return_value={}),patch.object(r.readonly,'package',return_value=binding),patch.object(r,'pin_members',return_value=None),patch.dict(os.environ,{'SystemRoot':'C:\\Windows'}),patch.object(r.original_health,'bounded_process',return_value=reply,side_effect=error) as call:
   result=entry(self.w,self.t)
  self.assertEqual(call.call_count,1);return self.diag(result)
 def test_actual_native_timeout_tree_and_missingcode_remain_unknown(self):
  d=self.native(dict(returncode=None,timeout=True,tree_exit_confirmed=False,_stdout_full='SECRET'));p=d['native_child']
  self.assertEqual(d['stage'],'NATIVE_PAGES');self.assertIsNone(p['returncode']);self.assertTrue(p['timeout']);self.assertFalse(p['tree_exit_confirmed']);self.assertIsNone(p['child'])
 def test_actual_native_runner_primary_preserved_with_typed_unknowns(self):
  first=OSError('SECRET');first.process_result={'returncode':False,'timeout':0,'tree_exit_confirmed':1}
  d=self.native(error=first);self.assertIs(getattr(self.w,r.DIAGNOSTIC_FIELD).first_error,first);p=d['native_child']
  self.assertEqual(p['process_outcome'],'RUNNER_EXCEPTION')
  for k in ('returncode','timeout','tree_exit_confirmed'):self.assertIsNone(p[k])
 def test_child_extra_secret_field_and_foreign_source_not_projected(self):
  sha=hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest();child=n.safe_child_failure('CHILD_NATIVE','head',sha,ValueError('native_NTFS_required'))
  for delta in ({'SECRET':'token'},{'source_sha256':'0'*64}):
   self.setUp();value=dict(child,**delta);d=self.native(dict(returncode=1,timeout=False,tree_exit_confirmed=True,_stdout_full=json.dumps(value)));self.assertIsNone(d['native_child']['child'])
 def test_error_string_never_formatted_and_projection_fail_keeps_original_failed(self):
  class Opaque(ValueError):
   def __str__(self):raise AssertionError('SECRET formatting')
  first=Opaque('SECRET')
  with patch.object(r,'custody',side_effect=first),patch.object(r,'failure_projection',side_effect=RuntimeError('SECRET')):d=self.diag(entry(self.w,self.t))
  self.assertFalse(d['first_failure_preserved']);self.assertIs(getattr(self.w,r.DIAGNOSTIC_FIELD).first_error,first)
 def test_other_legacy_selector_falls_through(self):
  self.t['params']['D_source_preflight']='original_ft2026_8_claimed_source_preflight_v3_shared180';self.assertEqual(entry(self.w,self.t),'LEGACY');self.assertFalse(hasattr(self.w,r.DIAGNOSTIC_FIELD))
with (OUT/'unittest.txt').open('x') as f:result=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.TestSuite(Cases(n) for n in ('test_actual_native_runner_primary_preserved_with_typed_unknowns','test_actual_native_timeout_tree_and_missingcode_remain_unknown','test_child_extra_secret_field_and_foreign_source_not_projected')))
v={'run':result.testsRun,'pass':result.testsRun-len(result.failures)-len(result.errors),'failures':len(result.failures),'errors':len(result.errors),'blocked_attempts':BLOCKED,'network':0,'Provider':0,'DB':0,'child':0,'Windows':False,'fixtures':'actual fixed runtime/Worker insertion/NativePages.call; custody/package and source-phase failure callbacks, process result and OS environment explicit facts, no real native child'}
with (OUT/'RESULTS.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
print(json.dumps(v));raise SystemExit(not result.wasSuccessful())
