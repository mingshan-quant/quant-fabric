"""Append-only local delivery identity, with fresh read-only base observation."""
import datetime
import hashlib
import json
from pathlib import Path
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent.parent))
from context import run
def sha(raw):return hashlib.sha256(raw).hexdigest()
def write(name,value):
    with (B/name).open('x') as f:json.dump(value,f,indent=2,sort_keys=True)
fresh=run('''
import datetime,hashlib,json
from pathlib import Path
root=Path('/opt/quant-fabric/11_packages')
names=['local-worker-client_windows_v1.zip','local-worker-client_windows_v1_manifest.json']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'hashes':{}}
for n in names:out['hashes'][n]=hashlib.sha256((root/n).read_bytes()).hexdigest()
out['version']=json.loads((root/names[1]).read_text()).get('worker_version')
print(json.dumps(out))
''')
write('production-read-only-final.json',fresh)
for name in ('tests-python-mac-final.json','tests-python-linux-final.json','tests-official-runtime-mac-final.json'):
    assert json.loads((B/name).read_text())['returncode']==0
assert sha((B.parent/'DELIVERY.json').read_bytes())=='e9e57d6f26e33be795085bcddf45829f7f1d278fb1ed08f5e10a2fb2ac1134dc'
inventory={str(p.relative_to(B)):sha(p.read_bytes()) for p in sorted(B.rglob('*'))
           if p.is_file() and '__pycache__' not in p.parts and p.name not in ('DELIVERY.json','SHA256SUMS')}
receipt=json.loads((B/'release122/RECEIPT.json').read_text())
delivery={'status':'LOCAL_BUILDER_CANDIDATE_READY_FOR_MAIN_INTEGRATION',
          'freeze_time':datetime.datetime.now(datetime.timezone.utc).isoformat(),
          'scope':'worker-proposal-parity release122 protocol plus no-tools profile gate only',
          'release':receipt,'inventory':inventory,'source_note':'Official public cached sources, no credentials copied',
          'frozen121_preserved':True,'target_windows_runtime':'NOT_RUN_IN_THIS_SIDECAR',
          'paid_model_calls':0,'tasks_dispatched':0,'production_deployment':False,
          'independent_acceptance':'MAIN_TO_ROUTE_AFTER_FORMAL_TARGET_PROOF',
          'model_activation_gate':'Existing effective routing/environment proof plus122 pinned profile preflight must pass; provider untouched'}
write('DELIVERY.json',delivery)
lines=[f'{v}  {k}' for k,v in inventory.items()]
lines.append(f'{sha((B/"DELIVERY.json").read_bytes())}  DELIVERY.json')
with (B/'SHA256SUMS').open('x') as f:f.write('\n'.join(lines)+'\n')
print(json.dumps({'delivery_sha256':sha((B/'DELIVERY.json').read_bytes()),'files':len(inventory),
                  'fresh_version':fresh['version'],'release':receipt['target']}))
