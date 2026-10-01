"""Read-only base regressions; all test outputs stay in worker-transport."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


legacy = load('legacy_tests', ROOT.parent / 'worker-tests/test_cashflow.py')
staged = load('staged_worker', ROOT / 'local_worker_client.py')
legacy.worker_module = staged
suite = unittest.TestSuite()
for cls in (legacy.CashflowTests, legacy.LoaderTests):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
for name in ('test_no_promotion_even_valid_development_cashflows',
             'test_worker_pipeline_success_and_mismatch_status_gate',
             'test_worker_pipeline_unknown_fee_and_parser_failure'):
    suite.addTest(legacy.WorkerIntegrationTests(name))
original_temporary = tempfile.TemporaryDirectory


def owned_temporary(*args, **kwargs):
    kwargs['dir'] = ROOT
    return original_temporary(*args, **kwargs)


with patch.object(tempfile, 'TemporaryDirectory', owned_temporary):
    result = unittest.TextTestRunner(verbosity=1).run(suite)
assert result.wasSuccessful()
instance = staged.LocalWorker.__new__(staged.LocalWorker)
kepler = load('kepler_worker', ROOT.parent / 'economic-audit/candidate/patched/local_worker_client.py')
kepler_instance = kepler.LocalWorker.__new__(kepler.LocalWorker)
for pct, ratio in ((None, .12), (0, .12), (-3, .12), (None, -.12)):
    data = legacy.exported()
    data['strategy']['Control'].update(profit_total_pct=pct, profit_total=ratio)
    args = (data, 'Control', 'TEST/USDT:USDT', '5m', '20260101-20260102', None,
            {'stdout': '', 'stderr': ''}, legacy.params())
    actual = instance._extract_backtest_metrics(*args)
    assert actual == kepler_instance._extract_backtest_metrics(*args)
    assert actual['profit_total_pct'] == (pct if pct is not None else ratio * 100)
receipt = json.loads((ROOT / 'CAS_RECEIPT.json').read_text())
manifest = json.loads((ROOT / 'local-worker-client_windows_v1_v104_manifest.json').read_text())
with zipfile.ZipFile(ROOT / 'local-worker-client_windows_v1_v104.zip') as archive:
    for item in manifest['files']:
        assert hashlib.sha256(archive.read(item['path'])).hexdigest() == item['sha256']
for name, expected in receipt['cas_bases'].items():
    assert hashlib.sha256((ROOT.parent / name).read_bytes()).hexdigest() == expected
summary = dict(legacy_regression_tests=result.testsRun, passed=True,
               kepler_exact_extraction_controls=4, all_package_members_hash_verified=True,
               cas_bases_unchanged=True, hub_access=False, published=False)
(ROOT / 'verification.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary))
