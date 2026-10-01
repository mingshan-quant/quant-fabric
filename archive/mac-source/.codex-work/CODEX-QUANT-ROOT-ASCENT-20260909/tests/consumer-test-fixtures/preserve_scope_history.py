"""Append-only pre-migration 25 consumer + 7 custody test evidence."""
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
old_test = BASE/'tests/test_original_export_consumer.py'
old_hash = hashlib.sha256(old_test.read_bytes()).hexdigest()
assert old_hash == 'bbca235706ae770adfef4315ca2951e38959486aa3115728123d54b7cd4b0dfb'
destination = SCRATCH/'history'/('pre-v106-'+old_hash)
destination.mkdir(parents=True, exist_ok=False)
files = {'test_original_export_consumer.py': old_test,
         'test_original_custody.py': BASE/'tests/test_original_custody.py',
         'original_export_consumer.py': BASE/'candidate/original_export_consumer.py',
         'original_export_custody.py': BASE/'candidate/original_export_custody.py'}
pins = {}
for name, path in files.items():
    raw = path.read_bytes()
    with (destination/name).open('xb') as stream:
        stream.write(raw)
    pins[name] = hashlib.sha256(raw).hexdigest()
suite = unittest.TestSuite()
for name in ('test_original_export_consumer', 'test_original_custody'):
    spec = importlib.util.spec_from_file_location(name, BASE/'tests'/(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
original_temp = tempfile.TemporaryDirectory
log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', lambda *a, **kw: original_temp(dir=SCRATCH)):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
with (destination/'old_scope_32_output.txt').open('x') as stream:
    stream.write(log.getvalue())
with (destination/'RECEIPT.json').open('x') as stream:
    json.dump(dict(status='PRESERVED_PRE_FIXTURE_MIGRATION', source_sha256=pins,
        tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        explanation='Actual pre-migration run against pinned current Main consumer. Not reconstructed prior 32-PASS output; Main consumer now expects native resolved fields absent from this old fixture.',
        scope_change='Correct fixture original_config-vs-CLI semantics only; independent Boole acceptance fixtures unchanged'), stream, indent=2)
    stream.write('\n')
print(json.dumps({'history':str(destination), 'tests':result.testsRun,
                  'failures':len(result.failures),'errors':len(result.errors),'source_sha256':pins},indent=2))
