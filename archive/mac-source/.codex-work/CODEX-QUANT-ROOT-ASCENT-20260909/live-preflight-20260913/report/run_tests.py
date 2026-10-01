"""One offline process with CPU, wall, output, file-descriptor and observed RSS bounds."""
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import resource
import signal
import socket
import subprocess
import sys
import time
import unittest
from unittest import mock

B=Path(__file__).resolve().parent
resource.setrlimit(resource.RLIMIT_CPU,(30,30))
resource.setrlimit(resource.RLIMIT_FSIZE,(16*1024*1024,16*1024*1024))
resource.setrlimit(resource.RLIMIT_NOFILE,(128,128))
signal.alarm(40)
def rss():
    value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if sys.platform=='darwin' else value*1024)
class BoundedResult(unittest.TextTestResult):
    def stopTest(self,test):
        super().stopTest(test)
        if rss()>256*1024*1024:
            raise RuntimeError('RSS_LIMIT_EXCEEDED')
spec=importlib.util.spec_from_file_location('test_report_closure',B/'tests/test_report_closure.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
suite=unittest.defaultTestLoader.loadTestsFromModule(module)
at=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
folder=B/'verification'/at;folder.mkdir()
start=time.monotonic()
with (folder/'raw-tests.log').open('x') as log, \
        mock.patch.object(socket,'create_connection',side_effect=AssertionError('NETWORK_FORBIDDEN')), \
        mock.patch.object(subprocess,'Popen',side_effect=AssertionError('SUBPROCESS_FORBIDDEN')):
    result=unittest.TextTestRunner(stream=log,verbosity=2,resultclass=BoundedResult).run(suite)
payload={'at':at,'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
    'passed':result.wasSuccessful(),'elapsed_seconds':round(time.monotonic()-start,6),'peak_rss_bytes':rss(),
    'bounds':{'single_process':True,'cpu_seconds':30,'wall_seconds':40,'file_bytes':16*1024*1024,
              'file_descriptors':128,'rss_observed_ceiling_bytes':256*1024*1024,'rss_hard_limit':'UNSUPPORTED_ON_MACOS_NOT_CLAIMED'},
    'network_and_subprocess_calls':'FORBIDDEN_BY_TEST_HARNESS',
    'files':{str(p.relative_to(B)):{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
        for p in [B/'tests/test_report_closure.py',B/'run_tests.py',*sorted((B/'candidate/10_scripts').glob('*.py'))]},
    'raw_log_sha256':hashlib.sha256((folder/'raw-tests.log').read_bytes()).hexdigest()}
with (folder/'result.json').open('x') as handle:json.dump(payload,handle,indent=2)
print((folder/'raw-tests.log').read_text())
print(json.dumps({'directory':str(folder),**payload},indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
