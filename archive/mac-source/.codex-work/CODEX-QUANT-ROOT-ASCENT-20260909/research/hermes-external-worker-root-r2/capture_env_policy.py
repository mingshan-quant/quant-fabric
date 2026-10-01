#!/usr/bin/env python3
"""Read native environment policy dependencies only, with no module execution."""
import json
import subprocess
from capture import HERE, PREFIX, SSH

REMOTE = PREFIX + r'''
stage='policy_sources';sources=[]
for relative in ('tools/environments/local_env_policy.py','tools/environments/local_pythonpath.py',
                 'agent/delegation_context.py','gateway/restart.py','gateway/status.py'):
 p=INSTALL/relative;assert p.resolve()==p
 b=raw(p,524288)
 assert not re.search(rb'-----BEGIN [^-]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}',b)
 sources.append({'relative':relative,'path':str(p),'sha256':sha(b),'content':b.decode()})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'identity':identity,'hub_writes':0,'sources':sources}))
'''

if __name__ == '__main__':
    run=subprocess.run(SSH,input=REMOTE,capture_output=True,text=True,timeout=55)
    if run.returncode or len(run.stdout)>1048576:raise RuntimeError('POLICY_READ_FAILED')
    data=json.loads(run.stdout)
    if 'error_type' in data:raise RuntimeError(str(data))
    for row in data['sources']:
        p=HERE/'source'/row['relative'];p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(row.pop('content'))
    (HERE/'env_policy_pins.json').write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps(data,indent=2))
