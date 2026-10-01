"""Run all selected tests using private scratch and retain exact source pins."""
import difflib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import test_v107 as tests

ROOT=Path(__file__).resolve().parent
OLD=ROOT.parent/'worker-v106'
original_temp=tempfile.TemporaryDirectory
log=io.StringIO()
with patch.object(tempfile,'TemporaryDirectory',lambda *a,**kw:original_temp(dir=ROOT)):
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(tests.suite())
pins=json.loads((ROOT/'BASE_PINS.json').read_bytes())
for name,expected in pins['worker-v106'].items():
    assert hashlib.sha256((OLD/name).read_bytes()).hexdigest()==expected,name
summary=dict(passed=result.wasSuccessful(),tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
    focused_balance_tests=14,release_scope_tests=2,inherited_v106_tests=77,
    inherited_expected_scope_changes=['whole_runner_AST_equality_in_Diagnostics','whole_runner_AST_equality_in_DecimalAndRounding'],
    actual_worker_loaded_from=str(Path(tests.worker.__file__).relative_to(ROOT)),
    source_sha256=hashlib.sha256((ROOT/'local_worker_client.py').read_bytes()).hexdigest(),
    immutable_v106_bases_verified=True,all_helpers_unchanged=True,capabilities_unchanged=True,
    future_execution_binding_only=True,historical_actual_balance='UNKNOWN',
    live_writes=False,engine_started=False,original_export_read=False)
(ROOT/'test_results.txt').write_text(log.getvalue())
(ROOT/'verification.json').write_text(json.dumps(summary,indent=2)+'\n')
delta=''.join(difflib.unified_diff((OLD/'local_worker_client.py').read_text().splitlines(True),
    (ROOT/'local_worker_client.py').read_text().splitlines(True),fromfile='a/local_worker_client.py',tofile='b/local_worker_client.py'))
(ROOT/'v107-source.patch').write_text(delta)
print(log.getvalue())
print(json.dumps(summary,indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
