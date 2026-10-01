import json
from pathlib import Path
import subprocess
here=Path(__file__).resolve().parent
done=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=15',
    'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=(here/'inspect_leaf_roles.py').read_text(),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30)
(here/'leaf-roles.json').write_text(json.dumps(json.loads(done.stdout),indent=2)+'\n')
print(done.stdout)
