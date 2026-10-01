"""Record current realistic consumer + Main custody checks in private scratch."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRATCH = Path(__file__).resolve().parent
BASE = SCRATCH.parent.parent
sys.dont_write_bytecode = True
suite = unittest.TestSuite()
modules = {}
paths = ('tests/test_original_export_consumer.py', 'tests/test_original_custody.py',
         'candidate/original_export_consumer.py', 'candidate/original_export_custody.py')
pins = {name:hashlib.sha256((BASE/name).read_bytes()).hexdigest() for name in paths}
counts = {}
for name in ('test_original_export_consumer', 'test_original_custody'):
    spec = importlib.util.spec_from_file_location(name, BASE/'tests'/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    modules[name] = module
    selected = unittest.defaultTestLoader.loadTestsFromModule(module)
    counts[name] = selected.countTestCases()
    suite.addTests(selected)
original = tempfile.TemporaryDirectory
log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', lambda *a, **kw: original(dir=SCRATCH)):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
(SCRATCH/'v106_current_scope_output.txt').write_text(log.getvalue())
unchanged = all(hashlib.sha256((BASE/name).read_bytes()).hexdigest() == value for name,value in pins.items())
summary = dict(passed=result.wasSuccessful() and unchanged, tests=result.testsRun,
    counts=counts, failures=len(result.failures), errors=len(result.errors),
    tested_source_sha256=pins, sources_unchanged_during_run=unchanged,
    sealed_worker_pins=modules['test_original_export_consumer'].WORKER_PINS,
    fixture_semantics='original_config_before_cli_native_resolved_stats_v106',
    economic_gates_changed=False, independent_boole_fixtures_changed=False,
    live_writes=False, economic_rerun=False)
(SCRATCH/'v106_current_scope_receipt.json').write_text(json.dumps(summary, indent=2)+'\n')
print(log.getvalue())
print(json.dumps(summary, indent=2))
raise SystemExit(0 if summary['passed'] else 1)
