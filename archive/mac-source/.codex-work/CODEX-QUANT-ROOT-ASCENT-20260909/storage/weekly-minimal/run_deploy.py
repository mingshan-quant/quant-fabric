#!/usr/bin/env python3
import base64
import json
from pathlib import Path
import subprocess
HERE = Path(__file__).resolve().parent
encoded = base64.b64encode((HERE/'maintenance_retention_v2.py').read_bytes()).decode()
program = (HERE/'deploy_minimal.py').read_text()+'\nmain('+repr(encoded)+')\n'
result = subprocess.run(['ssh', '-i', str(Path.home()/'.ssh/aliyun_cloud_hub_01'), '-o', 'BatchMode=yes',
                         '-o', 'ConnectTimeout=15', 'root@47.239.19.85',
                         '/usr/bin/timeout -k 5s 90s /opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
                        input=program, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=110)
if result.returncode:
    raise RuntimeError('deployment rc=%s: %s' % (result.returncode, result.stderr[-2000:]))
receipt = json.loads(result.stdout)
(HERE/'execution-receipt.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n')
print(json.dumps(receipt, indent=2, sort_keys=True))
