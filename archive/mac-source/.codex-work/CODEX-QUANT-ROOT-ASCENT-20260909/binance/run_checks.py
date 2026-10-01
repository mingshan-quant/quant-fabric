"""Generate bounded local artifacts; remote Python receives code through stdin only."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SSH = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=10', 'root@47.239.19.85']
PYTHON = '/opt/quant-fabric/06_services/freqtrade/venv/bin/python -B -'


def save(name, value):
    (HERE / name).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def main():
    result = subprocess.run(SSH + [PYTHON], input=(HERE / 'read_only_audit.py').read_text(),
                            text=True, capture_output=True, timeout=45)
    if result.returncode:
        raise RuntimeError('readonly audit failed; no further remote execution')
    save('audit.json', json.loads(result.stdout))
    result = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v',
                             'test_execution_preparedness'], cwd=HERE,
                            text=True, capture_output=True, timeout=30)
    save('local_tests.json', {'exit_code': result.returncode, 'stdout': result.stdout,
                              'stderr': result.stderr, 'actual_testnet_fills': 0,
                              'evidence_kind': 'INJECTED_FIXTURE_NOT_TESTNET'})
    source = {name: base64.b64encode((HERE / (name + '.py')).read_bytes()).decode()
              for name in ('execution_preparedness', 'guarded_clock_probe', 'test_execution_preparedness')}
    bootstrap = '''import sys,os,json,base64,types,unittest,hashlib,importlib.metadata
sys.dont_write_bytecode=True
os.environ['QF_TEST_NO_DISK']='1'
denials=[]
def readonly(event,args):
    if event=='open':
        mode=args[1];flags=args[2]
        if (isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT)):
            denials.append(event);raise PermissionError('remote filesystem writes denied')
    if event in ('os.remove','os.rename','os.mkdir','os.rmdir','socket.connect','socket.bind','subprocess.Popen'):
        denials.append(event);raise PermissionError('remote mutation or network denied')
    if event=='sqlite3.connect' and args[0]!=':memory:':
        denials.append(event);raise PermissionError('only in-memory remote journal allowed')
sys.addaudithook(readonly)
'''
    bootstrap += 'sources=' + repr(source) + '\n'
    bootstrap += '''for name,source in sources.items():
    module=types.ModuleType(name);module.__file__='<ssh-stdin-'+name+'>'
    sys.modules[name]=module
    exec(compile(base64.b64decode(source),module.__file__,'exec'),module.__dict__)
tests=sys.modules['test_execution_preparedness']
assert tests.Exchange is not None and tests.ccxt is not None
suite=unittest.defaultTestLoader.loadTestsFromModule(tests)
result=unittest.TextTestRunner(verbosity=2).run(suite)
import inspect
path=inspect.getsourcefile(tests.Exchange)
print(json.dumps({'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
    'skipped':len(result.skipped),'actual_freqtrade_order_methods_executed':True,
    'engine_path':path,'engine_sha256':hashlib.sha256(open(path,'rb').read()).hexdigest(),
    'freqtrade_version':importlib.metadata.version('freqtrade'),'ccxt_version':tests.ccxt.__version__,
    'denied_events':denials,'actual_testnet_fills':0,'real_orders':0,
    'evidence_kind':'INJECTED_FIXTURE_NOT_TESTNET'}))
sys.exit(0 if result.wasSuccessful() else 1)
'''
    result = subprocess.run(SSH + [PYTHON], input=bootstrap, text=True,
                            capture_output=True, timeout=45)
    evidence = {'exit_code': result.returncode, 'stderr': result.stderr}
    try:
        evidence.update(json.loads(result.stdout))
    except json.JSONDecodeError:
        evidence['bootstrap_failed'] = True
    save('hub_injected_tests.json', evidence)
    manifest = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(HERE.iterdir()) if path.is_file() and path.name != 'SHA256SUMS.json'}
    save('SHA256SUMS.json', manifest)
    print(json.dumps({'local': json.loads((HERE / 'local_tests.json').read_text())['exit_code'],
                      'hub': result.returncode, 'output_directory': str(HERE)}))
    return result.returncode or json.loads((HERE / 'local_tests.json').read_text())['exit_code']


if __name__ == '__main__':
    sys.exit(main())
