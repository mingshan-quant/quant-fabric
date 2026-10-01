"""One-process bounded local test receipt, append-only outputs inside report-candidate."""
from datetime import datetime, timezone
import difflib
import hashlib
import io
import json
from pathlib import Path
import resource
import signal
import sys
import time
import unittest

OWN = Path(__file__).resolve().parents[1]
resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
resource.setrlimit(resource.RLIMIT_FSIZE, (16*1024*1024, 16*1024*1024))
signal.alarm(45)
sys.dont_write_bytecode = True
import test_revision_delivery as tests

started = time.monotonic()
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromModule(tests))
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
out = OWN/'test-runs'/stamp
out.mkdir(parents=True, exist_ok=False)
log = stream.getvalue()
(out/'raw-tests.txt').write_text(log)
paths = [OWN/'preimage/10_scripts/operating_report.py', OWN/'candidate/10_scripts/operating_report.py',
         OWN/'tests/test_revision_delivery.py', Path(__file__).resolve(),
         OWN.parent/'formatter-candidate/reporting_dimensions.py',
         OWN.parent/'audit-report/remote/04_reports/operating_daily/qf-daily-20260914-bj0600/delivery.json',
         OWN.parent/'send-tool-code.json', OWN.parent/'qq-native-code.json']
hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
receipt = {'schema':'bounded_local_report_revision_test_v1','status':'PASS' if result.wasSuccessful() else 'FAIL',
    'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
    'elapsed_seconds':round(time.monotonic()-started, 6),
    'maxrss_native_units':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    'maxrss_units':'bytes_on_macOS_kib_on_Linux', 'cpu_limit_seconds':30,'wall_alarm_seconds':45,
    'fd_limit':128,'file_size_limit_bytes':16*1024*1024,'processes':1,
    'network_calls':0,'production_writes':False,'native_QQ_sends':0,'model_calls':0,
    'scope':'synthetic producer/delivery plus read-only fetched artifact and native source assertions',
    'native_observer_test':'fetched actual _send_chunks AST with fake transport and CLI entry; not live Hermes execution',
    'source_hashes':hashes,'raw_tests_sha256':hashlib.sha256(log.encode()).hexdigest(),
    'acceptance_claimed':False,'natural_cycle_proven':False,'recipient_read':'UNKNOWN',
    'unsupported_reconciliation':'No current native provider receipt lookup; UNKNOWN stays blocked, no file-import SENT'}
(out/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
before = paths[0].read_text().splitlines(keepends=True)
after = paths[1].read_text().splitlines(keepends=True)
(out/'operating_report.diff').write_text(''.join(difflib.unified_diff(before, after,
    fromfile='preimage/10_scripts/operating_report.py', tofile='candidate/10_scripts/operating_report.py')))
print(json.dumps({'receipt':str(out/'receipt.json'),'status':receipt['status'],
    'tests_run':result.testsRun,'candidate_sha256':hashes[str(paths[1])]}))
sys.exit(not result.wasSuccessful())
