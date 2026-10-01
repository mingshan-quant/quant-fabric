"""Bounded fresh read of this finite program, no task/API or database mutation."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

REMOTE = r'''
import hashlib,json,pathlib,datetime
r=pathlib.Path('/opt/quant-fabric')
p=r/'11_packages/research_supply/economic-loop-c01-finite-governed-successor-10'
names=[p/'policy.json',p/'initial-material.json',p/'requests/001/request.json',p/'requests/001/decision.json',r/'09_configs/research_programs_v1.json']
policy=json.loads((p/'policy.json').read_bytes())
names += [r/policy[k]['path'] for k in ('consumer_version','proposal_interface','material_contract','template')]
initial=json.loads((p/'initial-material.json').read_bytes())
names += [r/initial[k]['path'] for k in ('projection_reference','specification_reference')]
names += [r/initial['source_inputs'][k]['path'] for k in ('manifest','task')]
values=[]
for f in names:
 assert f.resolve()==f and f.stat().st_size<=262144
 raw=f.read_bytes(); values.append(dict(path=str(f.relative_to(r)),sha256=hashlib.sha256(raw).hexdigest(),value=json.loads(raw)))
print(json.dumps(dict(at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),files=values,request_directories=sorted(x.name for x in (p/'requests').iterdir()))))
'''

def main():
    q = lambda s: "'" + s.replace("'", "'\\''") + "'"
    result = subprocess.run(['ssh', 'cloud-hub-01',
        '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+q(REMOTE)],
        capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[:2000])
    value = json.loads(result.stdout)
    target=Path(__file__).resolve().parent/'evidence'
    target.mkdir(exist_ok=True)
    path=target/('context-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    path.write_bytes(result.stdout)
    print(json.dumps(dict(path=str(path),at_utc=value['at_utc'],files=len(value['files']),
        requests=value['request_directories'])))

if __name__=='__main__':
    main()
