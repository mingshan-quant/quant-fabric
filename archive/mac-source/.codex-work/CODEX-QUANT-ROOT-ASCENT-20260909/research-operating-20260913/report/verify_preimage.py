"""Isolated original-code behavioral recovery, not a production rollback."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B / 'preimage/10_scripts'))
spec = importlib.util.spec_from_file_location('restored_behavior_tests',
    B.parents[1] / 'monitor-daily-20260911/tests/test_reporting.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.BASE = B
suite = unittest.TestSuite()
for name in ('PureTests', 'PreviousWindowTests', 'StorageTests', 'DeliveryTests'):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(getattr(module, name)))
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
record = {'mode': 'EXACT_PREIMAGE_MODULES_ISOLATED_SYNTHETIC_BEHAVIOR', 'run': result.testsRun,
    'failures': len(result.failures), 'errors': len(result.errors), 'raw_output': stream.getvalue(),
    'live_rollback': False, 'production_writes': 0,
    'restore_operating_module': module.report.__file__, 'restore_snapshot_module': module.provider.__file__}
(B / 'preimage-behavior-result.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n')
print(json.dumps({k:v for k,v in record.items() if k != 'raw_output'}, ensure_ascii=False,indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
