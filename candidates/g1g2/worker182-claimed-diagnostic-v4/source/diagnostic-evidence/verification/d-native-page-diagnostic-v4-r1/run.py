from pathlib import Path
import ast,hashlib,importlib,io,json,os,sys,unittest
from unittest.mock import patch
B=Path(__file__).resolve().parents[2];sys.dont_write_bytecode=True
D=B/'candidate/runtime/d_claimed_shared_preserving_r4';old=B/'verification/d-claimed-shared-preserving-source-snapshot-r3/install'
sys.path[:0]=[str(D),str(old)]
n=importlib.import_module('qf_d_project_native_pages_diagnostic_v4');health=importlib.import_module('qf_freqtrade_candidate_health');boot=importlib.import_module('qf_d_readonly_bootstrap')
sha=hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest()
class Cases(unittest.TestCase):
    def call(self,reply=None,error=None):
        with patch.object(health,'bounded_process',side_effect=error,return_value=reply),patch.dict(os.environ,{'SystemRoot':r'C:\Windows'}):
            try:n.NativePages('existing-D-temp',[r'D:\root']).call('directory',path=r'D:\root\sub')
            except Exception as caught:return caught,n.native_failure_projection(caught)
            self.fail('unproven child accepted')
    def reply(self,**kw):
        return dict(returncode=1,timeout=False,tree_exit_confirmed=True,_stdout_full='',_stderr_full='SECRET',**kw)
    def test_nonzero_specific_safe_terminal(self):
        error,p=self.call(self.reply());self.assertEqual(str(error),'native_page_child_unproven');self.assertEqual(p['returncode'],1)
        self.assertEqual(p['root_ordinal'],0);self.assertFalse(p['timeout']);self.assertTrue(p['tree_exit_confirmed']);self.assertIsNone(p['child']);self.assertNotIn('SECRET',json.dumps(p))
    def test_timeout_and_tree_unknown_not_merged_or_zero(self):
        reply=self.reply();reply.update(returncode=None,timeout=True,tree_exit_confirmed=False)
        error,p=self.call(reply);self.assertIsNone(p['returncode']);self.assertTrue(p['timeout']);self.assertFalse(p['tree_exit_confirmed']);self.assertIsNone(p['child'])
    def test_runner_primary_and_exact_process_result(self):
        first=OSError('SECRET arbitrary runner text');first.process_result={'returncode':7,'timeout':False,'tree_exit_confirmed':False,'argv':'SECRET'}
        error,p=self.call(error=first);self.assertIs(error,first);self.assertEqual(p['returncode'],7);self.assertEqual(p['process_outcome'],'RUNNER_EXCEPTION');self.assertNotIn('SECRET',json.dumps(p))
    def test_runner_unobserved_fields_stay_unknown(self):
        first=ValueError('SECRET');first.process_result={'returncode':False,'timeout':0,'tree_exit_confirmed':1}
        _,p=self.call(error=first)
        for k in ('returncode','timeout','tree_exit_confirmed'):self.assertIsNone(p[k])
    def test_fixed_child_envelope_validated_only_after_proven_exit(self):
        child=n.safe_child_failure('CHILD_NATIVE','directory',sha,ValueError('native_flat_directory_bound'))
        reply=self.reply();reply['_stdout_full']=json.dumps(child)
        _,p=self.call(reply);self.assertEqual(p['child']['predicate'],'native_flat_directory_bound');self.assertEqual(p['source_recheck'],'MATCH')
        reply['tree_exit_confirmed']=False
        _,p=self.call(reply);self.assertIsNone(p['child'])
    def test_child_poisoned_text_identity_and_extra_keys_never_exported(self):
        child=n.safe_child_failure('CHILD_NATIVE','directory',sha,ValueError('SECRET'))
        self.assertEqual(child['predicate'],'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION');self.assertNotIn('SECRET',json.dumps(child))
        for delta in ({'predicate':'SECRET'},{'source_sha256':'0'*64},{'operation':'changes'},{'secret':'SECRET'}):
            v=dict(child);v.update(delta);reply=self.reply();reply['_stdout_full']=json.dumps(v)
            _,p=self.call(reply);self.assertIsNone(p['child']);self.assertNotIn('SECRET',json.dumps(p))
    def test_child_entry_uses_original_diagnostic_failure_and_keeps_exit1(self):
        out=io.StringIO()
        with patch.object(sys,'argv',['fixed']),patch('sys.stdout',out):self.assertEqual(n.child_main(),1)
        v=json.loads(out.getvalue());self.assertEqual(v['stage'],'CHILD_ENTRY');self.assertEqual(v['predicate'],'fixed_native_child_required');self.assertIsNone(v['source_sha256']);self.assertFalse(v['raw_error_exported'])
    def test_child_native_guard_retained_in_structured_exit1(self):
        payload=n.base64.b64encode(n.c.encoded({'op':'head'})).decode('ascii');out=io.StringIO()
        with patch.object(sys,'argv',['fixed','--readonly-native-page',sha,payload]),patch.object(n,'Native',side_effect=ValueError('native_NTFS_required')),patch('sys.stdout',out):self.assertEqual(n.child_main(),1)
        v=json.loads(out.getvalue());self.assertEqual(v['stage'],'CHILD_NATIVE');self.assertEqual(v['operation'],'head');self.assertEqual(v['source_sha256'],sha);self.assertEqual(v['predicate'],'native_NTFS_required')
    def test_success_result_retains_original_page(self):
        expected={'data':'fixture-page'};reply=dict(returncode=0,timeout=False,tree_exit_confirmed=True,_stdout_full=json.dumps({'page':expected,'producer_source_sha256':sha}))
        with patch.object(health,'bounded_process',return_value=reply),patch.dict(os.environ,{'SystemRoot':r'C:\Windows'}):self.assertEqual(n.NativePages('D-temp').call('head'),expected)
    def test_original_native_body_and_readonly_algorithm_preserved(self):
        oldtree=ast.parse((old/'qf_d_project_native_pages_absence.py').read_bytes());newtree=ast.parse(Path(n.__file__).read_bytes())
        self.assertEqual(ast.dump(next(x for x in oldtree.body if isinstance(x,ast.ClassDef) and x.name=='Native')),ast.dump(next(x for x in newtree.body if isinstance(x,ast.ClassDef) and x.name=='Native')))
        a=(old/'qf_d_project_readonly_absence.py').read_text();b=(D/'qf_d_project_readonly_diagnostic_v4.py').read_text()
        self.assertEqual(b,a.replace('qf_d_project_native_pages_absence','qf_d_project_native_pages_diagnostic_v4').replace('qf_d_project_readonly_absence','qf_d_project_readonly_diagnostic_v4'))
blocked=[]
def audit(event,args):
    if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.exec','os.fork','os.posix_spawn','ctypes.dlopen','sqlite3.connect'):
        blocked.append(event);raise RuntimeError('forbidden_effect')
sys.addaudithook(audit)
out=io.StringIO();r=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases));here=Path(__file__).parent
v=dict(schema='native_page_diagnostic_v4_author_r1',tests_run=r.testsRun,failures=len(r.failures),errors=len(r.errors),native_source_sha256=sha,blocked=blocked,Windows=False,real_child_executed=False,actual181_cause_proven=False,Provider_calls=0,network_calls=0)
(here/'RESULTS.json').write_text(json.dumps(v,indent=2)+'\n');(here/'unittest.txt').write_text(out.getvalue());print(json.dumps(v));print(out.getvalue());sys.exit(not r.wasSuccessful())
