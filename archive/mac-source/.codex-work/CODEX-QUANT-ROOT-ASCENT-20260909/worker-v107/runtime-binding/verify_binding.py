"""All generated test evidence stays in this staged candidate directory."""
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
import test_binding

original = tempfile.TemporaryDirectory


def owned_temp(*args, **kwargs):
    kwargs['dir'] = ROOT
    return original(*args, **kwargs)


output = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', owned_temp):
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(test_binding.suite())
(ROOT/'TEST_OUTPUT.txt').write_text(output.getvalue())
worker_root = ROOT.parent
seal = json.loads((worker_root/'RELEASE.json').read_bytes())
unchanged = all(hashlib.sha256((worker_root/name).read_bytes()).hexdigest() == expected
                for name, expected in seal['files'].items())
receipt = dict(passed=result.wasSuccessful(), tests=result.testsRun,
    failures=len(result.failures), errors=len(result.errors), sealed107_unchanged=unchanged,
    synthetic_only=True, real_native_export_read=False, live_writes=False, dispatch=False)
(ROOT/'verification.json').write_text(json.dumps(receipt, indent=2)+'\n')
print(output.getvalue())
print(json.dumps(receipt, indent=2))
raise SystemExit(0 if result.wasSuccessful() and unchanged else 1)
