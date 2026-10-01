"""Append the exact original 25+7 scope, using preserved source bytes."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

SCRATCH = Path(__file__).resolve().parent
BASE = SCRATCH.parent.parent
HISTORY = SCRATCH/'history/pre-v106-bbca235706ae770adfef4315ca2951e38959486aa3115728123d54b7cd4b0dfb'
sys.dont_write_bytecode = True
modules = {}
for name in ('test_original_export_consumer', 'test_original_custody'):
    module = types.ModuleType('historical_'+name)
    module.__file__ = str(BASE/'tests'/(name+'.py'))
    exec(compile((HISTORY/(name+'.py')).read_bytes(), module.__file__, 'exec'), module.__dict__)
    modules[name] = module
suite = unittest.defaultTestLoader.loadTestsFromTestCase(modules['test_original_export_consumer'].Consumer)
for name in ('test_inventory_replay_does_not_write_canonical', 'test_closed_fields_original_claim_and_runtime',
             'test_producer_rehash_cannot_replace_canonical', 'test_missing_auth_or_development_scope',
             'test_received_new_claim_and_bytes', 'test_recover_requires_authenticated_inventory',
             'test_empty_claim_and_generation_cannot_match_by_absence'):
    suite.addTest(modules['test_original_custody'].Custody(name))
assert suite.countTestCases() == 32
original = tempfile.TemporaryDirectory
log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', lambda *a, **kw: original(dir=SCRATCH)):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
with (HISTORY/'old_scope_exact32_output.txt').open('x') as stream:
    stream.write(log.getvalue())
with (HISTORY/'EXACT32_RECEIPT.json').open('x') as stream:
    json.dump(dict(tests=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        status='ACTUAL_PRE_MIGRATION_OUTPUT_NOT_RECONSTRUCTED_OLD_PASS',
        candidate_source_sha256={name:hashlib.sha256((BASE/'candidate'/name).read_bytes()).hexdigest()
            for name in ('original_export_consumer.py','original_export_custody.py')},
        explanation='Old fixture lacks resolved fields now required by Main. Original 25+7 selection fixed; first captured 35-run included three concurrent Main custody additions.'), stream, indent=2)
    stream.write('\n')
print(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors)}))
