"""Read-only validation of the existing recovery gate on the actual Hub."""
import json
from deploy_worker import run, save, REMOTE

CODE = 'BASE=' + repr(REMOTE) + r'''
import datetime, hashlib, json, pathlib, subprocess, sys
B=pathlib.Path(BASE);R=pathlib.Path('/opt/quant-fabric')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
state=B/'publication113/transaction-112-to-113'
worker=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
root=sha(R/'00_root_seed/current_root_package.json')
cmd=[sys.executable,'-B',str(B/'recovery/post_activation_rollback.py'),
 '--action','dry-run','--root',str(R),'--state-dir',str(state),'--from-version','113',
 '--expected-root-sha256',root,'--expected-transaction-sha256',sha(state/'transaction.json'),
 '--expected-runtime-instance-id',worker['runtime_instance_id']]
before={str(p):sha(p) for p in [R/'11_packages/local-worker-client_windows_v1_manifest.json',state/'transaction.json',state/'result.json']}
r=subprocess.run(cmd,capture_output=True,text=True,timeout=45)
result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'exit_code':r.returncode,
 'result':json.loads(r.stdout),'stderr':r.stderr[-1500:],
 'observed_worker_version':worker['worker_version'],'runtime_instance_id':worker['runtime_instance_id'],
 'checked_package_and_transaction_unchanged':all(sha(pathlib.Path(p))==h for p,h in before.items()),
 'production_rollback':'NOT_RUN','new_task':False,'independent_acceptance':False}
print(json.dumps(result))
'''
if __name__=='__main__':save('live-recovery-dry-run.json',run(CODE))
