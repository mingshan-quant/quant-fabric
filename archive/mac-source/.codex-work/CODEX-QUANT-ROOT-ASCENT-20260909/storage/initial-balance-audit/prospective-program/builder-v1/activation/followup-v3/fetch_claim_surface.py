#!/usr/bin/env python3
"""Read only selected existing claim source functions; never call the receiver."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[5]/'knowledge/successor-sync/auth-gap'))
import inspect_auth_shape as audit

NAMES = ['task_claim', 'worker_claim_gate', 'task_worker_version_state',
         'task_capability_state', 'worker_at_target_package', 'parse_worker_version',
         'worker_identity_status', 'claim_task_atomically']


def main():
    code = audit.code().split(audit.PROBE)[0] + '''
import ast,base64,datetime,signal
signal.alarm(20)
identity()
path=Path('/opt/quant-fabric/06_services/cloud-hub-api/main.py')
raw=bounded_read(path,1048576)
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'host_identity_verified':True,'hub_writes':0,'source_only':True,
        'path':str(path),'sha256':digest(raw),'bytes':len(raw),'functions':[]}
if not result['sha256'].startswith('c008'):
    raise RuntimeError('MAIN_REPORTED_RESTORED_API_BASE_CHANGED')
source=raw.decode('utf-8')
for node in ast.parse(source).body:
    if isinstance(node,ast.FunctionDef) and node.name in NAMES:
        text=ast.get_source_segment(source,node).encode()
        result['functions'].append({'name':node.name,'line':node.lineno,'end_line':node.end_lineno,
            'sha256':digest(text),'base64':base64.b64encode(text).decode()})
if {f['name'] for f in result['functions']} != set(NAMES):
    raise RuntimeError('CLAIM_FUNCTION_SHAPE_CHANGED')
print(json.dumps(result))
'''
    run = subprocess.run(audit.SSH, input='NAMES='+repr(NAMES)+'\n'+code,
                         text=True, capture_output=True, timeout=30)
    if run.returncode or len(run.stdout)>262144:
        raise SystemExit('BOUNDED_CLAIM_SOURCE_READ_FAILED_NO_CALL')
    result = json.loads(run.stdout)
    destination = HERE/'claim-source'
    destination.mkdir(mode=0o700, exist_ok=False)
    for item in result['functions']:
        raw = base64.b64decode(item.pop('base64'), validate=True)
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        with (destination/(item['name']+'.py')).open('xb') as stream:
            stream.write(raw)
    audit.write_json(HERE/'CLAIM_SOURCE_READBACK.json', result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
