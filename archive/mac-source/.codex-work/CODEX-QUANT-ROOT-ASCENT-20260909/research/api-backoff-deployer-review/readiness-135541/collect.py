"""Run only the source-defined read-only probe; preserve sanitized JSON locally."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
probe = (ROOT / 'probe_readonly.py').read_bytes()
response = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
    '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'], input=probe,
    capture_output=True, timeout=60, check=True)
value = json.loads(response.stdout)
assert value['read_only'] is True and value['operation'] == 'api-backoff-transition-20260909T135541Z'
raw = (json.dumps(value, indent=2) + '\n').encode()
with (ROOT / 'sanitized_hub_evidence.json').open('xb') as handle:
    handle.write(raw)
print(json.dumps({'evidence_sha256': hashlib.sha256(raw).hexdigest(),
                  'probe_sha256': hashlib.sha256(probe).hexdigest(),
                  'evidence': value}, indent=2))
