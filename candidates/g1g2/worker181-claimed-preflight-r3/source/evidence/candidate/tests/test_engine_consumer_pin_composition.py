"""Actual consumer composition with real helper hashes; no engine launches.

Outer Windows/READY/volume/Worker identity and original D custody qualification
are scratch fixtures, not native qualification. Actual consumer modules, source
readers, hashes, request validation, current_context, persistence and original
forward.prepare_cost delegation run. Core delivery/runtime inputs are synthetic
outer fixtures; their file/read/hash/claim guards still execute unchanged.
"""
from contextlib import ExitStack, contextmanager
from copy import deepcopy
import ast
import hashlib
import importlib.util
import json
from pathlib import Path, PureWindowsPath
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2]
WORKER = BASE / 'candidate/worker'
META = BASE / 'metadata/engine-consumer-pin-r2'
ORIGINAL = BASE.parent / 'source-namespace-compat-r2-20261008/actual-sources'
PROVIDERS = BASE.parent / 'freqtrade-cashflow-v2-r1-20261007/delivery/runtime/worker'
NEW = {
    'qf_process_scope.py': 'c08546cfddaea251bfff2060d6bab9b0625622eeb6c8ee26b490fd19a1b462b5',
    'qf_freqtrade_candidate_health.py': '2fe7b2ffb5f4e819bb471cd504f6c1fc0350e6018b42e9819574ba482cefcc0c',
}
OLD = {
    'qf_process_scope.py': '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326',
    'qf_freqtrade_candidate_health.py': '3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f',
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    # Compile exact source bytes, never timestamp-valid cached bytecode.
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


class EngineConsumerPinComposition(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict(sys.modules))
        for name in list(sys.modules):
            if name.startswith('qf_'):
                del sys.modules[name]
        temp = self.stack.enter_context(tempfile.TemporaryDirectory(
            prefix='fixture-', dir=BASE / 'verification/engine-consumer-pin-r2'))
        self.root = Path(temp)
        self.package = self.root / 'package'
        self.package.mkdir()
        self.candidate = self.root / 'candidate'
        self.candidate.mkdir()
        self.workspace = self.root / 'workspace'
        self.events = []
        self.source('qf_freqtrade_cost_consumer.py', WORKER)
        self.source('qf_freqtrade_core_maintenance.py', WORKER)
        for name in NEW:
            self.source(name, WORKER)
        for name in ('qf_freqtrade_staged_upgrade.py', 'qf_freqtrade_runtime_binding.py',
                     'qf_freqtrade_candidate_observation.py'):
            self.source(name, BASE / 'metadata/worker176-helper-sources')
        for name in ('qf_research_cashflow.py', 'qf_native_execution_contract.py',
                     'qf_native_execution_artifact.py'):
            self.source(name, ORIGINAL)
        self.write('qf_freqtrade_offline_metadata.py', b'# outer fixture, never executed\n')
        for name in ('qf_native_cashflow_v2.py', 'qf_native_execution_contract.py'):
            self.write('freqtrade-cost-v2/' + name, (PROVIDERS / name).read_bytes())
        self.staged = load('qf_freqtrade_staged_upgrade', self.package / 'qf_freqtrade_staged_upgrade.py')
        self.binding = load('qf_freqtrade_runtime_binding', self.package / 'qf_freqtrade_runtime_binding.py')
        self.observation = load('qf_freqtrade_candidate_observation',
                                self.package / 'qf_freqtrade_candidate_observation.py')
        self.process = load('qf_process_scope', self.package / 'qf_process_scope.py')
        self.health = load('qf_freqtrade_candidate_health', self.package / 'qf_freqtrade_candidate_health.py')
        load('qf_research_cashflow', self.package / 'qf_research_cashflow.py')
        load('qf_native_execution_contract', self.package / 'qf_native_execution_contract.py')
        load('qf_native_execution_artifact', self.package / 'qf_native_execution_artifact.py')
        self.core = load('qf_freqtrade_core_maintenance', self.package / 'qf_freqtrade_core_maintenance.py')
        self.cost = load('qf_freqtrade_cost_consumer', self.package / 'qf_freqtrade_cost_consumer.py')
        self.stack.enter_context(patch('subprocess.Popen', side_effect=AssertionError('child forbidden')))
        self.stack.enter_context(patch.object(self.process.ProcessScope, '__init__',
                                             side_effect=AssertionError('process scope forbidden')))
        self.stack.enter_context(patch('platform.system', return_value='Windows'))
        self.stack.enter_context(patch.object(self.staged, '_local_path', side_effect=self.local_path))
        self.stack.enter_context(patch.object(self.staged, '_volume_probe', return_value={
            'volume_id': 'fixture-volume', 'drive_type': 3, 'boot_volume': False, 'system_volume': False}))
        self.identity = dict(identity_proven=True, runtime_source_hash='1' * 64,
                             disk_source_hash='1' * 64, manifest_source_hash='1' * 64,
                             package_hash='2' * 64, manifest_identity_hash='3' * 64)
        self.worker = SimpleNamespace(node_id='local-01', config={'current_task': 'task'},
            _runtime_instance_id='generation', _runtime_source_hash='1' * 64,
            _current_claim_context={'task_id': 'task', 'claim_id': 'claim',
                                    'lease_token': 'fixture-never-persist', 'worker_generation': 'generation'},
            _identity_from_manifest=lambda *a, **kw: deepcopy(self.identity),
            _run_process=lambda *a, **kw: self.fail('process invocation forbidden'))
        self.route = dict(runtime_profile=self.binding.PROFILE, task_id='task',
                         request_identity=self.observation.IDENTITY, candidate_path=str(self.cost.CANDIDATE),
                         workspace=str(self.workspace), cwd=str(self.workspace), layout={})
        self.ready = encoded({'loaded': {'fixture': True}})
        (self.candidate / 'state.json').write_bytes(self.ready)
        self.stack.enter_context(patch.object(self.observation, '_package_inputs', return_value=(
            {'volume_id': 'fixture-volume'}, {}, {}, {}, self.candidate,
            {name: {'sha256': '4' * 64} for name in (
                'freqtrade/__init__.py', 'freqtrade/__main__.py',
                'ft_client/freqtrade_client/__init__.py', *self.cost.SOURCE_FILES.values())})))
        self.stack.enter_context(patch.object(self.observation, '_candidate_observation', return_value={
            'ready_sha256': digest(self.ready), 'venv_config': {'sha256': '5' * 64},
            'executables': {'candidate_python': {'sha256': '6' * 64}}}))
        self.stack.enter_context(patch.object(self.binding, 'resolve_runtime_binding',
                                             side_effect=lambda *a, **kw: deepcopy(self.route)))
        self.params = dict(runtime_profile=self.binding.PROFILE,
            freqtrade_version='2026.9', require_trade_cashflows=True,
            native_execution_contract=deepcopy(self.cost.EXECUTION), research_only=True,
            candidate_stage='discovery', live_forbidden=True, dry_run_forbidden=True,
            initial_balance=1000, auto_download_missing_data=False, timeout_seconds=10,
            cashflow_evidence_contract=dict(schema='cashflow_evidence_v2', evidence_class='development',
                freqtrade_version='2026.9', source_commit=self.cost.PROFILE['source_commit'],
                amount_semantics='freqtrade_base_currency', position_model='single_entry_single_exit',
                export_order_profile='native_bt_data_columns_minified',
                funding_basis='native_signed_trade_aggregate_positive_income_added_once',
                market_type='futures', stake_currency='USDT', max_trades=1, fee_rate_per_leg='0.001',
                slippage={'open_rate': '0', 'close_rate': '0'},
                preregistered_stress=dict(registration_id='fixture', open_slippage_rate='0',
                    close_slippage_rate='0', additional_fee_rate='0', adverse_funding_rate_once='0')))
        self.refresh_manifest()

    def source(self, name, folder):
        self.write(name, (folder / name).read_bytes())

    def write(self, name, raw):
        path = self.package / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def local_path(self, value):
        if str(value) == r'D:\fixture\candidate\.venv':
            return self.candidate / '.venv'
        if str(value) == r'D:\fixture\candidate':
            return self.candidate
        return Path(str(value))

    def refresh_manifest(self):
        self.manifest = {'files': [{'path': p.relative_to(self.package).as_posix(),
                                    'sha256': digest(p.read_bytes())}
                                   for p in sorted(self.package.rglob('*')) if p.is_file()
                                   and p.name != 'worker_release_manifest.json']}
        self.write('worker_release_manifest.json', encoded(self.manifest))

    def old_consumer(self, kind):
        name = 'qf_freqtrade_' + kind
        self.write(name + '.py', (META / (name + '.before.py')).read_bytes())
        module = load(name, self.package / (name + '.py'))
        if kind == 'cost_consumer':
            self.cost = module
        else:
            self.core = module
        self.refresh_manifest()
        return module

    def core_plan(self):
        outer = b'# synthetic outer qualification, never executed\n'
        self.write(self.core.OUTER_FILE, outer)
        closure = 'freqtrade-core-r2/runtime/worker/'
        runtime = b'# synthetic core runtime qualification, never executed\n'
        profiles = encoded({'fixture-old': {'pins': {}}, 'fixture-new': {'pins': {}}})
        self.write(closure + 'fixture_runtime.py', runtime)
        self.write(closure + 'qf_freqtrade_backtesting_profiles.json', profiles)
        policy = {'schema': 'explicit_outer_qualification_fixture'}
        self.write(self.core.DELIVERY_FILE, encoded(policy))
        delivery = SimpleNamespace(outer_sha256=digest(outer), runtime_pins=(
            ('fixture_runtime.py', digest(runtime)),
            ('qf_freqtrade_backtesting_profiles.json', digest(profiles))), policy=lambda: policy)
        # Only admission of this synthetic outer delivery is doubled. _recheck's
        # real filesystem, digest and equality guards execute for every member.
        self.stack.enter_context(patch.object(self.core.Delivery, 'parse', return_value=delivery))
        python = self.root / 'fixture-python-bytes'
        python.write_bytes(b'not executable, never launched')
        runtimes = tuple(self.core.RuntimeRecord(v, str(python), digest(python.read_bytes()),
                         str(self.root / 'synthetic-source'), r'D:\fixture\candidate\.venv')
                         for v in ('fixture-old', 'fixture-new'))
        plan = self.core.MaintenancePlan('task', 'claim', 'generation', '2' * 64, '1' * 64,
                 '3' * 64, digest(self.ready), str(self.workspace), 'fixture-run', runtimes, delivery)
        self.refresh_manifest()
        return plan

    def assert_no_cost_write(self):
        self.assertFalse(self.workspace.exists())

    def prepare(self):
        return self.cost.prepare_producer(self.worker, 'task', deepcopy(self.params))

    def test_actual_new_helpers_match_both_forward_pin_contracts(self):
        self.assertEqual(self.cost.TREE_PIN_CONTRACT, 'native_cost_engine_helper_pins_r2')
        self.assertEqual(self.core.TREE_PROVIDER_PIN_CONTRACT, 'core_maintenance_engine_helper_pins_r2')
        self.assertEqual(self.cost.TREE_PINS, NEW)
        self.assertEqual(self.core.TREE_PROVIDER_PINS, NEW)
        for name, pin in NEW.items():
            self.assertEqual(digest((WORKER / name).read_bytes()), pin)
            self.assertEqual(digest((ORIGINAL / name).read_bytes()), OLD[name])
        self.assertIs(self.core.bounded_process, self.health.bounded_process)

    def test_before_actual_cost_rejects_new_engine_closure(self):
        self.old_consumer('cost_consumer')
        with self.assertRaisesRegex(self.cost.CostSourceError, '^producer_provider_pin$'):
            self.prepare()
        self.assert_no_cost_write()

    def test_before_actual_core_recheck_rejects_new_engine_closure(self):
        self.old_consumer('core_maintenance')
        with self.assertRaisesRegex(self.core.CoreMaintenanceError, '^tree_provider_changed$'):
            self.core._recheck(self.core_plan(), self.worker)

    def test_actual_cost_accepts_new_helpers_and_persists_original_once(self):
        params = deepcopy(self.params)
        plan = self.prepare()
        self.assertEqual(self.params, params)
        self.assertEqual((plan['root'] / 'request.json').read_bytes(), self.cost.canonical(params))
        for name, pin in NEW.items():
            self.assertEqual(plan['route']['launch_checks'][str(self.package / name)], pin)
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual((plan['root'] / 'request.json').read_bytes(), self.cost.canonical(params))

    def test_actual_core_recheck_accepts_new_helper_closure(self):
        self.assertIsNone(self.core._recheck(self.core_plan(), self.worker))

    def test_actual_cost_wrong_hash_and_matching_manifest_rejects(self):
        self.write('qf_process_scope.py', b'# changed helper\n')
        self.refresh_manifest()
        with self.assertRaisesRegex(self.cost.CostSourceError, '^producer_provider_pin$'):
            self.prepare()
        self.assert_no_cost_write()

    def test_actual_cost_manifest_pin_cannot_hide_wrong_file_bytes(self):
        self.write('qf_freqtrade_candidate_health.py', b'# changed helper\n')
        with self.assertRaisesRegex(self.observation.ObservationError, '^file_hash_mismatch$'):
            self.prepare()
        self.assert_no_cost_write()

    def test_actual_core_wrong_hash_and_matching_manifest_rejects(self):
        plan = self.core_plan()
        self.write('qf_process_scope.py', b'# changed helper\n')
        self.refresh_manifest()
        with self.assertRaisesRegex(self.core.CoreMaintenanceError, '^tree_provider_changed$'):
            self.core._recheck(plan, self.worker)

    def test_actual_core_manifest_pin_cannot_hide_wrong_file_bytes(self):
        plan = self.core_plan()
        self.write('qf_freqtrade_candidate_health.py', b'# changed helper\n')
        with self.assertRaisesRegex(self.core.CoreMaintenanceError, '^package_file_drift$'):
            self.core._recheck(plan, self.worker)

    def test_actual_cost_old_or_mixed_helper_closures_reject(self):
        for names in (tuple(OLD), ('qf_process_scope.py',), ('qf_freqtrade_candidate_health.py',)):
            with self.subTest(old_members=names):
                for name in NEW:
                    self.source(name, ORIGINAL if name in names else WORKER)
                self.refresh_manifest()
                with self.assertRaisesRegex(self.cost.CostSourceError, '^producer_provider_pin$'):
                    self.prepare()
                self.assert_no_cost_write()

    def test_actual_core_old_or_mixed_helper_closures_reject(self):
        plan = self.core_plan()
        for names in (tuple(OLD), ('qf_process_scope.py',), ('qf_freqtrade_candidate_health.py',)):
            with self.subTest(old_members=names):
                for name in NEW:
                    self.source(name, ORIGINAL if name in names else WORKER)
                self.refresh_manifest()
                with self.assertRaisesRegex(self.core.CoreMaintenanceError, '^tree_provider_changed$'):
                    self.core._recheck(plan, self.worker)

    def test_actual_cost_original_scope_and_core_claim_guards_still_reject(self):
        self.params['live_forbidden'] = False
        with self.assertRaisesRegex(self.cost.CostSourceError, '^native_cost_development_scope$'):
            self.prepare()
        self.assert_no_cost_write()
        plan = self.core_plan()
        self.worker._current_claim_context['claim_id'] = 'changed'
        with self.assertRaisesRegex(self.core.CoreMaintenanceError, '^claim_or_package_changed$'):
            self.core._recheck(plan, self.worker)

    def test_original_forward_prepare_cost_delegates_actual_consumer_once(self):
        paths = [str(BASE / 'inputs/worker174/runtime'), str(BASE / 'inputs/worker174-d/runtime')]
        self.stack.enter_context(patch.object(sys, 'path', paths + sys.path))
        forward = load('qf_engine_pin_original_forward', BASE / 'inputs/worker174/runtime/qf_research_d_forward.py')
        io = forward.ForwardResearchDIO.__new__(forward.ForwardResearchDIO)
        task = dict(task_id='task', claim_id='claim', worker_generation='generation',
                    task_type='structured_backtest', params=deepcopy(self.params))
        self.stack.enter_context(patch.object(self.binding, '_workspace', return_value=self.workspace))
        expected = forward.route_record('task', forward.input_identity(task))
        record = dict(status='STARTED', claim_id='claim', generation='generation',
                      request={'input_sha256': expected['input_sha256']},
                      **{forward.ROUTE_FIELD: expected})
        @contextmanager
        def guard():
            self.events.append('original-owner-fixture-enter')
            yield {'fixture': True}
            self.events.append('original-owner-fixture-exit')
        io._guard = guard
        io._task = task
        io.active = dict(task_id='task', decision={'admission_allowed': True})
        io._selected_routes = {'task': deepcopy(self.route)}
        io.active_path = lambda name: self.workspace
        io.checkpoint = SimpleNamespace(load=lambda: ({'reservations': {'task': record}}, 'fixture-head'))
        self.worker._research_d_io = io
        with patch.object(self.cost, 'prepare_producer', wraps=self.cost.prepare_producer) as delegate:
            plan = forward.prepare_cost(self.worker, 'task', self.params)
        self.assertEqual(delegate.call_count, 1)
        self.assertEqual(self.events, ['original-owner-fixture-enter', 'original-owner-fixture-exit'])
        self.assertEqual((plan['root'] / 'request.json').read_bytes(), self.cost.canonical(self.params))
        record['status'] = 'RESERVED'
        with patch.object(self.cost, 'prepare_producer', wraps=self.cost.prepare_producer) as delegate:
            with self.assertRaisesRegex(ValueError, 'forward_original_started_custody_changed'):
                forward.prepare_cost(self.worker, 'task', self.params)
            delegate.assert_not_called()

    def test_only_pin_contract_additions_and_exact_hash_replacements(self):
        for name, pin_name, contract_name in (
            ('qf_freqtrade_cost_consumer', 'TREE_PINS', 'TREE_PIN_CONTRACT'),
            ('qf_freqtrade_core_maintenance', 'TREE_PROVIDER_PINS', 'TREE_PROVIDER_PIN_CONTRACT')):
            before = (META / (name + '.before.py')).read_bytes()
            after = (WORKER / (name + '.py')).read_bytes()
            expected = before
            for key in OLD:
                expected = expected.replace(OLD[key].encode(), NEW[key].encode())
            before_ast = ast.parse(expected)
            after_ast = ast.parse(after)
            after_ast.body = [node for node in after_ast.body if not (
                isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and
                    t.id == contract_name for t in node.targets))]
            self.assertEqual(ast.dump(before_ast), ast.dump(after_ast))
            self.assertEqual(after.count((pin_name + ' = {').encode()), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
