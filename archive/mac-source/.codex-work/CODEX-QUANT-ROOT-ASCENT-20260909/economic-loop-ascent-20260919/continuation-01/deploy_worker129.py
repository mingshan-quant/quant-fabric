"""Publish frozen129 through the existing exact-base, native-idle CAS path."""
import argparse
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

parser = argparse.ArgumentParser()
parser.add_argument('--action', choices=['dry-run', 'publish'], required=True)
args = parser.parse_args()
receipt = B/'worker-publication/targets/v129/delivery-staged-v129.json'
if hashlib.sha256(receipt.read_bytes()).hexdigest() != '435f4619724754bf50ad1084a44dec3eb7a8d610a26caf1eca99ea1d712fb505':
    raise RuntimeError('frozen_delivery_changed')
delivery = json.loads(receipt.read_bytes())
files = [receipt]
for row in [delivery['candidate'], delivery['publisher']] + delivery['support'] + delivery['stage']:
    path = B/row['path']
    if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
        raise RuntimeError('frozen_reference_changed:' + row['path'])
    files.append(path)
for test in delivery['tests']:
    if test['exit_code'] != 0:
        raise RuntimeError('publication_tests_failed')
    for stream in ('stdout', 'stderr'):
        path = receipt.parent/(test['name']+'-tests.'+stream+'.txt')
        if hashlib.sha256(path.read_bytes()).hexdigest() != test[stream+'_sha256']:
            raise RuntimeError('test_reference_changed')
        files.append(path)
if not (B/'worker129-stage.json').exists():
    save('worker129-stage.json', stage_files(files))
code = 'BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+r'''
import datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'worker-publication/targets/v129'
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
before={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'worker':{k:n.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','current_task','worker_generation')},
 'api_sha256':hashlib.sha256((R/'06_services/cloud-hub-api/main.py').read_bytes()).hexdigest(),
 'gate_sha256':hashlib.sha256((R/'10_scripts/worker_dispatch_gate.py').read_bytes()).hexdigest()}
if ACTION=='publish':
    proof=json.loads((B/'worker129-dry-run.json').read_bytes())
    if proof['exit_code']!=0 or proof['result']['status']!='DRY_RUN_CAS128_TO129_VALID':
        raise RuntimeError('missing_successful_dry_run')
    if not all(proof['before'][k]==before[k] for k in ('api_sha256','gate_sha256')):
        raise RuntimeError('control_surface_changed')
cmd=[sys.executable,'-B',str(D/'publish_worker_v129.py'),'--action',ACTION,'--root',str(R),
 '--stage',str(D/'stage-v129'),'--state-dir',str(D/'transaction-128-to-129'),
 '--expected-root-sha256','ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d']
p=subprocess.run(cmd,capture_output=True,text=True,timeout=150)
try:result=json.loads(p.stdout)
except ValueError:result={'stdout':p.stdout[-4000:]}
out={'before':before,'action':ACTION,'exit_code':p.returncode,'result':result,'stderr':p.stderr[-4000:]}
with (B/('worker129-'+ACTION+'.json')).open('xb') as f:
    f.write((json.dumps(out,sort_keys=True,indent=2)+'\n').encode())
print(json.dumps(out))
'''
out = run(code, 210)
save('worker129-'+args.action+'.json', out)
print(json.dumps(out))
