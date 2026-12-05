import hashlib,json,platform,resource,time,unittest
import ccxt
paths=['executor/account_native_ordinary.py','executor/live_ctl.py','executor/native_prepare_profile.py','executor/freqtrade_bootstrap.py','executor/freqtrade_native_supervisor.py','tests/test_native_supervisor.py','tests/test_native_closed_flow.py','tests/test_live_execution.py']
digest={p:hashlib.sha256(open(p,'rb').read()).hexdigest() for p in paths}
start=time.monotonic(); cpu=time.process_time()
suite=unittest.defaultTestLoader.loadTestsFromNames(['tests.test_native_closed_flow','tests.test_live_execution','tests.test_native_supervisor.Receipts.test_net_worker_generation_is_bound_to_the_unchanged_original_binding'])
result=unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'python':platform.python_version(),'platform':platform.system(),'ccxt':ccxt.__version__,'source_sha256':digest}),flush=True)
raise SystemExit(not result.wasSuccessful())
