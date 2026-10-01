#!/usr/bin/env python3
"""Bounded read-only v7 publication/source collector; no receiver invocation."""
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


def main():
    code = audit.code().split(audit.PROBE)[0]+'''
import ast,base64,datetime,signal
signal.alarm(25)
identity()
root=Path('/opt/quant-fabric')
mission='CODEX-QUANT-ROOT-ASCENT-20260909'
folder='11_packages/research_programs/carry-cashflow-development-20260909-v7/'
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'host_identity_verified':True,'hub_writes':0,'source_and_development_specs_only':True,'files':[]}
def add(rel, expected=None):
    if any(x['path']==rel for x in result['files']): return
    raw=bounded_read(root/rel,1048576)
    if expected and digest(raw)!=expected: raise ValueError('INPUT_HASH_MISMATCH')
    result['files'].append({'path':rel,'sha256':digest(raw),'bytes':len(raw),
                            'base64':base64.b64encode(raw).decode()})
    return raw
program=json.loads(add(folder+'program.json'))
assert program['owner_contract']==mission and program['program_id'].endswith('-v7')
assert len(program['trials'])==1 and program['budget']['max_executions']==1
trial=program['trials'][0]
for key,pin in [('task_payload_path','task_payload_sha256'),('strategy_contract_path','strategy_contract_sha256')]:
    assert trial[key].startswith(folder) and '..' not in Path(trial[key]).parts
    raw=add(trial[key],trial[pin])
    if key=='strategy_contract_path':
        contract=json.loads(raw)
        name=contract['artifact_file']
        assert Path(name).name==name
        add(str(Path(trial[key]).parent/name),contract['artifact_sha256'])
for name in ['research_program_controller.py','hypothesis_execution_gate.py','safe_task_ingestion.py',
             'worker_dispatch_gate.py','research_identity_v7.py','capacity_guard.py',
             'observer_candidate_bridge.py','task_lifecycle_closure_audit.py','v8_canonical_kernel.py']:
    add('10_scripts/'+name)
api=bounded_read(root/'06_services/cloud-hub-api/main.py',1048576).decode()
result['claim_api_sha256']=digest(api.encode())
names={'task_claim','require_node_auth','require_secure_bootstrap_transport','worker_claim_gate',
       'task_worker_version_state','task_capability_state','worker_at_target_package',
       'parse_worker_version','normalize_worker_version','worker_identity_status',
       'task_matches_worker','bootstrap_stage_task_allowed','bootstrap_pointer_task_allowed',
       'bootstrap_transport_observation_matches','task_dependencies_met'}
result['claim_functions']=[]
for node in ast.parse(api).body:
    if isinstance(node,ast.FunctionDef) and node.name in names:
        raw=ast.get_source_segment(api,node).encode()
        result['claim_functions'].append({'name':node.name,'line':node.lineno,
            'sha256':digest(raw),'base64':base64.b64encode(raw).decode()})
assert {x['name'] for x in result['claim_functions']}==names
print(json.dumps(result))
'''
    run = subprocess.run(audit.SSH, input=code, text=True, capture_output=True, timeout=35)
    if run.returncode or len(run.stdout)>4194304:
        raise SystemExit('BOUNDED_INPUT_READ_FAILED_NO_MUTATION')
    result = json.loads(run.stdout)
    for item in result['files']:
        raw = base64.b64decode(item.pop('base64'), validate=True)
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        path = HERE/'inputs'/item['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    for item in result['claim_functions']:
        raw = base64.b64decode(item.pop('base64'), validate=True)
        assert hashlib.sha256(raw).hexdigest() == item['sha256']
        path = HERE/'claim-source'/(item['name']+'.py')
        path.parent.mkdir(exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    audit.write_json(HERE/'INPUT_READBACK.json', result)
    print(json.dumps(result, indent=2))


def metadata():
    code = audit.code().split(audit.PROBE)[0]+'''
import datetime,signal
signal.alarm(20)
identity()
path=Path('/opt/quant-fabric/11_packages/deterministic_validator_metadata_contract_registry_v1.json')
raw=bounded_read(path,1048576)
registry=json.loads(raw)
entries=[e for e in registry['entries'] if e.get('candidate_id')=='carry-cashflow-development-20260909-v7-baseline']
assert len(entries)==1
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'source_sha256':digest(raw),'source_path':str(path),'hub_writes':0,
 'projection':{'schema_version':registry['schema_version'],
 'contract_hash_algorithm':registry['contract_hash_algorithm'],'entries':entries}}))
'''
    run = subprocess.run(audit.SSH, input=code, text=True, capture_output=True, timeout=30)
    if run.returncode or len(run.stdout)>32768:
        raise SystemExit('BOUNDED_METADATA_READ_FAILED')
    result = json.loads(run.stdout)
    audit.write_json(HERE/'METADATA_READBACK.json', result)
    path = HERE/'inputs/11_packages/deterministic_validator_metadata_contract_registry_v1.json'
    audit.write_json(path, result['projection'])
    task = json.loads((HERE/'inputs/11_packages/research_programs/carry-cashflow-development-20260909-v7/baseline.task.json').read_text())
    contract = task['params']['deterministic_validator_metadata']
    name = contract['bundle_filename']
    assert Path(name).name == name
    raw = (HERE.parent.parent/'fixture_root/11_packages'/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == contract['bundle_sha256']
    with (HERE/'inputs/11_packages'/name).open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'source_sha256':result['source_sha256'],'selected_entries':1,'bundle_sha256':contract['bundle_sha256'],'hub_writes':0}))


if __name__ == '__main__':
    metadata() if sys.argv[1:] == ['--metadata'] else main()
