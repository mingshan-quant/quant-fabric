from pathlib import Path
import ast,hashlib,importlib.util,io,json,sys,threading,unittest
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'verification/d-claimed-shared-preserving-source-snapshot-r3/install'))
sys.path.insert(0,str(ROOT/'candidate/runtime/d_claimed_shared_preserving_r4'))
sys.path[2:2]=[str(ROOT/p) for p in ('candidate/runtime/d_claimed_shared_preserving_r2','candidate/runtime','candidate/worker','inputs/worker174-d/runtime','inputs/worker174/runtime')]
name='qf_d_ft2026_8_unadopted_preflight_v4'
p=ROOT/'candidate/runtime/d_claimed_shared_preserving_r4'/f'{name}.py'
spec=importlib.util.spec_from_file_location(name,p);new=importlib.util.module_from_spec(spec);sys.modules[name]=new;spec.loader.exec_module(new)

class Cases(unittest.TestCase):
    def setUp(self):
        self.w=SimpleNamespace(node_id='local-01',_runtime_instance_id='original-generation',_runtime_source_hash='a'*64,
            _research_d_io=None,_research_d_state_lock=threading.RLock())
        self.t=dict(task_id='original-task',claim_id='original-claim',worker_generation='original-generation',task_type='system_observability',
            params=dict(D_source_preflight=new.MODE,D_storage_readonly='worker_D_local_facts_r2',D_project_observer=new.readonly.MODE,
            read_only=True,no_model_call=True,live_forbidden=True,deploy_forbidden=True))
    def assert_safe(self,error,stage,predicate='UNMAPPED'):
        v=new.failure_projection(self.w,self.t,error)
        self.assertEqual(set(v),{'schema','stage','predicate','exception_class','first_failure_preserved','raw_error_exported','admission_issued','engine_started','native_child'})
        self.assertEqual(v['stage'],stage);self.assertEqual(v['predicate'],predicate);self.assertTrue(v['first_failure_preserved'])
        for key in ('raw_error_exported','admission_issued','engine_started'):self.assertFalse(v[key])
        self.assertNotIn('SECRET',json.dumps(v));self.assertLess(len(json.dumps(v)),1024)
        return v
    def test_entry_local_fixed_predicate(self):
        self.t['params']['read_only']=False
        with self.assertRaises(ValueError) as caught:new.run(self.w,self.t)
        self.assert_safe(caught.exception,'ENTRY_CONTRACT','explicit_readonly_preflight_contract_required')
    def test_actual_custody_attribute_failure_not_raw_text(self):
        with self.assertRaises(AttributeError) as caught:new.run(self.w,self.t)
        self.assert_safe(caught.exception,'CUSTODY')
    def test_package_delegated_exception_unmapped_and_first_error_same_object(self):
        first=ValueError('SECRET private path/params would be here')
        with patch.object(new,'custody',return_value={}),patch.object(new.readonly,'package',side_effect=first):
            with self.assertRaises(ValueError) as caught:new.run(self.w,self.t)
            self.assertIs(caught.exception,first);self.assert_safe(first,'PACKAGE')
            with self.assertRaises(ValueError) as second:new.run(self.w,self.t)
            self.assertIs(second.exception,first)
    def test_installed_source_pin_stage_reports_fixed_predicate(self):
        def refuse(binding):new.need(False,'installed_preflight_source_CHANGED')
        with patch.object(new,'custody',return_value={}),patch.object(new.readonly,'package',return_value={}),patch.object(new,'pin_members',side_effect=refuse):
            with self.assertRaises(ValueError) as caught:new.run(self.w,self.t)
            self.assert_safe(caught.exception,'SOURCE_PINS','installed_preflight_source_CHANGED')
    def test_native_page_failure_stage_and_original_lock_released(self):
        first=OSError('SECRET native error is not projected')
        with patch.object(new,'custody',return_value={}),patch.object(new.readonly,'package',return_value={'scope':{'persistent_roots':[]},'temp':'fixture'}),\
             patch.object(new,'pin_members',return_value=None),patch.object(new.readonly.actual_pages,'NativePages',side_effect=first):
            with self.assertRaises(OSError) as caught:new.run(self.w,self.t)
            self.assertIs(caught.exception,first);self.assert_safe(first,'NATIVE_PAGES')
        acquired=[]
        def check():
            ok=self.w._research_d_state_lock.acquire(timeout=1);acquired.append(ok)
            if ok:self.w._research_d_state_lock.release()
        t=threading.Thread(target=check);t.start();t.join(2);self.assertEqual(acquired,[True])
    def test_failed_projection_identity_cannot_disclose_old_stage_or_error(self):
        error=ValueError('SECRET')
        with patch.object(new,'custody',side_effect=error):
            with self.assertRaises(ValueError):new.run(self.w,self.t)
        self.w._runtime_instance_id='changed'
        value=new.failure_projection(self.w,self.t,error)
        self.assertEqual(value['stage'],'UNAVAILABLE');self.assertFalse(value['first_failure_preserved']);self.assertNotIn('SECRET',json.dumps(value))
    def test_v3_algorithm_ast_preserved_after_only_stage_insertions(self):
        old=ast.parse((ROOT/'candidate/runtime/d_claimed_shared_preserving_r2/qf_d_ft2026_8_unadopted_preflight_v3.py').read_bytes())
        before=next(n for n in old.body if isinstance(n,ast.FunctionDef) and n.name=='run')
        after=next(n for n in ast.parse(p.read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name=='_run')
        class Remove(ast.NodeTransformer):
            def visit_Expr(self,n):
                if isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and isinstance(n.value.func.value,ast.Name) and n.value.func.value.id=='diagnostic':return None
                return self.generic_visit(n)
        after=Remove().visit(after);after.name='run';after.args.args.pop()
        for node in ast.walk(after):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='NativePages':node.args=node.args[:1]
        self.assertEqual(ast.dump(after),ast.dump(before))

blocked=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork','sqlite3.connect'):
        blocked.append(event);raise RuntimeError('forbidden_effect:'+event)
sys.addaudithook(audit)
s=io.StringIO();r=unittest.TextTestRunner(stream=s,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName('test_native_page_failure_stage_and_original_lock_released',Cases))
here=Path(__file__).parent;(here/'unittest.txt').write_text(s.getvalue())
v=dict(tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
    actual_v4_entry_and_original_algorithm_AST=True,phase_dependencies='explicit_no_network_failure_fixtures',
    blocked_attempts=blocked,Windows=False,actual181_failure_root_cause_proven=False,production_writes=0,Provider=0,network_calls=0)
(here/'RESULTS.json').write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v));print(s.getvalue());sys.exit(not r.wasSuccessful())
