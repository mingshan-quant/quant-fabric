import hashlib,json,os,platform,resource,time,unittest
from pathlib import Path
p=Path('executor/freqtrade_native_supervisor.py');source=p.read_text()
old="maximum=200_000 if name == 'executor/account_native_ordinary.py' else 100_000"
variant=os.environ['QF_VARIANT']
assert old in source
if variant=='A':source=source.replace(old,'maximum=100_000',1)
if variant=='C':source=source.replace(old,'maximum=200_000',1)
p.write_text(source)
start=time.monotonic();cpu=time.process_time()
suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_native_supervisor.Receipts.test_net_worker_generation_is_bound_to_the_unchanged_original_binding')
r=unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps({'variant':variant,'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'source_sha256':hashlib.sha256(source.encode()).hexdigest(),'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'python':platform.python_version()}))
