from pathlib import Path
import hashlib, importlib.util, io, json, os, sys, threading, unittest
from unittest.mock import patch
from types import SimpleNamespace

W = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path[:0] = [str(W / p) for p in (
    'candidate/runtime/d_claimed_shared_preserving_r5',
    'verification/d-claimed-shared-preserving-source-snapshot-r3/install',
    'candidate/runtime/d_claimed_shared_preserving_r2', 'candidate/tests')]
import test_D_ft2026_8_preflight_diagnostic_entry as entry_tests
entry_tests.NAME="qf_d_ft2026_8_unadopted_preflight_v5"
entry_tests.ARTIFACT=W/"candidate/runtime/d_claimed_shared_preserving_r5/qf_d_ft2026_8_preflight_diagnostic_insert_v5.py"
p = W / 'candidate/runtime/d_claimed_shared_preserving_r5/qf_d_ft2026_8_unadopted_preflight_v5.py'
spec = importlib.util.spec_from_file_location(entry_tests.NAME, p)
runtime = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = runtime
spec.loader.exec_module(runtime)


class ActualCombination(unittest.TestCase):
    def setUp(self):
        self.fn = entry_tests.entry()
        self.worker = SimpleNamespace(node_id='fixture-node', _runtime_instance_id='fixture-generation',
            _runtime_source_hash='a'*64, _research_d_io=None, _research_d_state_lock=threading.RLock())
        self.task = dict(task_id='fixture-task', claim_id='fixture-claim',
            worker_generation='fixture-generation', task_type='system_observability',
            params=dict(D_source_preflight=runtime.MODE, D_storage_readonly='worker_D_local_facts_r2',
                D_project_observer=runtime.readonly.MODE, read_only=True, no_model_call=True,
                live_forbidden=True, deploy_forbidden=True))

    def test_actual_entry_contract_failure_has_fixed_predicate_and_retains_first(self):
        self.task['params']['read_only'] = False
        result = self.fn(self.worker, self.task)
        diagnostic = result['details']['D_preflight_failure']
        self.assertEqual(diagnostic['stage'], 'ENTRY_CONTRACT')
        self.assertEqual(diagnostic['predicate'], 'explicit_readonly_preflight_contract_required')
        self.assertTrue(diagnostic['first_failure_preserved'])
        first = getattr(self.worker, runtime.DIAGNOSTIC_FIELD).first_error
        again = self.fn(self.worker, self.task)
        self.assertEqual(again, result)
        self.assertIs(getattr(self.worker, runtime.DIAGNOSTIC_FIELD).first_error, first)

    def test_actual_custody_failure_has_stage_without_sensitive_exception_text(self):
        # Actual custody body runs; the fixture deliberately has no active-state
        # path. No filesystem reader, package sampler, engine or network runs.
        result = self.fn(self.worker, self.task)
        diagnostic = result['details']['D_preflight_failure']
        self.assertEqual(diagnostic['stage'], 'CUSTODY')
        self.assertEqual(diagnostic['predicate'], 'UNMAPPED')
        self.assertEqual(diagnostic['exception_class'], 'AttributeError')
        self.assertTrue(diagnostic['first_failure_preserved'])
        text = json.dumps(result)
        self.assertNotIn('_active_task_state_path', text)
        self.assertFalse(result['details']['automatic_retry'])


    def test_actual_parent_package_predicate_not_lost_at_Worker_boundary(self):
        first = ValueError('installed_manifest_identity_mismatch')
        with patch.object(runtime, 'custody', return_value={}), patch.object(runtime.readonly, 'package', side_effect=first):
            result = self.fn(self.worker, self.task)
        diagnostic = result['details']['D_preflight_failure']
        self.assertEqual(diagnostic['stage'], 'PACKAGE')
        self.assertEqual(diagnostic['predicate'], 'installed_manifest_identity_mismatch')
        self.assertTrue(diagnostic['first_failure_preserved'])
        self.assertIs(getattr(self.worker, runtime.DIAGNOSTIC_FIELD).first_error, first)

    def native_failure(self, *, timeout):
        native = runtime.readonly.actual_pages
        source = hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest()
        child = dict(schema='bounded_native_page_child_failure_v4', stage='CHILD_NATIVE', operation='head',
            source_sha256=source, predicate='native_journal_open_failed_no_elevation',
            exception_class='PermissionError', raw_error_exported=False)
        process = dict(returncode=None if timeout else 1, timeout=timeout, tree_exit_confirmed=False if timeout else True,
            _stdout_full='' if timeout else json.dumps(child))
        scope = dict(project_id='fixture-project', source='DECLARED_NATIVE_FAILURE_FIXTURE_ONLY', persistent_roots=['D:\\fixture'+str(n) for n in range(11)])
        binding = dict(scope=scope, temp='D:\\fixture-temp')
        with patch.object(runtime, 'custody', return_value={}), patch.object(runtime.readonly, 'package', return_value=binding), \
            patch.object(runtime, 'pin_members', return_value=None), patch.dict(os.environ, {'SystemRoot':'C:\\fixture-system'}), \
            patch.object(runtime.original_health, 'bounded_process', return_value=process) as runner:
            result = self.fn(self.worker, self.task)
        self.assertEqual(runner.call_count, 1, result)
        diagnostic = result['details']['D_preflight_failure']
        self.assertEqual(diagnostic['stage'], 'NATIVE_PAGES')
        self.assertTrue(diagnostic['first_failure_preserved'])
        self.assertFalse(result['details']['automatic_retry'])
        return diagnostic['native_child'], child

    def test_actual_Native_call_and_runtime_first_error_project_child_failure(self):
        native, child = self.native_failure(timeout=False)
        self.assertEqual(native['returncode'], 1)
        self.assertEqual(native['source_recheck'], 'MATCH')
        self.assertEqual(native['child'], child)
        self.assertFalse(native['raw_error_exported'])

    def test_actual_Native_call_timeout_remains_unknown_tree_without_child_text(self):
        native, child = self.native_failure(timeout=True)
        self.assertIsNone(native['returncode'])
        self.assertTrue(native['timeout'])
        self.assertFalse(native['tree_exit_confirmed'])
        self.assertIsNone(native['child'])


    def test_directory_root4_exact_native_error_survives_unchanged_envelope(self):
        native = runtime.readonly.actual_pages
        source = hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest()
        scope = dict(persistent_roots=[r'D:\root'+str(n) for n in range(11)])
        binding = dict(scope=scope,temp=r'D:\temp')
        child=native.safe_child_failure('CHILD_NATIVE','directory',source,ValueError('readonly_native_directory_stream_ACCESS_DENIED'))
        process=dict(returncode=1,timeout=False,tree_exit_confirmed=True,_stdout_full=json.dumps(child))
        def actual_directory(previous,scope,pages,**kw):return pages.directory(scope['persistent_roots'][4])
        with patch.object(runtime,'custody',return_value={}),patch.object(runtime.readonly,'package',return_value=binding),patch.object(runtime,'pin_members',return_value=None),patch.object(runtime.readonly,'advance',side_effect=actual_directory),patch.dict(os.environ,{'SystemRoot':r'C:\Windows'}),patch.object(runtime.original_health,'bounded_process',return_value=process):
            result=self.fn(self.worker,self.task)
        d=result['details']['D_preflight_failure'];self.assertEqual(d['stage'],'NATIVE_PAGES')
        self.assertTrue(d['first_failure_preserved']);self.assertEqual(d['native_child']['root_ordinal'],4)
        self.assertEqual(d['native_child']['child'],child);self.assertFalse(result['details']['automatic_retry'])


effects = []
def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec', 'os.fork', 'os.posix_spawn', 'sqlite3.connect'):
        effects.append(event)
        raise RuntimeError('effect_forbidden')
sys.addaudithook(audit)
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(ActualCombination))
here = Path(__file__).parent
(here/'unittest.txt').write_text(stream.getvalue())
data = dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
    runtime_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
    insertion_sha256=hashlib.sha256(entry_tests.ARTIFACT.read_bytes()).hexdigest(),
    actual_runtime_and_Worker_insertion=True, actual_Native_call=True,
    phase_dependencies="explicit_failure_fixtures; bounded_process_result_fixture_only_no_child",
    native_sha256=hashlib.sha256(Path(runtime.readonly.actual_pages.__file__).read_bytes()).hexdigest(),
    actual181_root_cause_proven=False,
    Windows=False, full_D=False, engine_started=False, audit_effects=effects)
(here/'RESULTS.json').write_text(json.dumps(data, indent=2)+'\n')
print(json.dumps(data))
print(stream.getvalue())
raise SystemExit(not result.wasSuccessful())
