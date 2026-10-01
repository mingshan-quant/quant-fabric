"""Reuse the reviewed no-order probe; never run the historical bulk preflight."""
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[1]))
from context import run

prior = HERE.parents[3] / 'binance' / 'run_continuation.py'
spec = importlib.util.spec_from_file_location('prior_probe_launcher', prior)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

code = module.bootstrap() + r'''
state='/opt/quant-fabric/14_ledgers/binance_futures_rate_limit_state.json'
lock='/opt/quant-fabric/14_ledgers/.binance_futures_rate_limit_state.lock'
parent='/opt/quant-fabric/14_ledgers'
def allowed(path):
 value=os.fsdecode(path)
 return value in (state,lock) or (value.startswith(parent+'/.binance_futures_rate_limit_state.json.') and value.endswith('.tmp'))
def scope(event,args):
 if event=='open':
  path,mode,flags=args
  writing=(isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT))
  if writing and not isinstance(path,int) and not allowed(path):raise PermissionError('non-guard write forbidden')
 if event in ('os.remove','os.rename') and not all(allowed(p) for p in args[:(2 if event=='os.rename' else 1)]):raise PermissionError('non-guard mutation forbidden')
 if event=='os.mkdir' and os.fsdecode(args[0])!=parent:raise PermissionError('non-guard mkdir forbidden')
sys.addaudithook(scope)
try: result=sys.modules['authorized_readonly_probe'].run()
except Exception as exc:result={'status':'PREFLIGHT_BLOCKED_NO_RETRY','error_type':type(exc).__name__,'requests':[]}
print(json.dumps(result))
'''

if __name__ == '__main__':
    with (HERE / 'dispatch-once.json').open('x') as handle:
        json.dump({'authorization':'current bounded followup; maximum three reads; reused probe maximum two','no_retry':True,'no_order':True,'old_authorization_not_reused':True}, handle)
    remote = 'import subprocess,json\np=subprocess.run(["/opt/quant-fabric/06_services/freqtrade/venv/bin/python","-B","-"],input='+repr(code)+',text=True,capture_output=True,timeout=40)\nprint(json.dumps({"exit_code":p.returncode,"result":json.loads(p.stdout) if p.stdout.strip() else {"status":"NO_OUTPUT_DO_NOT_RETRY"}}))\n'
    result = run(remote, 60)
    with (HERE / 'signed-readonly-result.json').open('x') as handle:
        json.dump(result, handle, indent=2)
        handle.write('\n')
    r=result['result']
    print(json.dumps({'exit_code':result['exit_code'],'status':r.get('status'),'counts':r.get('counts'),'requests':r.get('requests'),'error_type':r.get('error_type')}))
