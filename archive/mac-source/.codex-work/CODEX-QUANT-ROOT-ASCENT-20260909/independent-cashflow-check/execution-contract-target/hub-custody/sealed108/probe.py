"""Affected-only custody retest using exact sealed108 APIs and runtime pins."""
import ast
import copy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

OWN=Path(__file__).resolve().parent
OLD=OWN.parent
SNAP=OWN/'snapshot'
sys.path[:0]=[str(SNAP/'candidate'),str(SNAP/'worker-v108'),str(OLD.parent)]
import native_execution_result_custody as custody
import research_program_controller as controller
import qf_native_execution_artifact as api
import qf_research_cashflow as cf
from official_projection import native_projection

for module,relative in [(custody,'candidate/native_execution_result_custody.py'),
                        (controller,'candidate/research_program_controller.py'),
                        (api,'worker-v108/qf_native_execution_artifact.py'),
                        (cf,'worker-v108/qf_research_cashflow.py')]:
    assert Path(module.__file__).resolve()==(SNAP/relative).resolve()
    pins=json.loads((OWN/'READ_PINS.json').read_bytes())['sha256']
    assert hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()==pins[relative]
seal=json.loads((OLD/'FINAL_RECEIPT.json').read_bytes())
for name in ('probe.py','real_api_probe.py'):
    assert hashlib.sha256((OLD/name).read_bytes()).hexdigest()==seal['artifacts'][name]

def definitions(path,names):
    tree=ast.parse(path.read_text())
    nodes=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes}==set(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),globals())

def encode(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

definitions(OLD/'probe.py',{'load_fixture','oracle','new_state','invoke'})
OWN=OLD
F=load_fixture()
OWN=OLD/'sealed108'
env={'new_state':new_state,'encode':encode}
real_recompute,real_outcome=api.recompute_native_execution,controller.evidence_outcome
definitions(OLD/'real_api_probe.py',{'state'})
cas=json.loads((SNAP/'worker-v108/CAS_RECEIPT.json').read_bytes())
identity=dict(version=cas['version'],source_hash=cas['source_sha256'],
              package_hash=cas['package_sha256'],manifest_identity_hash=cas['manifest_identity_sha256'])

def sealed_state(name):
    s=state('sealed108-'+name)
    s['params']['require_cashflow_worker_identity']=identity.copy()
    for row in [s['result'],*s['sources']]:
        observed=row['producer_attestation']['runtime_identity']
        observed.update(worker_version=identity['version'],
            **{k:identity[k] for k in ('source_hash','package_hash','manifest_identity_hash')})
    s['claim']['claimed_at']=s['claim']['timestamp']
    s['claim']['lease_expires_at']=datetime.fromtimestamp(F['RUN']+600,timezone.utc).isoformat()
    return s

rows=[]
def run(name,mutation=lambda s:None,reject=True):
    s=sealed_state(name);mutation(s)
    try:
        value=invoke(s,True,native_recompute=real_recompute,outcome_reader=real_outcome)
        accepted=True
        detail=dict(hub_recomputed=value['hub_recomputed'],conformant=value['report']['conformant'],
                    cashflow_status=value['report']['cashflow_status'])
    except Exception as exc:
        accepted=False;detail=dict(error_class=type(exc).__name__,error=str(exc))
    row=dict(name=name,expected_reject=reject,accepted=accepted,met=(not accepted if reject else accepted),detail=detail)
    rows.append(row);print(json.dumps(row))

run('sealed_positive_control',reject=False)
run('claim_generation_mismatch',lambda s:s['claim'].update(worker_generation='generation-other'))
run('null_generation_receipts_and_descriptor',lambda s:[
    row['producer_attestation']['runtime_identity'].update(runtime_instance_id=None)
    for row in [s['result'],*s['sources']]] +
    [s['ev']['structured_backtest_result']['native_execution_conformance']['producer_claim'].update(worker_generation=None)])
run('execution_five_minutes_before_canonical_claim',lambda s:s['claim'].update(
    claimed_at=datetime.fromtimestamp(F['RUN']+300,timezone.utc).isoformat(),
    timestamp=datetime.fromtimestamp(F['RUN']+300,timezone.utc).isoformat()))
run('source_node_mismatch',lambda s:[s['sources'][0].update(node_id='other-node'),
    s['sources'][0]['producer_attestation'].update(node_id='other-node'),
    s['sources'][0]['producer_attestation']['lineage'].update(node_id='other-node')])
run('source_evidence_id_mismatch',lambda s:
    s['sources'][0]['producer_attestation']['lineage'].update(evidence_id='other-evidence'))
run('source_artifact_hash_mismatch',lambda s:
    s['sources'][0]['producer_attestation']['artifact_binding'].update(artifact_sha256='f'*64))
run('physical_claim_sequence_after_result',lambda s:s.update(physical_claim_seq=40))
run('identical_late_duplicate_receipt',lambda s:
    s['sources'].append(dict(copy.deepcopy(s['sources'][0]),kernel_commit_seq=31)),reject=False)
run('wrong_sealed_source_hash_control',lambda s:
    s['sources'][0]['producer_attestation']['runtime_identity'].update(source_hash='0'*64))
run('tampered_capsule_bytes_control',lambda s:
    (s['root']/'03_evidence/inbox/capsule.bin').write_bytes(b'changed'))

result=dict(cases=rows,total=len(rows),met=sum(row['met'] for row in rows),
    runtime_identity=identity,actual_sealed_native_recompute=True,actual_cashflow_consumer=True,
    native_API_oracle_used=False,shared_Main_target_changed_since_prior_review=False,
    limits=['synthetic VERIFIED rows, no signatures or ingestion authority exercised',
            'no native engine or real export; economic selection/interpretation stubbed',
            'test definitions reused from sealed prior challenger; inputs freshly materialized'])
with (OWN/'RESULTS.json').open('x') as handle:json.dump(result,handle,indent=2)
print(json.dumps({k:v for k,v in result.items() if k!='cases'},indent=2))
