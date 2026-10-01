"""Publish an exact package through the retained native CAS transition."""
import argparse, hashlib, json
from pathlib import Path
from context import B,REMOTE,run,save,stage_files

p=argparse.ArgumentParser();p.add_argument('--action',choices=['dry-run','publish'],required=True);p.add_argument('--receipt-suffix',default='r2');args=p.parse_args()
assert args.receipt_suffix=='r2'
scope=B/'worker-publication';delivery=json.loads((scope/'delivery-v122.json').read_bytes())
files=[scope/'delivery-v122.json']
for row in delivery['artifacts']:
    f=scope/row['path'];assert hashlib.sha256(f.read_bytes()).hexdigest()==row['sha256'],f
    files.append(f)
if not (B/'worker122-stage.json').exists():save('worker122-stage.json',stage_files(files))
code='BASE='+repr(REMOTE)+'\nACTION='+repr(args.action)+'\nSUFFIX='+repr(args.receipt_suffix)+r'''
import ast,datetime,hashlib,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');D=Path(BASE)/'worker-publication/targets/v122'
api=R/'06_services/cloud-hub-api/main.py';raw=api.read_bytes();tree=ast.parse(raw)
owner=next(n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=='ensure_worker_upgrade_task')
owner_source=ast.get_source_segment(raw.decode(),owner)
gate=R/'10_scripts/worker_dispatch_gate.py'
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
before={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'worker':{k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation','startup_owner')},
 'api_source_sha256':hashlib.sha256(raw).hexdigest(),'native_update_owner_source':owner_source,
 'dispatch_gate_sha256':hashlib.sha256(gate.read_bytes()).hexdigest()}
if ACTION=='publish':
    proof=json.loads((Path(BASE)/('worker122-dry-run-'+SUFFIX+'.json')).read_bytes())
    assert proof['exit_code']==0 and proof['result']['status']=='DRY_RUN_CAS120_TO122_VALID'
    assert proof['before']['api_source_sha256']==before['api_source_sha256']
    assert proof['before']['dispatch_gate_sha256']==before['dispatch_gate_sha256']
cmd=[sys.executable,'-B',str(D/'publish_worker_v122.py'),'--action',ACTION,'--root',str(R),
     '--stage',str(D/'stage-v122'),'--state-dir',str(D/'transaction-120-to-122'),
     '--expected-root-sha256','ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d']
p=subprocess.run(cmd,capture_output=True,text=True,timeout=150)
try:result=json.loads(p.stdout)
except ValueError:result={'stdout':p.stdout[-4000:]}
out={'before':before,'action':ACTION,'exit_code':p.returncode,'result':result,'stderr':p.stderr[-4000:]}
target=Path(BASE)/('worker122-'+ACTION+'-'+SUFFIX+'.json');payload=(json.dumps(out,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
if target.exists():assert target.read_bytes()==payload,'immutable receipt already exists'
else:
    with target.open('xb') as f:f.write(payload)
print(json.dumps(out))
'''
out=run(code,210);save('worker122-'+args.action+'-'+args.receipt_suffix+'.json',out)
print(json.dumps({k:v for k,v in out.items() if k!='before'}));print(json.dumps(out['before']['worker']))
