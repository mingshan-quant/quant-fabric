"""Behavioral smoke of installed inactive code, with network/order creation denied."""
import json
from context import B,run,save

sources={n:(B/'execution-readiness'/p).read_text() for n,p in (
 ('startup_reconciliation_candidate','startup_reconciliation_candidate.py'),
 ('baseline_preimage','candidate/freqtradebot.py.preimage'),
 ('test_native_startup','test_native_startup.py'))}
child='SOURCES='+repr(sources)+r'''
import hashlib,io,json,linecache,os,sys,types,unittest
def guard(event,args):
    if event in ('socket.connect','socket.connect_ex','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system'):
        raise PermissionError('inert installed-code test boundary')
    if event=='open':
        mode,flags=args[1:3]
        if isinstance(mode,str) and any(c in mode for c in 'wax+'):raise PermissionError('no filesystem writes')
        if isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):raise PermissionError('no filesystem writes')
    if event.startswith(('os.remove','os.rename','os.mkdir','os.rmdir','os.chmod','os.chown')):raise PermissionError('no filesystem mutation')
sys.addaudithook(guard)
import freqtrade.freqtradebot as installed
from pathlib import Path
raw=Path(installed.__file__).read_bytes()
assert hashlib.sha256(raw).hexdigest()=='ee277a89483d6c6f8e5d95e94ced71531973e51bd4aa242675fb92ec88246321'
sys.modules['native_candidate']=installed
for name,source in SOURCES.items():
    module=types.ModuleType(name);module.__file__='<inert-installed-test:'+name+'>';sys.modules[name]=module
    linecache.cache[module.__file__]=(len(source),None,source.splitlines(keepends=True),module.__file__)
    exec(compile(source,module.__file__,'exec'),module.__dict__)
sys.modules['test_native_startup'].FreqtradeBot=sys.modules['baseline_preimage'].FreqtradeBot
def flatten(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from flatten(item)
        else:yield item
all_tests=unittest.defaultTestLoader.loadTestsFromModule(sys.modules['test_native_startup'])
tests=list(flatten(all_tests))
stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.TestSuite(tests))
print(json.dumps({'tests_run':result.testsRun,'passed':result.wasSuccessful(),'log':stream.getvalue(),
 'imported_path':installed.__file__,'imported_source_sha256':hashlib.sha256(raw).hexdigest(),
 'network_requests':0,'real_orders':0,'test_storage':'memory SQLite only','bot_started':False,
 'baseline_comparison':'exact preimage loaded in separate inert module, not current deployed module',
 'isolated_preimage_sha256':hashlib.sha256(SOURCES['baseline_preimage'].encode()).hexdigest()}))
'''
code='CHILD='+repr(child)+r'''
import datetime,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
p=subprocess.run([str(R/'06_services/freqtrade/venv/bin/python'),'-B','-'],input=CHILD,text=True,capture_output=True,timeout=80,
 env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'})
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':p.returncode,'stderr':p.stderr}
if p.stdout:out['behavior']=json.loads(p.stdout)
print(json.dumps(out))
'''
out=run(code,100);save('installed-readiness-behavior-r3.json',out)
print(json.dumps(out))
assert out['exit_code']==0 and out['behavior']['passed']
