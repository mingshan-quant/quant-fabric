"""Create-only local test receipt; exactly one isolated launcher shim subprocess."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent
for name in ('TEST_OUTPUT.txt', 'TEST_RESULT.json'):
    assert not (ROOT / name).exists(), 'preserve previous receipt'
spec = importlib.util.spec_from_file_location('test_carrier', ROOT / 'test_carrier.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(module))
with (ROOT / 'TEST_OUTPUT.txt').open('x') as f:
    f.write(output.getvalue())
with (ROOT / 'TEST_RESULT.json').open('x') as f:
    json.dump({'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
        'passed': result.wasSuccessful(), 'engine_runs': 0, 'Windows_runs': 0, 'Provider_calls': 0,
        'isolated_launcher_shim_subprocesses': 1,
        'original_DIO_guard_and_checkpoint_used': True,
        'claim_owner_and_storage_admission': 'EXPLICIT_FIXTURE_NOT_PRODUCTION_QUALIFICATION',
        'engine_imports': 'EXPLICIT_MODULE_SHIMS_NOT_NATIVE_FT',
        'source_sha256': hashlib.sha256((ROOT / 'runtime/qf_ft_fixed_carrier.py').read_bytes()).hexdigest(),
        'launcher_sha256': hashlib.sha256((ROOT / 'runtime/qf_freqtrade_offline_launcher.py').read_bytes()).hexdigest(),
        'test_sha256': hashlib.sha256((ROOT / 'test_carrier.py').read_bytes()).hexdigest()}, f, indent=2)
    f.write('\n')
print(output.getvalue())
raise SystemExit(0 if result.wasSuccessful() else 1)
