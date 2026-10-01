"""Deliver source via SSH stdin only; store only finite, secret-free summaries."""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parent
source=(ROOT/'maintenance_stage_failure_close.py').read_bytes()+b'\n'+(ROOT/'raw_shadow_probe.py').read_bytes()
run=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes',
    '-o','ConnectTimeout=10','root@47.239.19.85',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=source,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
if run.returncode:
    raise SystemExit(run.stderr.decode()[-1200:])
data=json.loads(run.stdout)
name='RAW_SHADOW_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json'
with (ROOT/name).open('xb') as handle:handle.write(run.stdout)
print(json.dumps(data,indent=2))
