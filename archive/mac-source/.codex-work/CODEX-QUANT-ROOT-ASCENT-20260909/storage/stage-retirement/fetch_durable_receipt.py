import hashlib
import json
from pathlib import Path
import subprocess

here=Path(__file__).resolve().parent
remote='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/storage/stage-retirement/completion-20260909T094945Z/completion-receipt.json'
done=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
    'root@47.239.19.85','cat '+remote],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
result=json.loads(done.stdout)
envelope={'receipt':{'path':remote,'sha256':hashlib.sha256(done.stdout).hexdigest(),'bytes':len(done.stdout)},'result':result}
(here/'completion-20260909T094945Z-durable.json').write_text(json.dumps(envelope,indent=2,sort_keys=True)+'\n')
print(json.dumps({k:v for k,v in result.items() if k not in ('protected_roots_before','registry_refs','fresh_scope_consumers')},indent=2))
