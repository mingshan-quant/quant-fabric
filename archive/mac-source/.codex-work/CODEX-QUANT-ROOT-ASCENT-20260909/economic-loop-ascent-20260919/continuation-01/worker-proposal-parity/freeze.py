"""Hash the bounded local handoff and recheck the untouched production base."""
import datetime
import hashlib
import json
from pathlib import Path
import sys

B=Path(__file__).resolve().parent
sys.path.insert(0,str(B.parent))
from context import run
fresh=run(r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for rel in ['11_packages/local-worker-client_windows_v1.zip','11_packages/local-worker-client_windows_v1_manifest.json','11_packages/local-worker-client_windows_v1/local_worker_client.py','11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py']:
 raw=(R/rel).read_bytes();out['files'][rel]=hashlib.sha256(raw).hexdigest()
n=json.loads((R/'14_ledgers/latest_node_state.json').read_text()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','current_task','worker_generation')}
print(json.dumps(out))
''')
assert fresh['files']['11_packages/local-worker-client_windows_v1.zip']=='925f5554a916baef48d45529a187b44de1633a2b120c73c97815526e4886f90b'
assert fresh['files']['11_packages/local-worker-client_windows_v1_manifest.json']=='1893aef9222c1f379e1a64c2097ec49f3dc1ad340ab2e01f19baf153399a51ae'
with (B/'production-read-only-final.json').open('x') as f:json.dump(fresh,f,ensure_ascii=False,indent=2)
files=[]
for p in sorted(B.rglob('*')):
 if not p.is_file() or '__pycache__' in p.parts or p.name in ('DELIVERY.json','SHA256SUMS'):continue
 raw=p.read_bytes();files.append({'path':str(p.relative_to(B)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
delivery={'task':'QF-CODEX-ECONOMIC-LOOP-ASCENT-20260919-R1','continuation':'CONTINUATION-01',
          'sidecar':'worker-proposal-parity','status':'CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED',
          'cutoff':fresh['at'],'changed_runtime_members':['deepseek_harness_canary.py','local_worker_client.py'],
          'tests':{'mac':33,'native_linux':33,'paid_calls':0},'production_mutations':0,
          'worker_direct_access':False,'worker_update':False,'enqueue':False,'acceptance':False,
          'release_receipt':'release121/RECEIPT.json','readme':'README.md','files':files}
raw=(json.dumps(delivery,ensure_ascii=False,indent=2)+'\n').encode()
with (B/'DELIVERY.json').open('xb') as f:f.write(raw)
with (B/'SHA256SUMS').open('x') as f:
 for row in files:f.write(row['sha256']+'  '+row['path']+'\n')
 f.write(hashlib.sha256(raw).hexdigest()+'  DELIVERY.json\n')
print(json.dumps({'delivery':str(B/'DELIVERY.json'),'sha256':hashlib.sha256(raw).hexdigest(),'files':len(files),'production_base_unchanged':True}))
