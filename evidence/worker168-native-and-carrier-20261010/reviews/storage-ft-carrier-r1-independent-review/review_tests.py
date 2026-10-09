"""Non-author carrier review: immutable inputs, scoped writes, one declared non-engine child."""
import ast
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
B100 = HERE.parent
SOURCE = B100/'storage-ft-carrier-r1'
FIXED = HERE/'fixed'
EXPECTED = 'a1cf22671c0c731b3b40d8c7a441af5b6228651f29102eace720fb51efc3c428'
sha = lambda raw: hashlib.sha256(raw).hexdigest()
encode = lambda value: (json.dumps(value, ensure_ascii=True, indent=2)+'\n').encode()
CHILDREN = []
OBSERVATIONS = []


def audit(event, args):
    if event.startswith('socket.') or event in {'os.system', 'os.posix_spawn'}:
        raise AssertionError('review_network_or_shell_forbidden')
    if event == 'subprocess.Popen':
        executable, argv, cwd, env = args
        script = Path(argv[3]) if isinstance(argv, list) and len(argv) > 3 else Path('/')
        assert executable == sys.executable and argv[1:3] == ['-I', '-B']
        assert script.is_relative_to(FIXED) and script.parent.name == 'isolated'
        assert argv[4:] == ['--qf-fixed-carrier', str(script.parent.parent/'not-read-by-shim'), 'fixture-sha', 'backtesting']
        assert env == {} and len(CHILDREN) == 0
        assert b'FIXTURE_ISOLATED_ORDER_PASS_NO_ENGINE' in (script.parent/'qf_freqtrade_offline_metadata.py').read_bytes()
        assert b'class Export: ENGINE_PINS={}' in (script.parent/'qf_ft_fixed_carrier.py').read_bytes()
        CHILDREN.append('isolated_launcher_non_engine_shim')
    paths = []
    if event == 'open' and not isinstance(args[0], int):
        mode, flags = args[1:3]
        if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)):
            paths.append(args[0])
    if event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.utime'}:
        paths.append(args[0])
    if event in {'os.rename', 'os.link', 'os.symlink'}:
        paths.extend(args[:2])
    for item in paths:
        if isinstance(item, (str, bytes, os.PathLike)):
            path = Path(item)
            if path.is_absolute() and not path.is_relative_to(HERE):
                raise AssertionError('review_write_outside_owned_directory')


sys.addaudithook(audit)


def verify_source():
    raw = (SOURCE/'MANIFEST.json').read_bytes()
    assert sha(raw) == EXPECTED
    value = json.loads(raw)
    assert len(value['files']) == 15 and sum(r['bytes'] for r in value['files']) == 94186
    for row in value['files']:
        path = B100/row['path']
        assert path.is_relative_to(SOURCE) and '..' not in Path(row['path']).parts and not path.is_symlink()
        data = path.read_bytes()
        assert len(data) == row['bytes'] and sha(data) == row['sha256']
    return value


manifest = verify_source()
for row in manifest['files']:
    src = B100/row['path']
    dst = FIXED/src.relative_to(SOURCE)
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes()
    if dst.exists():
        assert dst.read_bytes() == raw
    else:
        with dst.open('xb') as f:
            f.write(raw)

# Only test locator B100 is adapted in memory; every copied candidate byte remains exact.
author = types.ModuleType('isolated_author_carrier_tests')
author.__file__ = str(FIXED/'test_carrier.py')
sys.modules[author.__name__] = author
raw = (FIXED/'test_carrier.py').read_text()
assert raw.count('B100 = HERE.parent') == 1
adapted = raw.replace('B100 = HERE.parent', 'B100 = Path('+repr(str(B100))+')', 1)
exec(compile(adapted, author.__file__, 'exec'), author.__dict__)
c = author.c


class Independent(unittest.TestCase):
    def setUp(self):
        self.f = author.CarrierTests('test_actual_checkpoint_started_carrier_and_secret_not_persisted')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def test_original_patched_parent_reaches_exact_carrier_before_process(self):
        f = self.f
        original = (B100/'storage-managed-sampling-candidate/base/local_worker_client.py').read_bytes()
        tree = ast.parse(author.build.patched_worker(original))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
        fn = next(n for n in cls.body if getattr(n, 'name', '') == '_run_structured_backtest')
        namespace = {'Path': Path, 'math': math, 're': re, 'os': os}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), 'actual_patched_callsite', 'exec'), namespace)
        worker = f.worker
        worker._prepare_research_input_artifact = lambda *a: dict(f.artifact, requested=True)
        worker._freqtrade_layout = lambda *a: dict(f.layout)
        worker._ensure_freqtrade_dirs = lambda *a: None
        worker._resolve_backtest_strategy = lambda *a, **k: (c.export.STRATEGY_NAME, f.strategy, {})
        worker._normalize_market_type = lambda *a: 'futures'
        worker._normalize_pairs_for_market = lambda pairs, market: pairs
        worker._freqai_backtest_profile = lambda *a: {'enabled': False}
        worker._write_public_freqtrade_config = lambda *a: f.layout['config_path']
        worker._read_json_config_safe = lambda *a: f.config
        worker._prepare_backtest_data = lambda *a: {'all_ready': True}
        worker._prepare_feature_sidecars = lambda *a: {'all_ready': True, 'environment': {}}
        worker._prepare_deterministic_validator_metadata = lambda *a, **k: f.metadata
        worker._backtest_input_dataset_manifest = lambda *a: {}
        calls = []
        class BeforeEngine(Exception): pass
        def stop(command, **kwargs):
            calls.append((command, kwargs))
            raise BeforeEngine()
        worker._run_process = stop
        cost = types.ModuleType('qf_freqtrade_cost_consumer')
        cost.requested = lambda params: False
        with patch.dict(sys.modules, {'qf_freqtrade_cost_consumer': cost}):
            with self.assertRaises(BeforeEngine):
                namespace['_run_structured_backtest'](worker, f.task['task_id'], f.task['params'])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0][1:3], ['-I', '-B'])
        self.assertEqual(calls[0][0][4], '--qf-fixed-carrier')
        self.assertIn(c.FIELD, f.cp.load()[0]['reservations'][f.task['task_id']])

    def test_child_claim_change_after_prepare_rejected_without_refund(self):
        f = self.f
        prepared = f.prepare()
        state, head = f.cp.load()
        state['reservations'][f.task['task_id']]['claim_id'] = 'different-fixture-claim'
        with f.dio._guard() as boundary:
            f.cp.commit(state, head, boundary, 'fixture-claim-change')
        with self.assertRaisesRegex(ValueError, 'carrier_checkpoint_binding_changed'):
            f.child(prepared)
        self.assertEqual(f.cp.load()[0]['reservations'][f.task['task_id']]['status'], 'STARTED')
        self.assertFalse(list(f.cp.path.glob('fixed-export-child-*.once')))

    def test_expired_after_child_consumption_retains_once_and_started(self):
        f = self.f
        prepared = f.prepare()
        value, boundary = f.child(prepared)
        value['lease_expires_at'] = (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError, 'carrier_start_lease_expired'):
            c.recheck(value, Path(prepared['command'][5]), prepared['command'][6])
        self.assertEqual(len(list(f.cp.path.glob('fixed-export-child-*.once'))), 1)
        self.assertEqual(f.cp.load()[0]['reservations'][f.task['task_id']]['status'], 'STARTED')
        with self.assertRaisesRegex(ValueError, 'carrier_original_checkpoint_no_replay'):
            f.prepare()

    def test_engine_pin_refusal_does_not_delete_child_or_original_files(self):
        f = self.f
        prepared = f.prepare()
        value, boundary = f.child(prepared)
        run_file = f.run/'prior-observation.json'
        run_file.write_bytes(b'ORIGINAL_FIXTURE_RESULT')
        original_read = c.read
        def wrong(path, limit):
            return b'NOT_THE_ENGINE' if str(path).endswith('optimize/backtesting.py') else original_read(path, limit)
        with patch.object(c, 'read', side_effect=wrong):
            with self.assertRaisesRegex(ValueError, 'carrier_engine_pin_changed'):
                c.install_hooks(value, boundary, Path(prepared['command'][5]), prepared['command'][6])
        self.assertEqual(run_file.read_bytes(), b'ORIGINAL_FIXTURE_RESULT')
        self.assertEqual(len(list(f.cp.path.glob('fixed-export-child-*.once'))), 1)

    def test_new_control_files_measured_not_export_or_whole_task_budget(self):
        f = self.f
        before = {x.name: len(x.read_bytes()) for x in f.cp.path.iterdir() if x.is_file()}
        prepared = f.prepare()
        f.child(prepared)
        after = {x.name: len(x.read_bytes()) for x in f.cp.path.iterdir() if x.is_file()}
        new = {k: v for k, v in after.items() if k not in before}
        self.assertEqual(len([k for k in new if k.startswith('fixed-export-carrier-')]), 1)
        self.assertEqual(len([k for k in new if k.startswith('fixed-export-child-')]), 1)
        self.assertTrue(any(k.startswith('intent-') for k in new))
        self.assertTrue(any(k.startswith('state-') for k in new))
        self.assertIsNone(c.export.data_file_bound()['whole_task_bound'])
        OBSERVATIONS.append({'case': 'synthetic_control_delta_not_allocated_or_admission',
            'new_file_logical_sizes': new, 'new_logical_bytes': sum(new.values()),
            'not_a_real_allocation_or_2GB_baseline': True})

    def test_parent_config_rejection_precedes_new_carrier_write(self):
        f = self.f
        before = {x.name: sha(x.read_bytes()) for x in f.cp.path.iterdir() if x.is_file()}
        f.config['log_config'] = {'handlers': {'file': {'filename': 'PRIVATE_FIXTURE_PATH'}}}
        f.write_config()
        with self.assertRaisesRegex(ValueError, 'carrier_config_extra_or_writer_key'):
            f.prepare()
        after = {x.name: sha(x.read_bytes()) for x in f.cp.path.iterdir() if x.is_file()}
        self.assertEqual(before, after)


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(author),
                               unittest.defaultTestLoader.loadTestsFromTestCase(Independent)])
    out = io.StringIO()
    result = unittest.TextTestRunner(stream=out, verbosity=2).run(suite)
    verify_source()
    print(out.getvalue())
    values = {'TEST_OUTPUT.txt': out.getvalue().encode(), 'TEST_RESULTS.json': encode({
        'tests': result.testsRun, 'reused_author_tests': 16, 'independent_tests': 6,
        'passed': result.wasSuccessful(), 'errors': len(result.errors), 'failures': len(result.failures),
        'declared_non_engine_children': CHILDREN, 'candidate_unchanged_after_tests': True,
        'native_Windows_or_FT_engine_runs': 0, 'Provider_calls': 0, 'Hub_calls': 0,
        'authority': 'SYNTHETIC_FIXTURE_ONLY_NO_PRODUCTION_ADMISSION',
        'test_locator_only_adaptation': 'B100 absolute original dependency root; candidate bytes unchanged'}),
        'CONTROL_WRITE_OBSERVATION.json': encode(OBSERVATIONS)}
    if '--no-receipts' not in sys.argv:
        for name, raw in values.items():
            with (HERE/name).open('xb') as f:
                f.write(raw)
    raise SystemExit(not result.wasSuccessful())
