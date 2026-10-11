"""Composition-only tests. Extracted methods, inert handler doubles, no native I/O."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace, ModuleType
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('builder181', HERE / 'build_release181.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)

def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec',
            'os.posix_spawn', 'os.fork', 'sqlite3.connect'):
        raise RuntimeError('offline_test_effect_denied:' + event)

sys.addaudithook(audit)

class WorkerDouble:
    def __init__(self, required=False):
        self.events = []
        self.config = {'research_d_io_required': True} if required else {}
        self._research_d_io = None
        self.load_valve = SimpleNamespace(current_mode=SimpleNamespace(value='synthetic'))
        self.logger = SimpleNamespace(info=lambda text: self.events.append(('log', text)))
        self.immunity = SimpleNamespace(archive_error=lambda *args: self.events.append(('error', args)))

    def _write_active_task_state(self, *args):
        self.events.append(('active_state', copy.deepcopy(args)))

    def _write_runtime_identity(self, *args):
        self.events.append(('runtime_identity', args))

    def __getattr__(self, name):
        if name.startswith('_execute_') or name == '_looks_like_config_file_deploy':
            def handler(*args, **kwargs):
                self.events.append((name, copy.deepcopy(args), copy.deepcopy(kwargs)))
                return {'synthetic_handler': name, 'args': args, 'kwargs': kwargs}
            return handler
        raise AttributeError(name)

def extracted(raw):
    method = copy.deepcopy(b.methods(raw)['execute_task'])
    tree = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    env = {'now_iso': lambda: 'SYNTHETIC',
           'traceback': SimpleNamespace(format_exc=lambda: 'SYNTHETIC_REDACTED')}
    exec(compile(tree, 'EXTRACTED_execute_task_ONLY', 'exec'), env)
    return env['execute_task']

def stub(name, field, callback):
    module = ModuleType(name)
    setattr(module, field, callback)
    return module

class Assembly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stamp = json.loads(b.read(HERE / 'BUILD_STAMP.json'))['generated_at']
        cls.outputs, cls.files = b.compose(cls.stamp)
        with zipfile.ZipFile(io.BytesIO(b.read(b.BASE / 'local-worker-client_windows_v1.1.23.180.zip',
                b.OLD['package_sha256']))) as z:
            cls.before = {n: z.read(n) for n in z.namelist()}
        cls.old_fn = staticmethod(extracted(cls.before['local_worker_client.py']))
        cls.new_fn = staticmethod(extracted(cls.files['local_worker_client.py']))
        cls.branch = b.read(b.SOURCE / (b.META + 'EXECUTE_TASK_INSERT_BRANCH.py'), b.BRANCH_SHA)
        cls.modules = {}
        for name, fields in {
            'qf_d_first_adopt': ('run', 'held_result'), 'qf_d_forward_maintenance': ('run',),
            'qf_d_readonly_bootstrap': ('run',), 'qf_paired_readiness': ('execute',),
            'qf_paired_worker': ('execute', 'recover'),
        }.items():
            module = ModuleType(name)
            for field in fields:
                def handler(*args, _name=name, _field=field):
                    return {'stub_module': _name, 'function': _field}
                setattr(module, field, handler)
            cls.modules[name] = module

    def task(self, kind='system_observability', params=None):
        return {'task_id': 'SYNTHETIC_NOT_A_REAL_CLAIM', 'task_type': kind, 'params': params or {}}

    def compare(self, task, required=False):
        old, new = WorkerDouble(required), WorkerDouble(required)
        with patch.dict(sys.modules, self.modules):
            a = self.old_fn(old, copy.deepcopy(task))
            c = self.new_fn(new, copy.deepcopy(task))
        self.assertEqual(a, c)
        self.assertEqual(old.events, new.events)
        self.assertEqual(old.config, new.config)
        return c

    def test_rebuild_all_frozen_outputs_and_zip_manifest_identity(self):
        repeated, files = b.compose(self.stamp)
        self.assertEqual(self.outputs, repeated)
        self.assertEqual(self.files, files)
        for name, raw in self.outputs.items():
            self.assertEqual(b.read(HERE / name), raw, name)
        meta = json.loads(self.outputs[b.MANIFEST])
        identity = json.loads(self.outputs['BUILD_IDENTITY.json'])
        self.assertEqual(b.sha(b.semantic(meta)), identity['manifest_identity_hash'])
        self.assertEqual(meta['source_hash'], b.sha(self.files['local_worker_client.py']))
        with zipfile.ZipFile(io.BytesIO(self.outputs[b.PACKAGE])) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), 123)
            self.assertEqual(len({n.casefold() for n in z.namelist()}), 123)
            self.assertEqual({r['path']: (r['sha256'], r['size_bytes']) for r in meta['files']},
                             {n: (b.sha(z.read(n)), len(z.read(n))) for n in z.namelist()})

    def test_all113_preservation_exact33_closure_and_four_assets(self):
        self.assertEqual(len(self.before), 113)
        self.assertEqual({n for n in self.before if self.before[n] != self.files[n]}, b.CHANGED)
        self.assertEqual(set(self.files) - set(self.before), b.ADDED)
        mapping = json.loads(self.outputs['INSTALL_MAP.json'])
        self.assertEqual(len(mapping), 33)
        self.assertEqual(sum(r['action'] == 'REUSE' for r in mapping), 23)
        for row in mapping:
            self.assertEqual(b.sha(self.files[row['member']]), row['sha256'])
        missing = [r for r in mapping if r['uncarried_asset_from_exact180_zip']]
        self.assertEqual(len(missing), 4)
        self.assertTrue(all(self.files[r['member']] == self.before[r['member']] for r in missing))
        for n in self.before:
            if n not in b.CHANGED:
                self.assertEqual(self.before[n], self.files[n], n)

    def test_exact_branch_priority_and_byte_reversal(self):
        old = self.before['local_worker_client.py']
        new = self.files['local_worker_client.py']
        addition = b.textwrap.indent(self.branch.decode(), ' ' * 12).encode()
        self.assertEqual(new.count(addition), 1)
        self.assertEqual(new.replace(addition, b'', 1).replace(b'VERSION = "1.1.23.181"',
                         b'VERSION = "1.1.23.180"', 1), old)
        method = b.methods(new)['execute_task']
        body = next(n for n in method.body if isinstance(n, ast.Try)).body
        self.assertEqual(ast.unparse(body[0].targets[0]), 'normalized_type')
        self.assertEqual(ast.dump(body[1], include_attributes=False),
                         ast.dump(ast.parse(self.branch).body[0], include_attributes=False))

    def test_selected_route_precedes_legacy_and_keeps_lifecycle(self):
        invoked = []
        def selected(worker, task):
            invoked.append(task)
            self.assertEqual(worker.config['current_task'], task['task_id'])
            self.assertEqual([e[0] for e in worker.events], ['active_state', 'runtime_identity', 'log'])
            return {'selected': True, 'economic': False}
        module = stub('qf_d_ft2026_8_unadopted_preflight_v3', 'run', selected)
        with patch.dict(sys.modules, {**self.modules, module.__name__: module}):
            for kind in ('system_observability', 'worker_system_observability', 'WORKER-SYSTEM-OBSERVABILITY'):
                p = {'D_source_preflight': 'selector-present', 'D_first_adopt': 'must-not-run',
                     'D_forward_maintenance': 'must-not-run', 'D_storage_readonly': 'worker_D_local_facts_r2'}
                self.assertEqual(self.new_fn(WorkerDouble(), self.task(kind, p)), {'selected': True, 'economic': False})
        self.assertEqual(len(invoked), 3)

    def test_selected_failure_is_redacted_and_does_not_fall_through(self):
        def fail(*args):
            raise ValueError('SYNTHETIC_SECRET_MUST_NOT_APPEAR')
        module = stub('qf_d_ft2026_8_unadopted_preflight_v3', 'run', fail)
        with patch.dict(sys.modules, {**self.modules, module.__name__: module}):
            result = self.new_fn(WorkerDouble(), self.task(params={'D_source_preflight': 'present',
                              'D_storage_readonly': 'worker_D_local_facts_r2'}))
        self.assertEqual(result['summary'], 'D_claimed_source_preflight_held')
        self.assertNotIn('SYNTHETIC_SECRET', json.dumps(result))
        self.assertEqual(result['details'], {'exception_class': 'ValueError', 'error_text_exported': False,
                         'engine_started': False, 'admission_issued': False, 'automatic_retry': False})

    def test_all_literal_legacy_task_routes_differential_without_new_selector(self):
        kinds = set()
        for node in ast.walk(b.methods(self.before['local_worker_client.py'])['execute_task']):
            if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id in ('task_type', 'normalized_type'):
                for value in node.comparators:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        kinds.add(value.value)
                    elif isinstance(value, (ast.Set, ast.List, ast.Tuple)):
                        kinds.update(x.value for x in value.elts if isinstance(x, ast.Constant) and isinstance(x.value, str))
        self.assertGreater(len(kinds), 60)
        for kind in sorted(kinds | {'unknown_test_type'}):
            for required in (False, True):
                with self.subTest(kind=kind, D_required=required):
                    self.compare(self.task(kind), required)
        self.__class__.legacy_literal_route_count = len(kinds)

    def test_legacy_D_selectors_unchanged_without_new_key(self):
        for params in ({'D_first_adopt': 'original'}, {'D_forward_maintenance': 'original'},
                       {'D_storage_readonly': 'worker_D_local_facts_r2'},
                       {'D_storage_readonly': 'wrong'}, {'research_only': True}):
            for required in (False, True):
                self.compare(self.task(params=params), required)

    def test_new_selector_on_wrong_task_type_does_not_hijack_legacy(self):
        for kind in ('smoke_test', 'freqtrade_min_backtest', 'freqtrade_parameter_matrix', 'unknown_test_type'):
            for required in (False, True):
                self.compare(self.task(kind, {'D_source_preflight': 'wrong-task', 'research_only': True}), required)

    def test_real_selected_contract_negatives_stop_before_custody_native(self):
        raw = self.files['qf_d_ft2026_8_unadopted_preflight_v3.py']
        tree = ast.parse(raw)
        run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'run')
        env = {'need': lambda ok, why: b.need(ok, why), 'MODE': 'original_ft2026_8_claimed_source_preflight_v3_shared180',
               'readonly': SimpleNamespace(MODE='original_all11_readonly_observer_v1')}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[run], type_ignores=[])), 'EXTRACTED_preflight_run', 'exec'), env)
        actual = stub('qf_d_ft2026_8_unadopted_preflight_v3', 'run', env['run'])
        template = json.loads(self.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])['params_template']
        bad = []
        for value in ('wrong', None, True):
            p = copy.deepcopy(template); p['D_source_preflight'] = value; bad.append(p)
        for key in ('read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'):
            p = copy.deepcopy(template); p[key] = 1; bad.append(p)
        for key in ('D_first_adopt', 'D_forward_maintenance', 'D_owned_control', 'D_owned_control_writer'):
            p = copy.deepcopy(template); p[key] = False; bad.append(p)
        p = copy.deepcopy(template); p['D_project_observer_action'] = 'adopt'; bad.append(p)
        with patch.dict(sys.modules, {**self.modules, actual.__name__: actual}):
            for p in bad:
                result = self.new_fn(WorkerDouble(), self.task(params=p))
                self.assertEqual(result['details']['exception_class'], 'ValueError', p)
                self.assertEqual(result['summary'], 'D_claimed_source_preflight_held')
            worker = WorkerDouble(); worker._research_d_io = object()
            result = self.new_fn(worker, self.task(params=template))
            self.assertEqual(result['details']['exception_class'], 'ValueError')

    def test_manifest_inherited_fields_and_bound_params_no_custody_fabrication(self):
        old = json.loads(b.read(b.BASE / 'local-worker-client_windows_v1.1.23.180_manifest.json'))
        new = json.loads(self.outputs[b.MANIFEST])
        self.assertEqual({k for k in set(old) | set(new) if old.get(k) != new.get(k)}, b.MANIFEST_CHANGED)
        fixed = json.loads(self.outputs['FIXED_CONFIG_RELEASE_BOUND.json'])
        ref = fixed['params_template']['D_readonly_bundle_ref']
        self.assertEqual(ref['worker_version'], '1.1.23.181')
        self.assertEqual(ref['package_hash'], b.sha(self.outputs[b.PACKAGE]))
        self.assertEqual(ref['manifest_identity_hash'], b.sha(b.semantic(new)))
        self.assertEqual(ref['source_hash'], b.sha(self.files['local_worker_client.py']))
        self.assertFalse(any(k in fixed['params_template'] for k in ('claim_id', 'worker_generation', 'lease_token',
                         'research_d_io_required', 'D_first_adopt', 'grant')))
        self.assertLess(len(self.outputs[b.MANIFEST]), 256 * 1024)
        boot = ast.parse(self.files['qf_d_readonly_bootstrap.py'])
        names = next(ast.literal_eval(n.value) for n in boot.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'READ_CLOSURE' for t in n.targets))
        names = (*names, 'D_readonly_binding.local-01.json', 'd_drive_storage_policy.readonly.json')
        self.assertLessEqual(sum(len(self.files[n]) for n in names), 2 * 1024 * 1024)

    def test_wrong_source_or_branch_cannot_be_composed(self):
        with self.assertRaisesRegex(ValueError, 'exact_source_and_branch_required'):
            b.insert_branch(self.before['local_worker_client.py'] + b'\n', self.branch)
        with self.assertRaisesRegex(ValueError, 'exact_source_and_branch_required'):
            b.insert_branch(self.before['local_worker_client.py'], self.branch.replace(b'normalized_type', b'task_type'))
        for path in ('../x', '/x', 'a/../b', 'a\\b', 'a//b'):
            with self.assertRaises(ValueError): b.relative(path)

    def test_actual180_cost_required_pin_loop_accepts_R3_rejects_preserved_R1(self):
        name = 'qf_freqtrade_cost_consumer.py'
        self.assertEqual(self.before[name], self.files[name])
        self.assertEqual(b.sha(self.files[name]), b.SHARED180[name])
        tree = ast.parse(self.files[name])
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in ('TREE_PINS', 'PROVIDERS'):
                    values[node.targets[0].id] = ast.literal_eval(node.value)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'prepare_producer')
        assignment = next(n for n in fn.body if isinstance(n, ast.Assign) and
                          any(isinstance(t, ast.Name) and t.id == 'required' for t in n.targets))
        loop = next(n for n in fn.body if isinstance(n, ast.For) and isinstance(n.iter, ast.Name) and n.iter.id == 'required')
        code = compile(ast.Module(body=[assignment, loop], type_ignores=[]), name, 'exec')
        def run(files, manifest):
            calls = []
            def read_member(path, limit, expected):
                member = Path(path).relative_to(Path('inert-package')).as_posix()
                raw = files[member]
                b.need(len(raw) <= limit and b.sha(raw) == expected, 'actual_member_bytes_mismatch')
                calls.append(member)
                return raw
            env = {**values, 'need': b.need, 'package': Path('inert-package'),
                   'reads': SimpleNamespace(file=read_member), 'checks': {}, 'manifest': manifest}
            exec(code, env)
            self.assertEqual(set(calls), set(env['required']))
            return env
        oldmeta = json.loads(b.read(b.BASE / 'local-worker-client_windows_v1.1.23.180_manifest.json'))
        newmeta = json.loads(self.outputs[b.MANIFEST])
        run(self.before, oldmeta)
        passed = run(self.files, newmeta)
        self.assertEqual(passed['TREE_PINS'], {n: b.SHARED180[n] for n in values['TREE_PINS']})
        r1 = b.HERE.parent / 'release181-preflight-preparation'
        raw = b.read(r1 / b.PACKAGE, b.R1_NO_GO_PACKAGE)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            rejected = {n: z.read(n) for n in z.namelist()}
        meta = json.loads(b.read(r1 / b.MANIFEST,
            '6125b184ab0a7183baf378ced082afae85fc0c5ccefdf5077ab6fb2b0d0aea58'))
        with self.assertRaisesRegex(ValueError, '^producer_provider_pin$'):
            run(rejected, meta)
        changed = copy.deepcopy(newmeta)
        for row in changed['files']:
            if row['path'] == 'qf_process_scope.py': row['sha256'] = b.sha(b'changed')
        with self.assertRaisesRegex(ValueError, '^producer_provider_pin$'):
            run({**self.files, 'qf_process_scope.py': b'changed'}, changed)
        self.__class__.cost_guard = {'actual180_function': 'prepare_producer',
            'source_sha256': b.sha(self.files[name]), 'source_lines': [assignment.lineno, loop.end_lineno],
            'execution': 'Unmodified required assignment and complete required-member pin/read loop; actual ZIP bytes',
            'old180': 'PASS', 'new_R3': 'PASS', 'old_R1': 'producer_provider_pin',
            'mutated_matching_manifest': 'producer_provider_pin',
            'outer_Windows_READY_custody_not_executed': True}

    def test_actual180_core_guard_accepts_R3_rejects_both_R1_helpers(self):
        name = 'qf_freqtrade_core_maintenance.py'
        self.assertEqual(self.before[name], self.files[name])
        self.assertEqual(b.sha(self.files[name]), b.SHARED180[name])
        tree = ast.parse(self.files[name])
        pins = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'TREE_PROVIDER_PINS' for t in n.targets))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_recheck')
        guard = next(n for n in ast.walk(fn) if isinstance(n, ast.If)
                     and ast.unparse(n.test) == 'name in TREE_PROVIDER_PINS')
        code = compile(ast.Module(body=[guard], type_ignores=[]), name, 'exec')
        r1raw = b.read(b.HERE.parent / 'release181-preflight-preparation' / b.PACKAGE, b.R1_NO_GO_PACKAGE)
        with zipfile.ZipFile(io.BytesIO(r1raw)) as r1:
            for member in pins:
                env = {'name': member, 'raw': self.before[member], 'digest': b.sha,
                       'TREE_PROVIDER_PINS': pins, 'need': b.need}
                exec(code, env)
                env['raw'] = self.files[member]
                exec(code, env)
                for bad in (r1.read(member), b'changed'):
                    env['raw'] = bad
                    with self.assertRaisesRegex(ValueError, '^tree_provider_changed$'):
                        exec(code, env)
        self.__class__.core_guard = {'actual180_function': '_recheck', 'source_sha256': b.sha(self.files[name]),
            'source_lines': [guard.lineno, guard.end_lineno], 'execution': 'Unmodified selected TREE_PROVIDER_PINS guard with actual ZIP bytes',
            'old180': 'PASS', 'new_R3': 'PASS', 'old_R1_both_helpers': 'tree_provider_changed',
            'arbitrary_changed_bytes': 'tree_provider_changed', 'outer_custody_runtime_recheck_not_executed': True}

    def test_R3_uses_exact180_shared_bytes_and_unknown_job_not_zero(self):
        for name, digest in b.SHARED180.items():
            self.assertEqual(self.files[name], self.before[name])
            self.assertEqual(b.sha(self.files[name]), digest)
        self.assertNotIn('qf_d_current_relevant_compute.py', self.files)
        self.assertNotIn('qf_d_ft2026_8_unadopted_preflight_v2.py', self.files)
        module_tree = ast.parse(self.files['qf_d_ft2026_8_unadopted_preflight_v3.py'])
        shared = next(ast.literal_eval(n.value) for n in module_tree.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == 'SHARED_PINS' for t in n.targets))
        self.assertEqual(shared, {n: b.SHARED180[n] for n in shared})
        source = self.files['qf_d_current_job_unavailable_v1.py']
        tree = ast.parse(source)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'collect')
        jobs = ModuleType('qf_process_scope'); jobs.__file__ = '/INERT/qf_process_scope.py'
        calls = []
        def read(path, limit, deadline):
            calls.append((str(path), limit, deadline))
            raw = self.files['qf_process_scope.py'] if str(path) == jobs.__file__ else source
            b.need(len(raw) <= limit, 'fixture_read_bound')
            return raw
        env = {'read': read, 'jobs': jobs, 'hashlib': hashlib, 'sys': sys,
               'time': SimpleNamespace(monotonic=lambda: 100.0), '__file__': '/INERT/qf_d_current_job_unavailable_v1.py',
               'JOBS_SHA': b.SHARED180['qf_process_scope.py']}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'EXTRACTED_collect_ONLY', 'exec'), env)
        worker = SimpleNamespace(_runtime_instance_id='SYNTHETIC', _runtime_source_hash='1' * 64)
        with patch.dict(sys.modules, {'qf_process_scope': jobs}):
            result = env['collect'](worker)
            self.assertEqual(result['status'], 'UNKNOWN')
            for field in ('active_compute_processes', 'current_owned_prepared_slots'):
                self.assertIsNone(result[field])
            self.assertFalse(result['execution_eligible'])
            self.assertFalse(result['current_owned_registry_complete'])
            self.assertEqual([c[1] for c in calls], [12097, 16384, 12097])
            self.assertEqual({c[2] for c in calls}, {102.0})
            jobs.read_live_job_snapshot = lambda: {}
            with self.assertRaisesRegex(ValueError, 'original180_registry_contract_changed'):
                env['collect'](worker)

if __name__ == '__main__':
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Assembly)
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    print(stream.getvalue())
    outputs = getattr(Assembly, 'outputs', {})
    report = {'qualification': 'AUTHOR_COMPOSITION_SELF_CHECK_NOT_INDEPENDENT_REVIEW_OR_NATIVE',
        'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'success': result.wasSuccessful(), 'legacy_literal_routes_each_with_D_required_false_true':
        getattr(Assembly, 'legacy_literal_route_count', None),
        'native_Windows': False, 'app_imports': False, 'Hub': False, 'network': False, 'production_write': False,
        'Cloud_source14_and_selected15': 'REUSED_WITH_EXACT_SCOPE_NOT_RERUN_NOT_NATIVE',
        'actual180_cost_guard': getattr(Assembly, 'cost_guard', None),
        'actual180_core_guard': getattr(Assembly, 'core_guard', None),
        'R1_NO_GO_retained': True,
        'files': [{'path': n, 'sha256': b.sha(raw), 'bytes': len(raw)} for n, raw in sorted(outputs.items())],
        'test_source_sha256': b.sha(b.read(Path(__file__).absolute())),
        'builder_sha256': b.sha(b.read(HERE / 'build_release181.py'))}
    b.create(HERE / 'SELFTEST.log', stream.getvalue().encode())
    b.create(HERE / 'SELFTEST.json', b.encode(report))
    raise SystemExit(0 if result.wasSuccessful() else 1)

