"""Default: offline tests only. --execute consumes the one authorized local dispatch slot."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SSH = ['ssh', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
       '-o', 'ConnectTimeout=10', 'root@47.239.19.85',
       '/opt/quant-fabric/06_services/freqtrade/venv/bin/python -B -']
MODULES = ('guarded_clock_probe', 'read_only_audit', 'authorized_readonly_probe',
           'sdk_demo_adapter', 'test_authorized_continuation')


def bootstrap():
    sources = {name: base64.b64encode((HERE / (name + '.py')).read_bytes()).decode() for name in MODULES}
    return '''import sys,base64,types,json,os
sys.dont_write_bytecode=True
''' + 'sources=' + repr(sources) + '''
for name,source in sources.items():
    module=types.ModuleType(name);module.__file__='<ssh-stdin-'+name+'>'
    sys.modules[name]=module
    exec(compile(base64.b64decode(source),module.__file__,'exec'),module.__dict__)
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    if not args.execute:
        local = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v',
                                'test_authorized_continuation'], cwd=HERE, text=True,
                               capture_output=True, timeout=20)
        test_code = '''
import unittest
def deny(event,args):
    if event.startswith('socket.') and event in ('socket.connect','socket.bind'):
        raise PermissionError('offline test network blocked')
    if event=='open' and isinstance(args[1],str) and any(x in args[1] for x in 'wax+'):
        raise PermissionError('offline test writes blocked')
sys.addaudithook(deny)
suite=unittest.defaultTestLoader.loadTestsFromModule(sys.modules['test_authorized_continuation'])
result=unittest.TextTestRunner(verbosity=2).run(suite)
print(json.dumps({'tests_run':result.testsRun,'failures':len(result.failures),
    'errors':len(result.errors),'skipped':len(result.skipped),'binance_requests':0}))
sys.exit(0 if result.wasSuccessful() else 1)
'''
        remote = subprocess.run(SSH, input=bootstrap() + test_code, text=True,
                                capture_output=True, timeout=30)
        result = {'local_exit_code': local.returncode, 'local_output': local.stderr,
                   'hub_exit_code': remote.returncode, 'hub_output': remote.stderr,
                   'hub_result': json.loads(remote.stdout)}
        (HERE / 'continuation_tests.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps({key: result[key] for key in ('local_exit_code', 'hub_exit_code', 'hub_result')}))
        return local.returncode or remote.returncode
    tests = json.loads((HERE / 'continuation_tests.json').read_text())
    if tests['local_exit_code'] or tests['hub_exit_code'] or tests['hub_result']['skipped']:
        raise RuntimeError('offline acceptance missing')
    marker = HERE / 'authorized_probe_dispatch_once.json'
    with marker.open('x') as handle:
        json.dump({'mission': 'CODEX-QUANT-ROOT-ASCENT-20260909',
                   'authorization': 'main explicit continuation; time max 1 and signed accountConfig GET max 1',
                   'automatic_retries': 0, 'repeat_requires_new_explicit_authorization': True}, handle)
    code = '''
from pathlib import Path
state='/opt/quant-fabric/14_ledgers/binance_futures_rate_limit_state.json'
lock='/opt/quant-fabric/14_ledgers/.binance_futures_rate_limit_state.lock'
parent='/opt/quant-fabric/14_ledgers'
def allowed(path):
    value=os.fsdecode(path)
    return value in (state,lock) or (value.startswith(parent+'/.binance_futures_rate_limit_state.json.') and value.endswith('.tmp'))
def write_scope(event,args):
    if event=='open':
        path,mode,flags=args
        writing=(isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT))
        if writing and not isinstance(path,int) and not allowed(path):raise PermissionError('non-guard write forbidden')
    if event in ('os.remove','os.rename') and not all(allowed(p) for p in args[:(2 if event=='os.rename' else 1)]):
        raise PermissionError('non-guard mutation forbidden')
    if event=='os.mkdir' and os.fsdecode(args[0])!=parent:raise PermissionError('non-guard mkdir forbidden')
sys.addaudithook(write_scope)
try:
    report=sys.modules['authorized_readonly_probe'].run()
except Exception as exc:
    report={'status':'PREFLIGHT_OR_RUNTIME_BLOCKED_NO_RETRY','error_type':type(exc).__name__}
print(json.dumps(report,sort_keys=True))
'''
    remote = subprocess.run(SSH, input=bootstrap() + code, text=True,
                            capture_output=True, timeout=45)
    try:
        result = json.loads(remote.stdout)
    except json.JSONDecodeError:
        result = {'status': 'UNCONFIRMED_TRANSPORT_RESULT_DO_NOT_REPEAT', 'exit_code': remote.returncode}
    result['ssh_exit_code'] = remote.returncode
    (HERE / 'current_readonly_proof.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'status': result.get('status'), 'counts': result.get('counts'),
                      'artifact': str(HERE / 'current_readonly_proof.json')}))
    return remote.returncode


if __name__ == '__main__':
    sys.exit(main())
