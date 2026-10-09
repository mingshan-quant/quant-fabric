"""Original export-body fixtures. No FT run; orjson/Arrow are explicit shims."""
import ast
from copy import deepcopy
import gzip
import importlib.util
import io
import json
import logging
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from typing import Any, TextIO
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
sys.path.insert(0, str(B100/'storage-managed-sampling-candidate/runtime'))
spec = importlib.util.spec_from_file_location('fixed_export', HERE/'candidate/fixed_export.py')
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
ENGINE = HERE/'sources/engine/freqtrade'
PARENT = B100/'research-parent-context-candidate/fixture-package/11_packages'
TASK = json.loads((PARENT/'research_programs/fixture-throttle12-parent-improvement/trial.task.json').read_bytes())
MANIFEST = (PARENT/'research_artifacts/qf_research_artifact_fixture-throttle12-parent-improvement-trial_v1.json').read_bytes()
INPUT_SHA = f.sha(f.encoded({'task_type': TASK['task_type'], 'params': TASK['params']}))
STRATEGY = TASK['params']['strategy_file_content'].encode()
assert f.sha(STRATEGY) == f.STRATEGY_SHA


class Frame:
    def __init__(self, data=b'FIXTURE_FEATHER_NOT_NATIVE'):
        self.data = data
    def reset_index(self): return self
    def to_feather(self, stream, **kwargs): stream.write(self.data)


def original_body():
    # Execute only the named original serializers/export functions, not engine code.
    ns = dict(Path=Path, DataFrame=Frame, BacktestResultType=dict, Any=Any, TextIO=TextIO,
        BytesIO=io.BytesIO, StringIO=io.StringIO, ZipFile=zipfile.ZipFile,
        ZIP_DEFLATED=zipfile.ZIP_DEFLATED, logger=logging.getLogger('fixture'), gzip=gzip,
        sanitize_config=lambda x: deepcopy(x), LAST_BT_RESULT_FN='.last_result.json',
        RunMode=SimpleNamespace(OTHER='other', BACKTEST='backtest'),
        orjson=SimpleNamespace(OPT_SERIALIZE_NUMPY=1, dumps=lambda v, **kw: json.dumps(v, default=str, separators=(',', ':')).encode()))
    selections = [ ('misc.py', {'dump_json_to_file', 'file_dump_json'}),
        ('optimize/backtest_caching.py', {'get_backtest_metadata_filename'}),
        ('optimize/optimize_reports/bt_storage.py', {'_generate_filename', 'store_backtest_results'}) ]
    for path, names in selections:
        tree = ast.parse((ENGINE/path).read_bytes())
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert len(functions) == len(names)
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(ENGINE/path), 'exec'), ns)
    return ns['store_backtest_results']


class FixedExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.out = self.root/'out'; self.out.mkdir()
        self.strategy = self.root/(f.STRATEGY_NAME+'.py'); self.strategy.write_bytes(STRATEGY)
        self.original = original_body()
        self.boundary = self.make()
        self.config = dict(exportdirectory=self.out, export='trades', backtest_cache='none',
            strategy=f.STRATEGY_NAME, timeframe='1h', timerange='20250601-20260712',
            max_open_trades=1, exchange={'pair_whitelist':['BTC/USDT:USDT']},
            original_config={'fixture': 'PUBLIC_ONLY'}, runmode='backtest')
        self.stats = {'metadata': {'fixture': True}, 'strategy': {f.STRATEGY_NAME: {'trades': [], 'profit': -1}},
                      'strategy_comparison': []}
        self.kw = dict(strategy_files={f.STRATEGY_NAME: str(self.strategy)},
                       market_change_data=Frame(), wallet_summary={f.STRATEGY_NAME: Frame()}, analysis_results={})

    def make(self):
        return f.FixedExport(TASK, MANIFEST, INPUT_SHA, self.out, self.strategy)

    def run_export(self):
        return self.boundary.run(self.original, self.config, self.stats, '2026-10-10_06-00-00', **self.kw)

    def test_original_body_same_members_metadata_no_stats_mutation(self):
        gold = self.root/'gold'; gold.mkdir(); cfg = dict(self.config, exportdirectory=gold)
        original_stats = deepcopy(self.stats)
        expected = self.original(cfg, self.stats, '2026-10-10_06-00-00', **self.kw)
        actual = self.run_export()
        with zipfile.ZipFile(expected) as a, zipfile.ZipFile(actual) as b:
            self.assertEqual(a.namelist(), b.namelist()); self.assertEqual(len(b.namelist()), 5)
            self.assertEqual([a.read(n) for n in a.namelist()], [b.read(n) for n in b.namelist()])
        self.assertEqual(self.stats, original_stats)
        for p in gold.iterdir():
            if p.suffix == '.json': self.assertEqual(p.read_bytes(), (self.out/p.name).read_bytes())
        self.assertEqual(json.loads((self.out/'.qf-fixed-export.result').read_bytes())['status'], 'EXPORT_CAPTURE_COMPLETE_NOT_ACCEPTANCE')

    def test_non_native_receipt_does_not_turn_invalid_trade_count_into_acceptance(self):
        self.stats['strategy'][f.STRATEGY_NAME]['trades'] = [{'fixture': i} for i in range(1001)]
        path = self.run_export()
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith('.json') and not n.endswith('_config.json'))
            self.assertEqual(len(json.loads(z.read(name))['strategy'][f.STRATEGY_NAME]['trades']), 1001)

    def test_capture_overflow_writes_only_failure_receipts_no_refund(self):
        with patch.object(f, 'MEMBER_LIMIT', 64):
            with self.assertRaisesRegex(f.Held, 'EXPORT_BYTE_LIMIT'): self.run_export()
        self.assertEqual({p.name for p in self.out.iterdir()}, {'.qf-fixed-export.intent', '.qf-fixed-export.result'})
        receipt = json.loads((self.out/'.qf-fixed-export.result').read_bytes())
        self.assertFalse(receipt['risk_released']); self.assertFalse(receipt['complete_result_preserved'])

    def test_zip_central_directory_and_compression_overflow(self):
        with patch.object(f, 'ZIP_LIMIT', 80):
            with self.assertRaises(f.Held): self.run_export()
        self.assertFalse(list(self.out.glob('*.zip')))

    def test_unicode_limits_count_utf8_not_characters(self):
        b = f.LimitedText(5); b.write('\u4e2d')
        with self.assertRaises(f.Held): b.write('\u6587')
        self.assertEqual(b.getvalue(), '\u4e2d')

    def test_byte_seek_and_rewrite_do_not_grow_beyond_limit(self):
        b = f.LimitedBytes(8); b.write(b'12345678'); b.seek(0); b.write(b'XY')
        self.assertEqual(b.getvalue(), b'XY345678')
        with self.assertRaises(f.Held): b.seek(9)
        with self.assertRaises(f.Held): b.truncate(9)

    def test_partial_write_preserved_and_restart_never_reexports(self):
        create = self.boundary._create
        def failing(path, raw, limit):
            if path.suffix == '.zip':
                with path.open('xb') as stream: stream.write(raw[:13])
                raise OSError('DO_NOT_EXPORT_PRIVATE_FIXTURE')
            return create(path, raw, limit)
        with patch.object(self.boundary, '_create', side_effect=failing):
            with self.assertRaisesRegex(f.Held, '^EXPORT_IO_OR_SERIALIZER_FAILURE$'): self.run_export()
        archive = next(self.out.glob('*.zip')); self.assertEqual(archive.stat().st_size, 13)
        self.assertNotIn(b'DO_NOT_EXPORT', (self.out/'.qf-fixed-export.result').read_bytes())
        with self.assertRaisesRegex(f.Held, '^EXPORT_NO_AUTOMATIC_REPLAY$'):
            self.make().run(self.original, self.config, self.stats, '2026-10-10_06-00-00', **self.kw)
        self.assertEqual(archive.stat().st_size, 13)

    def test_existing_result_not_overwritten(self):
        p = self.out/'.last_result.json'; p.write_bytes(b'original')
        with self.assertRaisesRegex(f.Held, '^EXPORT_PREEXISTING_NO_REPLAY$'): self.run_export()
        self.assertEqual(p.read_bytes(), b'original')

    def test_single_attempt_even_after_success(self):
        self.run_export()
        with self.assertRaisesRegex(f.Held, '^EXPORT_NO_AUTOMATIC_REPLAY$'): self.run_export()

    def test_task_input_strategy_and_member_identity_negative(self):
        task = deepcopy(TASK); task['params']['timeframe'] = '5m'
        with self.assertRaisesRegex(f.Held, '^INPUT_IDENTITY_CHANGED$'):
            f.FixedExport(task, MANIFEST, INPUT_SHA, self.out, self.strategy)
        with self.assertRaisesRegex(f.Held, '^INPUT_MANIFEST_CHANGED$'):
            f.FixedExport(TASK, MANIFEST+b' ', INPUT_SHA, self.out, self.strategy)
        self.strategy.write_bytes(STRATEGY.replace(b'\n', b' ', 1))
        with self.assertRaisesRegex(f.Held, '^STRATEGY_FILE_CHANGED$'): self.make()

    def test_extra_strategy_parameter_file_refused_before_read(self):
        self.strategy.with_suffix('.json').write_bytes(b'FIXTURE_PRIVATE_NOT_READ')
        with self.assertRaisesRegex(f.Held, '^STRATEGY_PARAMETER_FILE_UNSELECTED$'): self.run_export()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_different_engine_scope_and_root_rejected(self):
        for key, val in [('export', 'signals'), ('backtest_cache', 'day'), ('timeframe_detail', '1m')]:
            with self.subTest(key=key):
                self.boundary = self.make(); cfg = dict(self.config, **{key:val})
                with self.assertRaises(f.Held): self.boundary.run(self.original, cfg, self.stats, '2026-10-10_06-00-00', **self.kw)
        self.boundary = self.make(); self.config['exportdirectory'] = self.root
        with self.assertRaisesRegex(f.Held, '^EXPORT_ROOT_CHANGED$'): self.run_export()

    def test_plain_paths_reject_link(self):
        link = self.root/'alias'; link.symlink_to(self.out, target_is_directory=True)
        with self.assertRaises(ValueError): f.FixedExport(TASK, MANIFEST, INPUT_SHA, link, self.strategy)

    def test_original_callsite_hook_pin_and_double_install(self):
        storage = SimpleNamespace(__file__=str(ENGINE/'optimize/optimize_reports/bt_storage.py'), store_backtest_results=self.original)
        backtesting = SimpleNamespace(store_backtest_results=self.original)
        self.assertIs(f.install(backtesting, storage, self.boundary), self.original)
        with self.assertRaisesRegex(f.Held, '^EXPORT_HOOK_ALREADY_CHANGED$'): f.install(backtesting, storage, self.boundary)
        result = backtesting.store_backtest_results(self.config, self.stats, '2026-10-10_06-00-00', **self.kw)
        self.assertTrue(result.exists())

    def test_recomputable_bound_not_whole_task_or_admission(self):
        bound = f.data_file_bound(4096)
        self.assertEqual(bound['logical_bytes'], 34615296)
        self.assertEqual(bound['allocated_file_data_bytes'], 34615296)
        self.assertIsNone(bound['whole_task_bound']); self.assertFalse(bound['admission'])


if __name__ == '__main__':
    output = io.StringIO()
    with patch.object(socket, 'socket', side_effect=AssertionError('network forbidden')), \
         patch.object(subprocess, 'Popen', side_effect=AssertionError('process forbidden')):
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FixedExportTests))
    with (HERE/'TEST_OUTPUT.txt').open('x') as stream: stream.write(output.getvalue())
    receipt = dict(tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors), passed=result.wasSuccessful(),
        original_function_body_used=True, orjson_and_arrow='LOCAL_EXPLICIT_SHIMS_NOT_NATIVE_QUALIFICATION',
        engine_runs=0, Windows_execution=False, Provider_calls=0, Hub_test_calls=0, source_published=False,
        whole_task_bound=None, grant=False, independent_acceptance=False,
        source_sha256=f.sha((HERE/'candidate/fixed_export.py').read_bytes()))
    with (HERE/'TEST_RESULT.json').open('x') as stream: json.dump(receipt, stream, indent=2); stream.write('\n')
    print(output.getvalue(), end=''); print(json.dumps(receipt))
    raise SystemExit(not result.wasSuccessful())
