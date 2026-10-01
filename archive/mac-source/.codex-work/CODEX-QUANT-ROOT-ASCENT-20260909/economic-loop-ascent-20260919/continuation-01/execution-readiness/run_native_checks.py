"""Run inert tests under the installed Hub Freqtrade Python over SSH stdin."""
import base64
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

def main():
    sources = {'startup_reconciliation_candidate':(HERE/'startup_reconciliation_candidate.py').read_text(),
               'native_candidate':(HERE/'candidate/freqtradebot.py').read_text(),
               'test_native_startup':(HERE/'test_native_startup.py').read_text()}
    child = '''import sys,os,json,types,unittest,io,hashlib,importlib.metadata
def guard(event,args):
 if event in ('socket.connect','socket.connect_ex','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system'):raise PermissionError('inert readiness test boundary')
 if event=='open':
  mode=args[1];flags=args[2]
  if isinstance(mode,str) and any(c in mode for c in 'wax+'):raise PermissionError('no filesystem writes')
  if isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):raise PermissionError('no filesystem writes')
 if event.startswith(('os.remove','os.rename','os.mkdir','os.rmdir','os.chmod','os.chown')):raise PermissionError('no filesystem mutation')
sys.addaudithook(guard)
'''+ 'sources='+repr(sources)+'''
for name,source in sources.items():
 module=types.ModuleType(name);module.__file__='<readiness-memory:'+name+'>';sys.modules[name]=module
 exec(compile(source,module.__file__,'exec'),module.__dict__)
stream=io.StringIO()
result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules['test_native_startup']))
print(json.dumps({'evidence_class':'INSTALLED_NATIVE_CODE_WITH_INJECTED_NONNETWORK_ORDERS','candidate_full_source_sha256':hashlib.sha256(sources['native_candidate'].encode()).hexdigest(),'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'passed':result.wasSuccessful(),'log':stream.getvalue(),'versions':{k:importlib.metadata.version(k) for k in ['freqtrade','ccxt']},'network_requests':0,'production_writes':0,'real_orders':0}))
'''
    code = 'CHILD='+repr(child)+r'''
import subprocess,json,datetime,hashlib
from pathlib import Path
R=Path('/opt/quant-fabric');p=R/'06_services/freqtrade/freqtrade/freqtrade/freqtradebot.py'
before=hashlib.sha256(p.read_bytes()).hexdigest()
q=subprocess.run([str(R/'06_services/freqtrade/venv/bin/python'),'-B','-'],input=CHILD,text=True,capture_output=True,timeout=70,env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','NUMEXPR_NUM_THREADS':'1'})
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':q.returncode,'source_sha256_before':before,'source_sha256_after':hashlib.sha256(p.read_bytes()).hexdigest()}
try:out['tests']=json.loads(q.stdout)
except ValueError:out['stdout']=q.stdout
out['stderr']=q.stderr
print(json.dumps(out))
'''
    result = run(code, 100)
    with (HERE / 'native-full-candidate-tests.json').open('x') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(json.dumps(result, indent=2))
    if result['exit_code'] or not result.get('tests',{}).get('passed'):
        raise SystemExit(1)

if __name__ == '__main__':
    main()
