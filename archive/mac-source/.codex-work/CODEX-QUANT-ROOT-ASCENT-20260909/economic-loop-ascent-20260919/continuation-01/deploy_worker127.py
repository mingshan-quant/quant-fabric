"""Publish frozen repair127 only through the existing guarded CAS updater."""
import argparse,hashlib,json
from context import B,REMOTE,run,save,stage_files

p=argparse.ArgumentParser();p.add_argument('--action',choices=['dry-run','publish'],required=True);args=p.parse_args()
scope=B/'worker-publication';receipt=scope/'targets/v127/delivery-staged-v127.json'
d=json.loads(receipt.read_bytes());assert d['status']=='FROZEN127_STAGE_TESTED_READY_FOR_MAIN_DRYRUN'
files=[receipt]
for row in [d['candidate'],d['publisher']]+d['support']+d['stage']:
    f=B/row['path'];assert hashlib.sha256(f.read_bytes()).hexdigest()==row['sha256'],f
    files.append(f)
for test in d['tests']:
    assert test['exit_code']==0
    for stream in ('stdout','stderr'):
        f=receipt.parent/(test['name']+'-tests.'+stream+'.txt')
        assert hashlib.sha256(f.read_bytes()).hexdigest()==test[stream+'_sha256']
        files.append(f)
if not (B/'worker127-stage.json').exists():save('worker127-stage.json',stage_files(files))
code='BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+r'''
import datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'worker-publication/targets/v127'
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
before={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'worker':{k:n.get(k) for k in ('timestamp','worker_version','package_hash','runtime_source_hash','manifest_identity_hash','current_task','worker_generation')},
 'api_sha256':hashlib.sha256((R/'06_services/cloud-hub-api/main.py').read_bytes()).hexdigest(),
 'gate_sha256':hashlib.sha256((R/'10_scripts/worker_dispatch_gate.py').read_bytes()).hexdigest()}
if ACTION=='publish':
    proof=json.loads((B/'worker127-dry-run.json').read_bytes())
    assert proof['exit_code']==0 and proof['result']['status']=='DRY_RUN_CAS126_TO127_VALID'
    assert all(proof['before'][k]==before[k] for k in ('api_sha256','gate_sha256'))
cmd=[sys.executable,'-B',str(D/'publish_worker_v127.py'),'--action',ACTION,'--root',str(R),
 '--stage',str(D/'stage-v127'),'--state-dir',str(D/'transaction-126-to-127'),
 '--expected-root-sha256','ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d']
p=subprocess.run(cmd,capture_output=True,text=True,timeout=150)
try:result=json.loads(p.stdout)
except ValueError:result={'stdout':p.stdout[-4000:]}
out={'before':before,'action':ACTION,'exit_code':p.returncode,'result':result,'stderr':p.stderr[-4000:]}
with (B/('worker127-'+ACTION+'.json')).open('xb') as f:f.write((json.dumps(out,sort_keys=True,indent=2)+'\n').encode())
print(json.dumps(out))
'''
out=run(code,210);save('worker127-'+args.action+'.json',out);print(json.dumps(out))
