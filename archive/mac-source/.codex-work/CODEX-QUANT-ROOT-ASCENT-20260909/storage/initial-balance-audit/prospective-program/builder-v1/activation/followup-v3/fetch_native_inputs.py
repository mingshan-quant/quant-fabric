#!/usr/bin/env python3
"""Fetch bounded existing source files only; never import or run Hub policy."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[5]
sys.path.insert(0, str(MISSION/'knowledge/successor-sync/auth-gap'))
import inspect_auth_shape as audit

NAMES = ['task_lifecycle_closure_audit.py', 'research_program_controller.py',
         'safe_task_ingestion.py', 'v8_canonical_kernel.py',
         'hypothesis_execution_gate.py', 'observer_candidate_bridge.py']

if __name__ == '__main__':
    code = audit.code().split(audit.PROBE)[0] + '''
import base64,datetime,signal
signal.alarm(20)
identity()
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'host_identity_verified':True,'hub_writes':0,'source_only':True,'files':[]}
for name in NAMES:
    path=Path('/opt/quant-fabric/10_scripts')/name
    raw=bounded_read(path,524288)
    result['files'].append({'name':name,'path':str(path),'sha256':digest(raw),
        'bytes':len(raw),'base64':base64.b64encode(raw).decode()})
print(json.dumps(result))
'''
    code = 'NAMES='+repr(NAMES)+'\n'+code
    run = subprocess.run(audit.SSH, input=code, text=True, capture_output=True, timeout=30)
    if run.returncode or len(run.stdout)>4194304:
        raise SystemExit('BOUNDED_NATIVE_SOURCE_READ_FAILED')
    result = json.loads(run.stdout)
    destination = HERE/'native-source'
    destination.mkdir(exist_ok=False)
    for item in result['files']:
        raw = base64.b64decode(item.pop('base64'), validate=True)
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        with (destination/item['name']).open('xb') as stream:
            stream.write(raw)
    audit.write_json(HERE/'NATIVE_SOURCE_READBACK.json', result)
    print(json.dumps(result, indent=2))
