"""Read only the two restored API processes; never emit complete command lines."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
probe = r'''
import datetime,json,pathlib,re
rows=[]
for pid in (412450,412451):
    base=pathlib.Path('/proc')/str(pid)
    raw=(base/'cmdline').read_bytes()
    assert len(raw)<65536
    arguments=[v.decode('utf-8','replace') for v in raw.split(b'\0') if v]
    cwd=str((base/'cwd').resolve())
    source_args=[v for v in arguments if v in ('main.py','main:app','uvicorn','-m') or re.fullmatch(r'/opt/quant-fabric/[A-Za-z0-9_./-]+\.py',v)]
    rows.append({'pid':pid,'cwd':cwd,'source_argument_allowlist':source_args,
                 'source_paths_in_launcher':sorted(set(re.findall(r'/opt/quant-fabric/[A-Za-z0-9_./-]+\.py',raw.decode('utf-8','replace'))))})
print(json.dumps({'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'processes':rows,'read_only':True},indent=2))
'''
response = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8',
    '-i', str(Path.home() / '.ssh/aliyun_cloud_hub_01'), 'root@47.239.19.85',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
    input=probe.encode(), capture_output=True, timeout=20, check=True)
value = json.loads(response.stdout)
with (ROOT / 'execution_identity.json').open('x') as handle:
    json.dump(value, handle, indent=2)
    handle.write('\n')
print(json.dumps(value, indent=2))
