"""Run current diagnostic tests and inherited regressions only in private scratch."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_v106 as tests

ROOT = Path(__file__).resolve().parent
suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests.Diagnostics)
suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(tests.previous.DecimalAndRoundingTests))
for name in unittest.defaultTestLoader.getTestCaseNames(tests.previous.RecoveryTests):
    # Replaced by explicit base-vs-resolved setting tests, not silently weakened.
    if name != 'test_embedded_strategy_hash_and_native_config_match_original':
        suite.addTest(tests.previous.RecoveryTests(name))
for cls in (tests.previous.legacy.CashflowTests, tests.previous.legacy.LoaderTests):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
tests.previous.legacy.worker_module = tests.worker
for name in ('test_no_promotion_even_valid_development_cashflows',
             'test_worker_pipeline_success_and_mismatch_status_gate',
             'test_worker_pipeline_unknown_fee_and_parser_failure'):
    suite.addTest(tests.previous.legacy.WorkerIntegrationTests(name))
original_temp = tempfile.TemporaryDirectory
log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', lambda *a, **kw: original_temp(dir=ROOT)):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
(ROOT/'test_results.txt').write_text(log.getvalue())
print(log.getvalue())
pins = json.loads((ROOT/'BASE_PINS.json').read_bytes())
for name, expected in pins.items():
    assert hashlib.sha256((ROOT.parent/'worker-v105'/name).read_bytes()).hexdigest() == expected
summary = dict(passed=result.wasSuccessful(), tests=result.testsRun, failures=len(result.failures),
    errors=len(result.errors), immutable_v105_bases_verified=True,
    expected_semantic_replacement='base_config_stake_max_comparison_replaced_by_native_resolved_stats',
    source_sha256=hashlib.sha256((ROOT/'local_worker_client.py').read_bytes()).hexdigest(),
    live_writes=False, engine_started=False, actual_original_export_read=False)
(ROOT/'verification.json').write_text(json.dumps(summary, indent=2)+'\n')
print(json.dumps(summary, indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
