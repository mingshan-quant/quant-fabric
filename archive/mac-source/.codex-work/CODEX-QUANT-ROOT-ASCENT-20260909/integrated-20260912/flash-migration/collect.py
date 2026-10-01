"""Store sanitized read-only evidence under this sidecar's owned subtree."""
import hashlib
import json
from pathlib import Path
import subprocess

BASE = Path(__file__).resolve().parent
SSH = ['ssh', '-F', '/dev/null', '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'),
       '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
       '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR', 'root@47.239.19.85']
result = subprocess.run(SSH + ['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
    input=(BASE / 'inspect_hub.py').read_bytes(), capture_output=True, timeout=60)
if result.returncode:
    raise SystemExit('Read-only inventory failed; exit=' + str(result.returncode))
data = json.loads(result.stdout)
assert data['hostname'] == 'cloud-hub-01'
p = BASE / 'hub-sanitized.json'
p.write_bytes(result.stdout)
print(json.dumps({'path': str(p), 'sha256': hashlib.sha256(result.stdout).hexdigest(),
    'observed_at': data['observed_at'], 'dotenv_routing': data['dotenv_routing'],
    'fallback_slot_shapes': data['fallback_slot_shapes'], 'profile_paths': data['profile_paths'],
    'harness_evidence': data['harness_evidence']}, indent=2))
