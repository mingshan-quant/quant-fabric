"""Isolated original-checkpoint and carrier tests. No engine/network/Windows run."""
import ast
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import io as stream_io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
sys.path[:0] = [str(HERE / 'runtime'), str(B100 / 'storage-managed-sampling-candidate/runtime')]
# Load only the frozen R2 managed-sampling delta; do not fall back to its R1 module.
managed_path = B100 / 'storage-managed-sampling-r2/runtime/qf_d_storage/managed_sampling.py'
spec = importlib.util.spec_from_file_location('qf_d_storage.managed_sampling', managed_path)
managed = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = managed
spec.loader.exec_module(managed)
import qf_ft_fixed_carrier as c
from qf_d_storage.checkpoint import Checkpoint
dio_path = B100 / 'storage-dio-artifact-name-r1/runtime/qf_research_d_io.py'
spec = importlib.util.spec_from_file_location('original_dio_for_fixture', dio_path)
dio = importlib.util.module_from_spec(spec); spec.loader.exec_module(dio)
spec = importlib.util.spec_from_file_location('build_overlay', HERE / 'build_overlay.py')
build = importlib.util.module_from_spec(spec); spec.loader.exec_module(build)
PARENT = B100 / 'research-parent-context-candidate/fixture-package/11_packages'
TASK = json.loads((PARENT / 'research_programs/fixture-throttle12-parent-improvement/trial.task.json').read_bytes())
MANIFEST = (PARENT / 'research_artifacts/qf_research_artifact_fixture-throttle12-parent-improvement-trial_v1.json').read_bytes()
ENGINE = B100 / 'storage-ft-fixed-output-r1/sources/engine/freqtrade'
REAL_POPEN = subprocess.Popen


class CarrierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.task = deepcopy(TASK)
        # Explicit fixture identity, never an actual new task or grant.
        self.task.update(task_id='fixture-fixed-carrier-001', claim_id='fixture-claim', worker_generation='fixture-generation')
        for key in ('install_path', 'venv_path', 'user_data_path', 'data_path'):
            self.task['params'].pop(key, None)
        self.paths = {k: self.root / k for k in ('task', 'userdir', 'temp', 'cache', 'artifact')}
        self.paths['userdir'] = self.paths['task'] / 'user_data'
        for p in self.paths.values(): p.mkdir(parents=True, exist_ok=True)
        self.scope = {'project_id': 'fixture-only', 'persistent_roots': ['D:\\fixture-only'], 'source': 'fixture-not-owner-proof'}
        self.scope_hash = dio.c.scope_identity(self.scope)
        self.boundary = {'scope_sha256': self.scope_hash, 'task_id': self.task['task_id'],
            'claim_id': self.task['claim_id'], 'generation': self.task['worker_generation'],
            'source': 'fixture-not-live-claim',
            'lease_expires_at': (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()}
        @contextmanager
        def guard(task):
            yield dict(self.boundary)
        self.worker = SimpleNamespace(_claim_context_for_task=lambda task_id: {
            'task_id': task_id, 'lease_token': 'FIXTURE_TOKEN_NEVER_PERSIST',
            'claim_id': self.task['claim_id'], 'worker_generation': self.task['worker_generation']})
        self.dio = dio.ResearchDIO.__new__(dio.ResearchDIO)
        self.dio.worker, self.dio.owner = self.worker, SimpleNamespace(guard=guard)
        self.dio._task, self.dio._held_boundary = self.task, None
        self.dio.scope_hash = self.scope_hash
        self.dio.active = {'task_id': self.task['task_id'], 'paths': self.paths}
        self.dio.paths = lambda task_id, fingerprint: dict(self.paths)
        self.worker._research_d_io = self.dio
        self.cp = Checkpoint(self.root / 'checkpoint', self.scope, self.dio._guard)
        self.dio.checkpoint = self.cp
        self.fingerprint = c.digest(c.canon({'task_type': self.task['task_type'], 'params': self.task['params']}))
        sample = {'scope_sha256': self.scope_hash, 'fixture': True}
        sample_ref = self.cp.save_sample(sample)
        request = {'task_id': self.task['task_id'], 'input_sha256': self.fingerprint}
        self.cp.reserve(request, lambda state: {'admission_allowed': True, **request,
            'original_sample_sha256': sample_ref['sha256'], 'fixture_only': True})
        self.cp.mark_started(self.task['task_id'])
        u = self.paths['userdir']
        self.layout = {'user_data_path': u, 'strategies_path': u / 'strategies',
            'data_path': self.paths['artifact'] / 'selected/data',
            'backtest_results_path': u / 'backtest_results', 'config_path': u / 'config_quant_fabric_public.json',
            'python_exe': Path(sys.executable), 'repo_dir': ENGINE.parent}
        for key in ('strategies_path', 'data_path', 'backtest_results_path'):
            self.layout[key].mkdir(parents=True, exist_ok=True)
        self.dio.layout = lambda params: dict(self.layout)
        self.run = self.layout['backtest_results_path'] / 'quant_fabric_structured' / self.task['task_id']
        self.run.mkdir(parents=True)
        self.strategy = self.layout['strategies_path'] / (c.export.STRATEGY_NAME + '.py')
        self.strategy.write_bytes(self.task['params']['strategy_file_content'].encode())
        artifact_root = self.layout['data_path'].parent
        (artifact_root / 'manifest.json').write_bytes(MANIFEST)
        self.artifact = {'ok': True, 'verification': 'revalidated_materialized_artifact',
            'root': str(artifact_root), 'data_root': str(self.layout['data_path']),
            'manifest': json.loads(MANIFEST), 'manifest_sha256': c.digest(MANIFEST)}
        self.config = {'dry_run': True, 'max_open_trades': 1, 'trading_mode': 'futures', 'margin_mode': 'isolated',
            'dataformat_ohlcv': 'json', 'dataformat_trades': 'json', 'exchange': {
                'name': 'binanceusdm', 'key': '', 'secret': '', 'ccxt_config': {}, 'ccxt_async_config': {},
                'pair_whitelist': ['BTC/USDT:USDT'], 'pair_blacklist': []},
            'pairlists': [{'method': 'StaticPairList'}], 'api_server': {'enabled': False}, 'telegram': {'enabled': False}}
        self.write_config()
        bundle = self.layout['backtest_results_path'] / 'metadata.json'
        bundle.write_bytes(b'{}')
        env = {c.META_PREFIX + k: v for k, v in zip(c.META_KEYS, (
            str(bundle), c.digest(b'{}'), '1'*64, 'fixture', '["BTC/USDT:USDT"]',
            str(self.layout['backtest_results_path'] / 'audit.json')))}
        launcher = HERE / 'runtime/qf_freqtrade_offline_launcher.py'
        self.metadata = {'required': True, 'all_ready': True, 'environment': env,
            'launcher_path': str(launcher), 'launcher_sha256': c.digest(launcher.read_bytes())}
        self.args = ['backtesting', '--config', str(self.layout['config_path']), '--userdir', str(u),
            '--datadir', str(self.layout['data_path']), '--strategy', c.export.STRATEGY_NAME,
            '--strategy-path', str(self.layout['strategies_path']), '--timeframe', '1h',
            '--timerange', '20250601-20260712', '--export', 'trades', '--backtest-directory', str(self.run),
            '--export-filename', 'backtest-result-' + self.task['task_id'] + '.zip', '--cache', 'none', '--pairs', 'BTC/USDT:USDT']
        p = self.task['params']
        for key, flag in (('initial_balance', '--dry-run-wallet'), ('fee', '--fee'),
                          ('stake_amount', '--stake-amount'), ('max_open_trades', '--max-open-trades')):
            if p.get(key) is not None:
                self.args.extend([flag, str(float(p[key]) if key == 'initial_balance' else p[key])])
        self.addCleanup(patch.stopall)
        patch('socket.socket', side_effect=AssertionError('network forbidden')).start()
        patch('subprocess.Popen', side_effect=AssertionError('process forbidden')).start()

    def write_config(self):
        self.layout['config_path'].write_bytes(c.canon(self.config))

    def prepare(self):
        c.precheck(self.worker, self.task['task_id'])
        return c.prepare(self.worker, self.task['task_id'], self.layout, self.artifact, self.metadata,
                         self.run, self.strategy, self.layout['config_path'], self.args)

    def child(self, prepared):
        return c.child_load(Path(prepared['command'][5]), prepared['command'][6],
                            prepared['command'][7:], prepared['environment'])

    def test_actual_checkpoint_started_carrier_and_secret_not_persisted(self):
        prepared = self.prepare()
        self.assertEqual(prepared['command'][1:3], ['-I', '-B'])
        state, _ = self.cp.load()
        self.assertEqual(state['reservations'][self.task['task_id']]['status'], 'STARTED')
        self.assertIn(c.FIELD, state['reservations'][self.task['task_id']])
        value, _ = self.child(prepared)
        self.assertEqual(value['input_sha256'], self.fingerprint)
        self.assertNotIn(b'FIXTURE_TOKEN_NEVER_PERSIST', Path(prepared['command'][5]).read_bytes())
        self.assertEqual(set(prepared['environment']) & {'API_KEY', 'PYTHONPATH', 'HTTP_PROXY'}, set())

    def test_same_task_new_root_parent_refuses_and_child_restart_refuses(self):
        prepared = self.prepare()
        self.run = self.layout['backtest_results_path'] / 'other'
        self.run.mkdir()
        with self.assertRaisesRegex(ValueError, 'carrier_original_checkpoint_no_replay'): self.prepare()
        self.child(prepared)
        with self.assertRaisesRegex(ValueError, 'carrier_child_no_replay'): self.child(prepared)

    def test_active_and_reservation_and_claim_binding(self):
        for change, restore in (
            (lambda: setattr(self.dio, 'active', None), lambda: setattr(self.dio, 'active', {'task_id': self.task['task_id'], 'paths': self.paths})),
            (lambda: self.boundary.update(claim_id='wrong'), lambda: self.boundary.update(claim_id=self.task['claim_id'])),
            (lambda: self.task.update(worker_generation='wrong'), lambda: self.task.update(worker_generation='fixture-generation'))):
            change()
            with self.assertRaises(ValueError): self.prepare()
            restore()

    def test_pending_refuses_no_carrier(self):
        (self.cp.path / 'pending.json').write_bytes(b'{}')
        with self.assertRaises(ValueError): self.prepare()
        self.assertFalse(list(self.cp.path.glob('fixed-export-carrier-*')))

    def test_config_logging_include_path_and_env_override_before_preparation(self):
        for key in ('logfile', 'log_config', 'add_config_files', 'user_data_dir', 'db_url'):
            self.config[key] = 'PRIVATE_NOT_EXPORTED'; self.write_config()
            with self.assertRaisesRegex(ValueError, '^carrier_config_extra_or_writer_key$'): self.prepare()
            self.config.pop(key)
        self.write_config()
        with patch.dict(os.environ, {'FREQTRADE__LOGFILE': 'PRIVATE_NOT_EXPORTED'}):
            with self.assertRaisesRegex(ValueError, '^carrier_config_env_override$'): self.prepare()

    def test_implicit_and_unselected_strategy_refuse_before_list(self):
        cfg = self.paths['task'] / 'config.json'; cfg.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'implicit_config'): self.prepare()
        cfg.unlink()
        extra = self.layout['strategies_path'] / 'Other.py'; extra.write_bytes(b'raise AssertionError()')
        with self.assertRaisesRegex(ValueError, 'unselected_strategy'): self.prepare()

    def test_args_metadata_audit_escape_reject_before_checkpoint_commit(self):
        self.args.extend(['--logfile', 'elsewhere'])
        with self.assertRaisesRegex(ValueError, 'arguments_changed'): self.prepare()
        self.args = self.args[:-2]
        self.metadata['environment'][c.META_PREFIX + 'AUDIT_PATH'] = str(self.root / 'escape')
        with self.assertRaisesRegex(ValueError, 'owned_path_escape'): self.prepare()
        self.assertNotIn(c.FIELD, self.cp.load()[0]['reservations'][self.task['task_id']])

    def test_config_and_manifest_changed_child_refuses(self):
        prepared = self.prepare()
        self.config['stake_amount'] = 999; self.write_config()
        with self.assertRaisesRegex(ValueError, 'config_changed'): self.child(prepared)
        self.config.pop('stake_amount'); self.write_config()
        (Path(self.artifact['root']) / 'manifest.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, 'manifest_changed'): self.child(prepared)

    def test_child_environment_and_argv_cannot_add_override(self):
        prepared = self.prepare()
        prepared['environment']['FREQTRADE__LOGFILE'] = 'SECRET'
        with self.assertRaisesRegex(ValueError, 'config_env_override'): self.child(prepared)
        prepared['environment'].pop('FREQTRADE__LOGFILE')
        prepared['command'].append('--logfile')
        with self.assertRaisesRegex(ValueError, 'command_changed'): self.child(prepared)

    def test_child_expired_original_lease_is_not_grant(self):
        self.boundary['lease_expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError, 'live_original_lease_boundary_required'): self.prepare()

    def test_crash_after_commit_preserves_started_no_auto_issue(self):
        def fault(phase):
            if phase == 'head_durable': raise RuntimeError('FIXTURE_CRASH')
        self.cp.fault = fault
        with self.assertRaisesRegex(RuntimeError, 'FIXTURE_CRASH'): self.prepare()
        self.assertTrue((self.cp.path / 'pending.json').exists())
        self.assertEqual(self.cp.load()[0]['reservations'][self.task['task_id']]['status'], 'STARTED')
        with self.assertRaises(ValueError): self.prepare()

    def test_child_symlink_carrier_rejected(self):
        prepared = self.prepare()
        alias = self.cp.path / 'alias.json'; alias.symlink_to(prepared['command'][5])
        prepared['command'][5] = str(alias)
        with self.assertRaisesRegex(ValueError, 'reparse_rejected'): self.child(prepared)

    def test_hooks_before_init_start_and_log_writer_denied(self):
        prepared = self.prepare(); value, boundary = self.child(prepared)
        events = []
        class Backtesting:
            def __init__(self, config): self.config = config; events.append('init')
            def start(self): events.append('start')
        bt = SimpleNamespace(__file__=str(ENGINE / 'optimize/backtesting.py'), Backtesting=Backtesting)
        original = lambda *args, **kwargs: None
        storage = SimpleNamespace(__file__=str(ENGINE / 'optimize/optimize_reports/bt_storage.py'), store_backtest_results=original)
        bt.store_backtest_results = original
        logs = SimpleNamespace(__file__=str(ENGINE / 'loggers/__init__.py'), _create_log_config=lambda cfg: {'console': True})
        modules = {'freqtrade.optimize.backtesting': bt,
                   'freqtrade.optimize.optimize_reports.bt_storage': storage, 'freqtrade.loggers': logs}
        with patch.object(c.importlib, 'import_module', side_effect=lambda name: modules[name]):
            c.install_hooks(value, boundary, Path(prepared['command'][5]), prepared['command'][6])
        cfg = {'export': 'trades', 'backtest_cache': 'none', 'strategy': c.export.STRATEGY_NAME,
            'user_data_dir': self.layout['user_data_path'], 'datadir': self.layout['data_path'],
            'strategy_path': self.layout['strategies_path'], 'exportdirectory': self.run}
        b = bt.Backtesting(cfg); b.start(); self.assertEqual(events, ['init', 'start'])
        with self.assertRaisesRegex(ValueError, 'resolved_log_writer'): logs._create_log_config({'logfile': 'SECRET'})
        cfg['strategy_path'] = self.root
        with self.assertRaisesRegex(ValueError, 'resolved_path_changed'): b.start()
        self.assertEqual(events, ['init', 'start'])

    def test_original_worker_patch_only_one_method_and_order(self):
        raw = (B100 / 'storage-managed-sampling-candidate/base/local_worker_client.py').read_bytes()
        old, new = ast.parse(raw), ast.parse(build.patched_worker(raw))
        oc = next(n for n in old.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
        nc = next(n for n in new.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
        changed = [a.name for a, b in zip(oc.body, nc.body) if ast.dump(a) != ast.dump(b)]
        self.assertEqual(changed, ['_run_structured_backtest'])
        source = ast.unparse(next(n for n in nc.body if getattr(n, 'name', '') == changed[0]))
        self.assertLess(source.index('fixed_carrier.precheck'), source.index('_prepare_research_input_artifact'))
        self.assertLess(source.index('fixed_carrier.prepare'), source.index('backtest = self._run_process'))

    def test_original_worker_public_config_shape_is_accepted_without_preserved_extras(self):
        tree = ast.parse((B100 / 'storage-managed-sampling-candidate/base/local_worker_client.py').read_bytes())
        worker = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
        names = {'_freqtrade_api_server_block', '_freqtrade_2026_required_config_defaults',
                 '_apply_freqtrade_2026_required_config_defaults', '_write_public_freqtrade_config'}
        methods = [n for n in worker.body if isinstance(n, ast.FunctionDef) and n.name in names]
        namespace = {'json': json, 'Path': Path}
        cls = ast.ClassDef(name='OriginalConfig', bases=[], keywords=[], body=methods, decorator_list=[])
        exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), 'original_config_functions', 'exec'), namespace)
        builder = namespace['OriginalConfig']()
        builder._normalize_market_type = lambda params, pairs: 'futures'
        builder._normalize_pairs_for_market = lambda pairs, market: pairs
        builder._normalize_exchange_name = lambda params, market: 'binanceusdm'
        builder._deep_merge_preserve = lambda current, defaults: {**defaults, **current}
        builder._write_json_config_preserve = lambda path, config: (path, None, config)
        path = builder._write_public_freqtrade_config(self.layout, ['BTC/USDT:USDT'], self.task['params'])
        c.config_check(path.read_bytes())
        cfg = json.loads(path.read_bytes()); cfg['logfile'] = 'fixture-secret-path'
        with self.assertRaisesRegex(ValueError, 'extra_or_writer_key'): c.config_check(c.canon(cfg))

    def test_actual_isolated_launcher_import_and_order_with_explicit_non_engine_shims(self):
        launch = self.root / 'isolated'; launch.mkdir()
        (launch / 'qf_freqtrade_offline_launcher.py').write_bytes((HERE / 'runtime/qf_freqtrade_offline_launcher.py').read_bytes())
        # Only the launcher is real here. These declared shims cannot start FT or call a model.
        (launch / 'qf_ft_fixed_carrier.py').write_text('''from pathlib import Path
events=[]
class Export: ENGINE_PINS={}
export=Export(); LOGGER_SHA="fixture"
def child_load(path, sha, args, env):
    assert sha=="fixture-sha" and args==["backtesting"]
    events.append("child_load")
    return {"paths":{"engine":"fixture-only"}},None
def read(path, limit): return b"fixture"
def digest(raw): return "fixture"
def need(ok, code): assert ok,code
def install_hooks(*args): events.append("install_hooks")
''')
        (launch / 'qf_freqtrade_offline_metadata.py').write_text('''def install_from_env():
    import runpy,sys
    import qf_ft_fixed_carrier as c
    c.events.append("metadata")
    def finish(name,run_name):
        assert sys.flags.isolated==1 and sys.dont_write_bytecode
        assert name=="freqtrade" and sys.argv==["freqtrade","backtesting"]
        assert c.events==["child_load","metadata","install_hooks"]
        print("FIXTURE_ISOLATED_ORDER_PASS_NO_ENGINE")
    runpy.run_module=finish
''')
        with patch('subprocess.Popen', REAL_POPEN):
            result = subprocess.run([sys.executable, '-I', '-B', str(launch / 'qf_freqtrade_offline_launcher.py'),
                '--qf-fixed-carrier', str(self.root / 'not-read-by-shim'), 'fixture-sha', 'backtesting'],
                capture_output=True, text=True, timeout=5, env={})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'FIXTURE_ISOLATED_ORDER_PASS_NO_ENGINE')


if __name__ == '__main__':
    unittest.main(verbosity=2)
