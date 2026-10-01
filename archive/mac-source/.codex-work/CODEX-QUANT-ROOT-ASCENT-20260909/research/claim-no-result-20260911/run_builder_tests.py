import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from datetime import datetime, timezone

H=Path(__file__).resolve().parent
names=['test_health_observation','test_custody','test_publication111','test_claim_reply']
suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromName(n) for n in names)
stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
report={'at':datetime.now(timezone.utc).isoformat(),'tests':result.testsRun,
        'failures':len(result.failures),'errors':len(result.errors),
        'passed':result.wasSuccessful(),'scope':'BUILDER_OFFLINE_NOT_INDEPENDENT_ACCEPTANCE',
        'output':stream.getvalue(),'tests_sha256':{n:hashlib.sha256((H/(n+'.py')).read_bytes()).hexdigest() for n in names}}
target=H/('builder-tests-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
target.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='output'}))
if not result.wasSuccessful():print(stream.getvalue())
sys.exit(not result.wasSuccessful())
