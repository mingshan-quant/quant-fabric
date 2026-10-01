"""Run actual staged108 checks using owned scratch; never mutate sealed parents."""
import difflib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
import test_v108

original = tempfile.TemporaryDirectory
def owned(*args, **kwargs):
    kwargs['dir'] = ROOT
    return original(*args, **kwargs)

stream = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', owned):
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(test_v108.suite())
(ROOT/'TEST_OUTPUT.txt').write_text(stream.getvalue())
pins = json.loads((ROOT/'BASE_PINS.json').read_bytes())
unchanged = all(hashlib.sha256((ROOT.parent/'worker-v107'/name).read_bytes()).hexdigest() == expected
                for name, expected in pins['worker-v107'].items())
receipt = dict(passed=result.wasSuccessful(), tests=result.testsRun, failures=len(result.failures),
    errors=len(result.errors), sealed107_unchanged=unchanged, inherited107_tests=93,
    source_sha256=hashlib.sha256((ROOT/'local_worker_client.py').read_bytes()).hexdigest(),
    live_writes=False, engine_started=False, synthetic_only=True, formal_acceptance=False)
(ROOT/'verification.json').write_text(json.dumps(receipt, indent=2)+'\n')
diff = ''.join(difflib.unified_diff((ROOT.parent/'worker-v107/local_worker_client.py').read_text().splitlines(True),
    (ROOT/'local_worker_client.py').read_text().splitlines(True), fromfile='a/local_worker_client.py', tofile='b/local_worker_client.py'))
(ROOT/'v108-source.patch').write_text(diff)
print(stream.getvalue())
print(json.dumps(receipt, indent=2))
raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)
