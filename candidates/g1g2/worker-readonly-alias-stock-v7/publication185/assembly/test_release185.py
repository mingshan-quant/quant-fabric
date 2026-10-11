"""Offline final185 composition and actual Worker method boundary tests."""
import ast
import copy
import ctypes
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import traceback
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('builder185', HERE / 'build_release185.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
NOW = datetime(2026, 10, 11, 12, 0, tzinfo=timezone.utc)
REAL_IS_DIR = Path.is_dir
denials = []
scratch = None
METHODS = ('execute_task', '_write_active_task_state', '_research_d_atomic_active_state',
    '_claim_context_for_task', '_ensure_autonomy_result_fields', '_autonomy_fields', '_five_dimension_score')


def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec',
            'os.posix_spawn', 'os.fork', 'sqlite3.connect', 'ctypes.dlopen'):
        denials.append(event)
        raise RuntimeError('offline_effect_denied:' + event)
    if event == 'open':
        name, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and not isinstance(name, int):
            target = Path(name).absolute()
            if not ((scratch is not None and target.is_relative_to(scratch)) or
                    target in (HERE / 'SELFTEST.log', HERE / 'SELFTEST.json')):
                raise RuntimeError('write_outside_test_surface')


class Clock:
    @staticmethod
    def now(tz=None):
        return NOW


class BeforeNative(BaseException):
    pass


def worker_class(raw, filename):
    tree = ast.parse(raw)
    klass = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
    selected = [copy.deepcopy(n) for n in klass.body if isinstance(n, ast.FunctionDef) and n.name in METHODS]
    assert len(selected) == len(METHODS)
    atomic = next(copy.deepcopy(n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'atomic_write_json')
    module = ast.Module(body=[atomic, ast.ClassDef(name='ActualMethods', bases=[], keywords=[],
        body=selected, decorator_list=[])], type_ignores=[])
    env = dict(Path=Path, os=os, json=json, uuid=uuid, traceback=traceback, now_iso=lambda: NOW.isoformat())
    exec(compile(ast.fix_missing_locations(module), str(filename), 'exec'), env)
    return env['ActualMethods']


class Composition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global scratch
        cls.outputs, cls.files = b.compose(json.loads(b.read(HERE / 'BUILD_STAMP.json'))['generated_at'])
        cls.meta = json.loads(cls.outputs[b.MANIFEST])
        with zipfile.ZipFile(b.BASE / 'local-worker-client_windows_v1.1.23.184.zip') as archive:
            cls.before = {n: archive.read(n) for n in archive.namelist()}
        cls.directory = tempfile.TemporaryDirectory(prefix='offline-test-', dir=HERE)
        scratch = Path(cls.directory.name)
        cls.package = scratch / 'release'
        cls.package.mkdir()
        for name, raw in cls.files.items():
            target = cls.package / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        (cls.package / 'worker_release_manifest.json').write_bytes(cls.outputs[b.MANIFEST])
        sys.path.insert(0, str(cls.package))
        cls.pre = importlib.import_module('qf_d_ft2026_8_unadopted_preflight_v7')
        cls.v3 = importlib.import_module('qf_d_ft2026_8_unadopted_preflight_v3')
        cls.actual = worker_class(cls.files['local_worker_client.py'], cls.package / 'local_worker_client.py')
        cls.temp = json.loads(cls.files[cls.pre.boot.POLICY_MEMBER])['rules']['L01_roots']['temp']
        cls.params = json.loads(cls.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])['params_template']
        oldtest = b.original.original.original.BASE / 'test_release181.py'
        spec = importlib.util.spec_from_file_location('original_composition_test_helpers', oldtest)
        cls.helpers = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.helpers)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(cls.package))
        cls.directory.cleanup()

    def fixture(self):
        task = {'task_id': 'OFFLINE_ONLY_' + uuid.uuid4().hex, 'task_type': 'system_observability',
            'claim_id': 'OFFLINE_CLAIM', 'worker_generation': 'OFFLINE_GENERATION',
            'lease_token': 'SYNTHETIC_NEVER_ISSUED', 'lease_expires_at': '2026-10-11T13:00:00+00:00',
            'params': copy.deepcopy(self.params)}
        worker = self.actual()
        worker.node_id = 'local-01'
        worker._runtime_instance_id = task['worker_generation']
        worker._runtime_source_hash = b.sha(self.files['local_worker_client.py'])
        worker.config = {}
        worker._research_d_io = None
        worker._research_d_state_lock = threading.RLock()
        worker._instance_lock_handle = SimpleNamespace(closed=False)
        worker._active_task_state_path = scratch / (task['task_id'] + '.json')
        worker._current_claim_context = {k: task[k] for k in ('task_id', 'claim_id', 'worker_generation', 'lease_token')}
        worker.load_valve = SimpleNamespace(current_mode=SimpleNamespace(value='OFFLINE'))
        worker.logger = SimpleNamespace(info=lambda *a: None, error=lambda *a: None)
        worker._write_runtime_identity = lambda *a: None
        worker.immunity = SimpleNamespace(archive_error=lambda *a, **kw: None)
        return worker, task

    def run_actual(self, worker, task, boundary=None):
        def temp_only(path):
            return True if str(path) == self.temp else REAL_IS_DIR(path)
        def stop(*a, **kw):
            raise BeforeNative()
        with patch.object(self.pre, 'datetime', Clock), patch.object(Path, 'is_dir', temp_only), \
             patch.object(self.pre.readonly.actual_pages, 'NativePages', boundary or stop):
            return worker.execute_task(copy.deepcopy(task))

    def check_failure(self, result, stage, predicate):
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['summary'], 'D_claimed_source_preflight_held')
        detail = result['details']
        self.assertFalse(detail['automatic_retry'])
        diagnostic = detail['D_preflight_failure']
        self.assertEqual(diagnostic['stage'], stage)
        self.assertEqual(diagnostic['predicate'], predicate)
        self.assertTrue(diagnostic['first_failure_preserved'])
        for key in ('raw_error_exported', 'admission_issued', 'engine_started'):
            self.assertIs(diagnostic[key], False)
        self.assertLess(len(json.dumps(detail)), 4096)
        return diagnostic

    def test_01_exact_package_and_rebuild(self):
        for name, raw in self.outputs.items():
            self.assertEqual(b.read(HERE / name), raw, name)
        self.assertEqual(len(self.before), 132)
        self.assertEqual(len(self.files), 136)
        self.assertEqual(set(self.files) - set(self.before), b.ADDED)
        self.assertEqual({n for n in self.before if self.before[n] != self.files[n]}, {'local_worker_client.py'})
        self.assertEqual(len({n.casefold() for n in self.files}), 136)
        with zipfile.ZipFile(io.BytesIO(self.outputs[b.PACKAGE])) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual({r['path']: (r['sha256'], r['size_bytes']) for r in self.meta['files']},
                {n: (b.sha(archive.read(n)), len(archive.read(n))) for n in archive.namelist()})
        for name, pin in b.SHARED180.items():
            self.assertEqual(b.sha(self.files[name]), pin)
        self.assertNotIn('qf_d_current_relevant_compute.py', self.files)

    def test_02_exact_reversal_and_all_original_method_AST(self):
        branch = b.read(b.SOURCE / b.BRANCH_PATH, b.BRANCH_SHA)
        addition = b.textwrap.indent(branch.decode(), ' ' * 12).encode()
        source = self.files['local_worker_client.py']
        self.assertEqual(source.count(addition), 1)
        self.assertEqual(source.replace(addition, b'', 1).replace(b'VERSION = "1.1.23.185"',
            b'VERSION = "1.1.23.184"', 1), self.before['local_worker_client.py'])
        old, new = b.methods(self.before['local_worker_client.py']), b.methods(source)
        self.assertEqual(old.keys(), new.keys())
        for name in old:
            if name == 'execute_task':
                body = next(n for n in new[name].body if isinstance(n, ast.Try)).body
                self.assertIn('qf_d_ft2026_8_unadopted_preflight_v7', ast.unparse(body[2]))
                self.assertIn('qf_d_ft2026_8_unadopted_preflight_v6', ast.unparse(body[4]))
                self.assertIn('qf_d_ft2026_8_unadopted_preflight_v5', ast.unparse(body[6]))
                self.assertIn('qf_d_ft2026_8_unadopted_preflight_v4', ast.unparse(body[8]))
                self.assertIn('qf_d_ft2026_8_unadopted_preflight_v3', ast.unparse(body[9]))
                del body[1:3]
            self.assertEqual(ast.dump(new[name]), ast.dump(old[name]), name)

    def test_03_actual_method_exact_package_reaches_native_boundary(self):
        for kind in ('system_observability', 'worker_system_observability', 'WORKER-SYSTEM-OBSERVABILITY'):
            worker, task = self.fixture()
            task['task_type'] = kind
            with self.assertRaises(BeforeNative):
                self.run_actual(worker, task)
            active = json.loads(worker._active_task_state_path.read_bytes())
            self.assertEqual(active['task'], task)
            self.assertEqual(active['phase'], 'RUNNING')
            self.assertEqual(getattr(worker, self.pre.DIAGNOSTIC_FIELD).stage, 'NATIVE_PAGES')

    def test_04_contract_negatives_do_not_gain_admission(self):
        bad = []
        for key in ('read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'):
            bad.append((key, 1))
        for key in ('D_first_adopt', 'D_forward_maintenance', 'D_owned_control', 'D_owned_control_writer'):
            bad.append((key, False))
        for key, value in bad:
            worker, task = self.fixture()
            task['params'][key] = value
            self.check_failure(self.run_actual(worker, task), 'ENTRY_CONTRACT',
                               'explicit_readonly_preflight_contract_required')
        worker, task = self.fixture()
        worker._research_d_io = object()
        self.check_failure(self.run_actual(worker, task), 'ENTRY_CONTRACT', 'unadopted_only_no_admission_change')

    def test_05_custody_and_expiry_specific_failures(self):
        for which in ('context', 'closed_lock', 'expired'):
            worker, task = self.fixture()
            if which == 'context': worker._current_claim_context['claim_id'] = 'OFFLINE_DRIFT'
            if which == 'closed_lock': worker._instance_lock_handle.closed = True
            if which == 'expired': task['lease_expires_at'] = '2026-10-11T11:59:59+00:00'
            predicate = 'actual_original_lease_expired' if which == 'expired' else 'actual_claim_body_or_custody_CHANGED'
            self.check_failure(self.run_actual(worker, task), 'CUSTODY', predicate)

    def test_06_package_pin_failure_and_actual_autonomy_projection(self):
        worker, task = self.fixture()
        task['params']['D_readonly_bundle_ref']['manifest_identity_hash'] = '0' * 64
        result = self.run_actual(worker, task)
        diagnostic = self.check_failure(result, 'PACKAGE', 'installed_manifest_identity_mismatch')
        details = worker._ensure_autonomy_result_fields(task['task_id'], result['status'], result['summary'], result['details'])
        self.assertEqual(details['D_preflight_failure'], diagnostic)
        self.assertEqual(details['failure_reason'], '')
        self.assertNotIn('SYNTHETIC_NEVER_ISSUED', json.dumps(details))

    def test_07_loaded_shared_method_tamper_still_held(self):
        worker, task = self.fixture()
        with patch.object(self.pre.original_process.ProcessScope, 'launch', lambda *a, **kw: None):
            self.check_failure(self.run_actual(worker, task), 'SOURCE_PINS', 'original180_process_class_body_CHANGED')

    def test_08_first_failure_is_sticky_not_retried(self):
        worker, task = self.fixture()
        worker._instance_lock_handle.closed = True
        first = self.run_actual(worker, task)
        receipt = getattr(worker, self.pre.DIAGNOSTIC_FIELD)
        error = receipt.first_error
        worker._instance_lock_handle.closed = False
        second = self.run_actual(worker, task)
        self.assertEqual(first, second)
        self.assertIs(getattr(worker, self.pre.DIAGNOSTIC_FIELD).first_error, error)

    def test_09_actual_native_wrapper_failure_propagates_through_actual_method(self):
        pages = self.pre.readonly.actual_pages
        source_sha = b.sha(self.files['qf_d_project_native_pages_diagnostic_v7.py'])
        child = {'schema': 'bounded_native_page_child_failure_v4', 'stage': 'CHILD_NATIVE',
            'operation': 'directory', 'source_sha256': source_sha, 'predicate': 'native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED',
            'exception_class': 'ValueError', 'raw_error_exported': False}
        result = {'returncode': 1, 'tree_exit_confirmed': True, 'timeout': False,
                  '_stdout_full': json.dumps(child), '_stderr_full': 'SYNTHETIC_SECRET_NOT_FOR_EXPORT'}
        with patch.object(self.pre.original_health, 'bounded_process', return_value=result), \
             patch.dict(os.environ, {'SystemRoot': r'C:\Windows'}):
            with self.assertRaises(pages.NativePageFailure) as caught:
                pages.NativePages(self.temp, [r'D:\root' + str(i) for i in range(11)]).call('directory', path=r'D:\root10')
        def failed_native(*args, **kwargs):
            raise caught.exception
        worker, task = self.fixture()
        held = self.run_actual(worker, task, failed_native)
        projected = self.check_failure(held, 'NATIVE_PAGES', 'UNMAPPED')['native_child']
        self.assertEqual(projected['returncode'], 1)
        self.assertEqual(projected['root_ordinal'], 10)
        self.assertEqual(projected['source_recheck'], 'MATCH')
        self.assertEqual(projected['child'], child)
        self.assertNotIn('SYNTHETIC_SECRET', json.dumps(held))

    def test_10_legacy_dispatch_and_wrong_selector_type_unchanged(self):
        old = self.helpers.extracted(self.before['local_worker_client.py'])
        new = self.helpers.extracted(self.files['local_worker_client.py'])
        v3 = self.helpers.stub('qf_d_ft2026_8_unadopted_preflight_v3', 'run', lambda *a: {'old_v3_route': True})
        v4 = self.helpers.stub('qf_d_ft2026_8_unadopted_preflight_v4', 'run', lambda *a: {'old_v4_route': True})
        v4.failure_projection = lambda *a: None
        v4.PROJECTED_PREDICATES = frozenset()
        v4.SAFE_EXCEPTION_CLASSES = frozenset()
        v6 = self.helpers.stub('qf_d_ft2026_8_unadopted_preflight_v6', 'run', lambda *a: {'old_v6_route': True})
        v6.failure_projection = lambda *a: None
        v6.PROJECTED_PREDICATES = frozenset()
        v6.SAFE_EXCEPTION_CLASSES = frozenset()
        modules = {v3.__name__: v3, v4.__name__: v4, v6.__name__: v6}
        for module in ('qf_d_first_adopt', 'qf_d_forward_maintenance', 'qf_d_readonly_bootstrap'):
            modules[module] = self.helpers.stub(module, 'run', lambda *a, _n=module: {'legacy': _n})
        params = [{}, {'D_source_preflight': self.v3.MODE}, {'D_source_preflight': b.original.original.MODE}, {'D_source_preflight': b.original.MODE}, {'D_source_preflight': 'invalid'},
            {'D_first_adopt': 'legacy'}, {'D_forward_maintenance': 'legacy'},
            {'D_storage_readonly': 'worker_D_local_facts_r2'}]
        cases = [('system_observability', p) for p in params]
        cases += [(kind, self.params) for kind in ('smoke_test', 'freqtrade_min_backtest',
            'freqtrade_parameter_matrix', 'worker177_native_qualification', 'unknown_type')]
        # Every literal old route, both original D-required settings; no v7 selector.
        kinds = set()
        for node in ast.walk(b.methods(self.before['local_worker_client.py'])['execute_task']):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id in ('task_type', 'normalized_type'):
                for value in node.comparators:
                    if isinstance(value, ast.Constant) and type(value.value) is str:
                        kinds.add(value.value)
                    elif isinstance(value, (ast.Set, ast.List, ast.Tuple)):
                        kinds.update(n.value for n in value.elts if isinstance(n, ast.Constant) and type(n.value) is str)
        cases += [(kind, {}) for kind in sorted(kinds)]
        for module, fields in {'qf_paired_readiness': ('execute',), 'qf_paired_worker': ('execute', 'recover')}.items():
            modules[module] = self.helpers.stub(module, fields[0], lambda *a, _n=module: {'legacy': _n})
            for field in fields[1:]:
                setattr(modules[module], field, lambda *a, _n=module: {'legacy': _n})
        self.__class__.legacy_literal_routes = len(kinds)
        self.__class__.legacy_differential_comparisons = len(cases) * 2
        with patch.dict(sys.modules, modules):
            for kind, params in cases:
                for required in (False, True):
                    task = {'task_id': 'OFFLINE', 'task_type': kind, 'params': copy.deepcopy(params)}
                    a, z = self.helpers.WorkerDouble(required), self.helpers.WorkerDouble(required)
                    self.assertEqual(old(a, copy.deepcopy(task)), new(z, copy.deepcopy(task)))
                    self.assertEqual(a.events, z.events)
                    self.assertEqual(a.config, z.config)

    def test_11_actual_cost_core_guards_pass185_reject_shared_replacement(self):
        cost = ast.parse(self.files['qf_freqtrade_cost_consumer.py'])
        values = {n.targets[0].id: ast.literal_eval(n.value) for n in cost.body if isinstance(n, ast.Assign)
            and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ('TREE_PINS', 'PROVIDERS')}
        fn = next(n for n in cost.body if isinstance(n, ast.FunctionDef) and n.name == 'prepare_producer')
        assignment = next(n for n in fn.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'required' for t in n.targets))
        loop = next(n for n in fn.body if isinstance(n, ast.For) and isinstance(n.iter, ast.Name) and n.iter.id == 'required')
        code = compile(ast.Module(body=[assignment, loop], type_ignores=[]), 'EXACT_cost_guard', 'exec')
        def run(files, manifest):
            def reader(path, limit, expected):
                raw = files[Path(path).relative_to(Path('package')).as_posix()]
                b.need(len(raw) <= limit and b.sha(raw) == expected, 'read_pin')
                return raw
            exec(code, {**values, 'need': b.need, 'package': Path('package'), 'reads': SimpleNamespace(file=reader),
                        'checks': {}, 'manifest': manifest})
        run(self.files, self.meta)
        run(self.before, json.loads(b.read(b.BASE / 'local-worker-client_windows_v1.1.23.184_manifest.json')))
        core = ast.parse(self.files['qf_freqtrade_core_maintenance.py'])
        pins = next(ast.literal_eval(n.value) for n in core.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'TREE_PROVIDER_PINS' for t in n.targets))
        fn = next(n for n in core.body if isinstance(n, ast.FunctionDef) and n.name == '_recheck')
        guard = next(n for n in ast.walk(fn) if isinstance(n, ast.If) and ast.unparse(n.test) == 'name in TREE_PROVIDER_PINS')
        check = compile(ast.Module(body=[guard], type_ignores=[]), 'EXACT_core_guard', 'exec')
        for member in pins:
            exec(check, {'name': member, 'raw': self.files[member], 'digest': b.sha, 'TREE_PROVIDER_PINS': pins, 'need': b.need})
            with self.assertRaisesRegex(ValueError, '^tree_provider_changed$'):
                exec(check, {'name': member, 'raw': b'changed', 'digest': b.sha, 'TREE_PROVIDER_PINS': pins, 'need': b.need})
            badmeta = copy.deepcopy(self.meta)
            for row in badmeta['files']:
                if row['path'] == member: row['sha256'] = b.sha(b'changed'); row['size_bytes'] = 7
            with self.assertRaisesRegex(ValueError, '^producer_provider_pin$'):
                run({**self.files, member: b'changed'}, badmeta)

    def test_12_bound_params_and_rejected_wrong_composition_source(self):
        ref = self.params['D_readonly_bundle_ref']
        self.assertEqual(ref['source_hash'], b.sha(self.files['local_worker_client.py']))
        self.assertEqual(ref['package_hash'], b.sha(self.outputs[b.PACKAGE]))
        self.assertEqual(ref['manifest_identity_hash'], b.sha(b.semantic(self.meta)))
        self.assertEqual(ref['worker_version'], '1.1.23.185')
        self.assertEqual(self.params['D_source_preflight'], self.pre.MODE)
        self.assertFalse(set(self.params) & {'task_id', 'claim_id', 'worker_generation', 'lease_token', 'grant', 'D_first_adopt'})
        branch = b.read(b.SOURCE / b.BRANCH_PATH)
        with self.assertRaisesRegex(ValueError, 'exact_preimage_and_branch_required'):
            b.insert_branch(self.before['local_worker_client.py'] + b'\n', branch)
        with self.assertRaisesRegex(ValueError, 'exact_preimage_and_branch_required'):
            b.insert_branch(self.before['local_worker_client.py'], branch + b'\n')


    def test_13_actual_v7_contract_and_exact_path_mapping_no_authority(self):
        fixed = json.loads(self.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])
        contract = json.loads(b.read(b.SOURCE / b.CONTRACT_PATH, b.CONTRACT_SHA))
        delta = json.loads(b.read(b.SOURCE / b.DELTA_PATH, b.DELTA_SHA))
        mapping = json.loads(self.outputs['SOURCE_PATH_MAPPING.json'])
        self.assertEqual(contract['caller_contract']['params']['D_source_preflight'], self.pre.MODE)
        self.assertEqual(contract['worker_insertion_sha256'], b.BRANCH_SHA)
        self.assertEqual(delta['insertion']['sha256'], b.BRANCH_SHA)
        self.assertEqual(mapping['declared_source'], delta['insertion']['source'])
        self.assertEqual(mapping['actual_source'], b.BRANCH_PATH)
        self.assertTrue((b.SOURCE / mapping['declared_source']).is_file())
        self.assertEqual(b.sha(b.read(b.SOURCE / mapping['actual_source'])), mapping['sha256'])
        self.assertEqual(fixed['D_project_observer_mode_source_sha256'],
                         b.sha(self.files['qf_d_ft2026_8_unadopted_preflight_v7.py']))
        self.assertIs(fixed['caller_authorized'], False)
        # An old exact selector still uses the unchanged old route.
        oldv6 = self.helpers.stub('qf_d_ft2026_8_unadopted_preflight_v6', 'run',
                                 lambda *a: {'selected_old_v6': True})
        oldv6.failure_projection = lambda *a: None
        oldv6.PROJECTED_PREDICATES = frozenset()
        oldv6.SAFE_EXCEPTION_CLASSES = frozenset()
        worker, task = self.fixture()
        task['params']['D_source_preflight'] = b.original.MODE
        with patch.dict(sys.modules, {oldv6.__name__: oldv6}):
            self.assertEqual(worker.execute_task(task), {'selected_old_v6': True})
        self.assertFalse(hasattr(worker, self.pre.DIAGNOSTIC_FIELD))

    def test_14_all_four_contract_producers_and_no_scope_expansion(self):
        contract = json.loads(b.read(b.SOURCE / b.CONTRACT_PATH, b.CONTRACT_SHA))
        pins = contract['producer_source_pins']
        self.assertEqual(len(pins), 4)
        self.assertEqual({r['install_path'] for r in pins}, b.ADDED)
        for row in pins:
            self.assertEqual(b.sha(self.files[row['install_path']]), row['sha256'])
        self.assertEqual(contract['caller_contract']['params']['D_source_preflight'], self.pre.MODE)
        self.assertIn('alias_stock_identity_metadata_CHANGED', contract['native']['NATIVE_FAILURE_CODES'])
        self.assertEqual(self.files['qf_d_project_readonly_diagnostic_v6.py'],
                         self.before['qf_d_project_readonly_diagnostic_v6.py'])
        self.assertFalse(json.loads(self.outputs['BUILD_IDENTITY.json'])['publication'])
        self.assertFalse(json.loads(self.outputs['BUILD_IDENTITY.json'])['dispatch'])

    def test_15_alias_helper_bytes_and_loaded_code_drift_reject(self):
        helper = self.pre.readonly.alias_stock
        pin = b.sha(self.files['qf_d_readonly_alias_inventory_v1.py'])
        self.pre.module_source(helper, pin)
        with patch.object(helper, 'summarize', lambda *_: {}):
            with self.assertRaisesRegex(ValueError, 'loaded_diagnostic_source_CHANGED'):
                self.pre.module_source(helper, pin)
        with self.assertRaisesRegex(ValueError, 'source_module_CHANGED'):
            self.pre.module_source(helper, '0' * 64)


if __name__ == '__main__':
    sys.addaudithook(audit)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Composition))
    print(stream.getvalue())
    report = {'qualification': 'AUTHOR_OFFLINE_COMPOSITION_NOT_WINDOWS_OR_INDEPENDENT_GO',
        'tests_run': result.testsRun, 'success': result.wasSuccessful(), 'failures': len(result.failures),
        'errors': len(result.errors), 'audit_denials': denials, 'actual_extracted_Worker_methods': list(METHODS),
        'boundary_doubles': ['synthetic local claim/generation/lease; not issued', 'clock fixed inside synthetic lease',
            'D temp is_dir fixture; does not prove D exists', 'held instance-lock object; not real Windows lock',
            'inert logger and runtime-identity writer', 'stop before native constructor',
            'native bounded_process double in wrapper test; sealed error propagated after restoration'],
        'package_identity': json.loads(b.read(HERE / 'BUILD_IDENTITY.json')),
        'builder_sha256': b.sha(b.read(HERE / 'build_release185.py')),
        'test_source_sha256': b.sha(b.read(Path(__file__).absolute())),
        'network': False, 'Windows': False, 'Hub': False, 'Provider': False, 'production_write': False,
        'source_review_reused_not_rerun': b.SOURCE_REVIEW, 'old7427_7463_7493_7523_not_replayed': True,
        'legacy_literal_routes': getattr(Composition, 'legacy_literal_routes', None),
        'legacy_differential_comparisons': getattr(Composition, 'legacy_differential_comparisons', None)}
    b.create(HERE / 'SELFTEST.log', stream.getvalue().encode())
    b.create(HERE / 'SELFTEST.json', b.encode(report))
    raise SystemExit(0 if result.wasSuccessful() and not denials else 1)
