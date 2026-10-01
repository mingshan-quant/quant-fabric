"""Follow exact Root and carry-plan parent references; read only."""
import hashlib
import json
from pathlib import Path
import re
import signal
import socket
from datetime import datetime, timezone

signal.alarm(20)
assert socket.gethostname() == 'cloud-hub-01'
ROOT=Path('/opt/quant-fabric')
out={'observed_at':datetime.now(timezone.utc).isoformat(),'files':{},'parent_chain':[], 'tasks':[]}


def raw(relative, expected=None):
    path=ROOT/relative
    assert path.resolve()==path and ROOT in path.parents and path.stat().st_size<1024*1024
    data=path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if expected:assert digest==expected, 'REFERENCE_HASH_MISMATCH'
    out['files'][relative]={'sha256':digest,'bytes':len(data)}
    return data


root='00_root_seed/distributed_quant_self_operating_root_v9.txt'
lines=raw(root,'30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619').decode().splitlines()
selected=set()
for i,line in enumerate(lines):
    if re.search(r'budget|allocat|authority|autonom|\u9884\u7b97|\u6388\u6743|\u989d\u5ea6|\u5206\u914d|\u6cbb\u7406|\u81ea\u4e3b',line,re.I):
        selected.update(range(max(0,i-3),min(len(lines),i+9)))
out['root_authority_excerpts']=[{'line':i+1,'text':lines[i]} for i in sorted(selected)]
todo=[('11_packages/research_programs/carry-cashflow-development-20260909-v6/program.json',
       '7ce5a3b8c291b14696b212ecf414f86f56c6e9cc8bff020c685a14f775708a79')]
seen=set()
while todo:
    path,pin=todo.pop(0)
    if path in seen:continue
    assert len(seen)<8 and re.fullmatch(r'11_packages/research_programs/carry-cashflow-development-20260909-v[1-9]/program.json',path)
    seen.add(path);doc=json.loads(raw(path,pin))
    keys=('program_id','owner_contract','budget','created_at','expires_at','review_consumer','continuation_lineage',
          'supersedes_engineering_program','supersedes_unexecuted_spec','budget_lineage','authority','parent_allocation',
          'owner_authorization','engineering_predecessors','transport_retry_policy','strategy_compatibility_policy')
    out['parent_chain'].append({'path':path,'document_keys':sorted(doc),**{k:doc.get(k) for k in keys}})
    parent=doc.get('supersedes_engineering_program')
    if isinstance(parent,dict):todo.append((parent['path'],parent['sha256']))
    lineage=doc.get('continuation_lineage') or {}
    if lineage.get('parent_program_path'):todo.append((lineage['parent_program_path'],lineage['parent_program_sha256']))
for version in ('v7','v9'):
    program_path='11_packages/research_programs/carry-cashflow-development-20260909-'+version+'/program.json'
    program=json.loads(raw(program_path))
    assert len(program['trials'])==1
    trial=program['trials'][0]
    path=trial['task_payload_path']
    assert path.startswith(program_path.rsplit('/',1)[0]+'/') and path.endswith('.task.json')
    task=json.loads(raw(path,trial['task_payload_sha256']))
    params=task['params']
    out['tasks'].append({'path':path,'task_id':task['task_id'],
        'params':{k:params.get(k) for k in ('initial_balance','stake_amount','max_open_trades','fee','slippage_assumption',
                    'cashflow_evidence_contract','timeout_seconds','data_fingerprint','strategy_artifact_sha256',
                    'strategy_contract_sha256','research_input_artifact','deterministic_validator_metadata')}})
name='10_scripts/evidence_index_bnb_min_backtest_absorber.py'
lines=raw(name).decode().splitlines()
selected=set()
for i,line in enumerate(lines):
    if re.search('actual_notional|development_economic|slippage_stress|cost_projection|project_cost',line):
        selected.update(range(max(0,i-3),min(len(lines),i+7)))
out['absorber_excerpts']=[{'line':i+1,'text':lines[i]} for i in sorted(selected)[:160]]
print(json.dumps(out,ensure_ascii=True,indent=2))
