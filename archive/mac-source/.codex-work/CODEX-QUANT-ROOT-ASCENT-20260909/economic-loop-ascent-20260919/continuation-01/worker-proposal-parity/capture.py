"""Read-only guarded P0 capture for the unactivated Worker candidate."""
import hashlib
import json
import sys
from pathlib import Path

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent))
from context import run

code = r'''
import datetime, hashlib, json
from pathlib import Path
R=Path('/opt/quant-fabric')
paths=['11_packages/local-worker-client_windows_v1/local_worker_client.py',
       '11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py',
       '11_packages/local-worker-client_windows_v1/worker_release_manifest.json']
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
for name in paths:
 p=R/name
 if p.is_file():
  raw=p.read_bytes();out['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
out['release_tool_candidates']=[str(p.relative_to(R)) for p in (R/'10_scripts').glob('*worker*') if p.is_file() and any(s in p.name for s in ('release','package','build'))]
n=json.loads((R/'14_ledgers/latest_node_state.json').read_text()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation')}
print(json.dumps(out))
'''
out = run(code)
snapshot = B.parent.parent / 'research-input/snapshot/11_packages/local-worker-client_windows_v1/local_worker_client.py'
assert hashlib.sha256(snapshot.read_bytes()).hexdigest() == out['files']['11_packages/local-worker-client_windows_v1/local_worker_client.py']['sha256']
old = json.loads((B.parent / 'harness-consumer-source.json').read_text())
helper = out['files']['11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py']
assert hashlib.sha256(old['text'].encode()).hexdigest() == old['sha256'] == helper['sha256']
for name, value in out['files'].items():
 p=B/'preimage'/name
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(value['text'].encode())
with (B/'p0.json').open('x') as f:json.dump(out,f,ensure_ascii=False,indent=2)
print(json.dumps({'at':out['at'],'worker':out['worker'],'files':{n:v['sha256'] for n,v in out['files'].items()},'release_tool_candidates':out['release_tool_candidates']}))
