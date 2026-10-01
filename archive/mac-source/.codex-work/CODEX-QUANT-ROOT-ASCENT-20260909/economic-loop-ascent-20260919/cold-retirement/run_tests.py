"""Persist local synthetic test output and code hashes; no network/Hub calls."""
import datetime
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import test_retirement

stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
output = BASE / ('offline-tests-' + stamp)
output.mkdir(mode=0o700)
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(test_retirement.RetirementTests))
with (output / 'raw.txt').open('x') as handle:
    handle.write(stream.getvalue())
receipt = {'status': 'OFFLINE_TESTS_PASSED' if result.wasSuccessful() else 'OFFLINE_TESTS_FAILED',
    'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
    'platform': sys.platform, 'python': sys.version, 'hub_writes': False, 'real_source_deleted': False,
    'test_boundary': 'Synthetic local trees. Production observations injected. Frozen common.inventory reused; only Mac empty fixture xattrs and rename syscall are adapted. On Linux the real renameat2 function is exercised.',
    'files': {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest()
              for name in ('retire.py', 'control.py', 'test_retirement.py', 'run_tests.py')},
    'frozen_common_sha256': hashlib.sha256((BASE.parent / 'hermes-upgrade/cold-archive/common.py').read_bytes()).hexdigest()}
with (output / 'receipt.json').open('x') as handle:
    json.dump(receipt, handle, indent=2)
    handle.write('\n')
print(stream.getvalue(), end='')
print(json.dumps({'receipt': str(output / 'receipt.json'), **receipt}, indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
