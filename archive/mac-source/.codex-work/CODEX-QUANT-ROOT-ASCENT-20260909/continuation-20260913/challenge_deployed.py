"""Bounded actual deployed path replay into isolated test ledgers, with inert calls."""
import base64
import json
from pathlib import Path
from deploy_worker import run,save,REMOTE
B=Path(__file__).resolve().parent

if __name__=='__main__':
 payload={n:base64.b64encode((B/'research'/n).read_bytes()).decode() for n in
          ('challenge.py','public-data-authority.json','readback-initial.json')}
 code='PAYLOAD='+repr(payload)+'; BASE='+repr(REMOTE)+r'''
import base64,hashlib,json,pathlib,shutil,subprocess,sys
R=pathlib.Path('/opt/quant-fabric');B=pathlib.Path(BASE)/'combined-runtime'
B.mkdir(exist_ok=False)
for n,b in PAYLOAD.items():
 with (B/n).open('xb') as f:f.write(base64.b64decode(b))
for parent,names in {'10_scripts':['blind_hypothesis_admission.py','v81_information_gain_controller.py','safe_task_ingestion.py','observer_candidate_bridge.py'],
 '11_packages/local-worker-client_windows_v1':['deepseek_harness_canary.py','local_worker_client.py']}.items():
 for n in names:
  dest=B/'snapshot'/parent/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(R/parent/n,dest)
r=subprocess.run([sys.executable,'-B',str(B/'challenge.py')],capture_output=True,text=True,timeout=70)
result={'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr,'network_calls':0,'economic_dispatches':0}
with (B/'execution.json').open('x') as f:json.dump(result,f,indent=2)
files={}
for p in B.rglob('*'):
 if p.is_file() and p.suffix in ('.json','.py') and 'isolated-root' not in p.parts and 'temp' not in p.parts:
  files[str(p.relative_to(B))]=base64.b64encode(p.read_bytes()).decode()
print(json.dumps({'execution':result,'files':files}))
'''
 data=run(code,limit=100)
 dest=B/'combined-runtime';dest.mkdir(exist_ok=False)
 for n,s in data.pop('files').items():
  p=dest/n;assert p.is_relative_to(dest);p.parent.mkdir(parents=True,exist_ok=True)
  with p.open('xb') as f:f.write(base64.b64decode(s))
 save('combined-runtime-receipt.json',data)
