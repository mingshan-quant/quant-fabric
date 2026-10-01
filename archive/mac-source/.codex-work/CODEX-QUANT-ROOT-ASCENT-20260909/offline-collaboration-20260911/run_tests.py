"""Run the delta and unchanged mirror regression suites, preserving raw output."""
import contextlib
import importlib
import io
import json
from pathlib import Path
import sys
import unittest
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'stage'),str(HERE),str(HERE.parent/'knowledge')]
suite=unittest.TestSuite()
for name in ('test_offline_reconcile','test_publication','test_mac_changed_revision'):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(name)))
out=io.StringIO()
with contextlib.redirect_stdout(out),contextlib.redirect_stderr(out):
    result=unittest.TextTestRunner(stream=out,verbosity=2).run(suite)
stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
e=HERE/'evidence';e.mkdir(exist_ok=True)
(e/('tests-'+stamp+'.log')).write_text(out.getvalue())
summary={'at':stamp,'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
         'builder_only':True,'independent_acceptance':False,'raw_log':'tests-'+stamp+'.log'}
(e/('tests-'+stamp+'.json')).write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary))
if not result.wasSuccessful():print(out.getvalue())
raise SystemExit(0 if result.wasSuccessful() else 1)
