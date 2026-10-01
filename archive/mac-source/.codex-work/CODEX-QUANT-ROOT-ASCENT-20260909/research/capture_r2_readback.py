"""Capture one bounded authenticated read-only probe, without overwriting evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
raw=(HERE/'read_r2_final.py').read_bytes()
compile(raw,'read_r2_final.py','exec')
p=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes',
    '-o','ConnectTimeout=10','root@47.239.19.85',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=raw,capture_output=True,timeout=50)
if p.returncode:
    raise RuntimeError('readback_failed:'+p.stderr.decode(errors='replace')[-1800:])
result=json.loads(p.stdout)
assert result['root_pointer_sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
out=HERE/('r2-runtime-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
with out.open('xb') as f:f.write(p.stdout)
print(json.dumps({'path':str(out),'sha256':hashlib.sha256(p.stdout).hexdigest(),
    'probe_sha256':hashlib.sha256(raw).hexdigest(),'observed_at':result['observed_at'],
    'worker':result['worker'],'programs':result['program_state']}))
