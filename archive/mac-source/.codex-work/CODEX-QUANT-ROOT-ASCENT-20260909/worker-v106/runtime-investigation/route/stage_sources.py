"""Read only exact Hub source files into the private investigation tree."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
(ROOT/'base').mkdir(exist_ok=True)
sources = {'v8_canonical_kernel.py': '/opt/quant-fabric/10_scripts/v8_canonical_kernel.py',
           'hub_main.py': '/opt/quant-fabric/06_services/cloud-hub-api/main.py',
           'safe_task_ingestion.py': '/opt/quant-fabric/10_scripts/safe_task_ingestion.py'}
pins = {}
for name, remote in sources.items():
    result = subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),
        '-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','cat '+remote],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30,check=True)
    with (ROOT/'base'/name).open('xb') as handle:
        handle.write(result.stdout)
    pins[name] = {'remote_path': remote, 'sha256': hashlib.sha256(result.stdout).hexdigest()}
with (ROOT/'BASE_PINS.json').open('x') as handle:
    json.dump(pins,handle,indent=2)
print(json.dumps(pins,indent=2))
