"""Affected successor tests with real schema fields and sealed108 recomputation."""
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

pins=json.loads((OWN/'READ_PINS.json').read_bytes())['sha256']
for module,relative in [(custody,'candidate/native_execution_result_custody.py'),
                        (controller,'candidate/research_program_controller.py'),
                        (api,'worker-v108/qf_native_execution_artifact.py'),
                        (cf,'worker-v108/qf_research_cashflow.py')]:
    assert Path(module.__file__).resolve()==(SNAP/relative).resolve()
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
OWN=OLD/'main-successor108'
env={'new_state':new_state,'encode':encode}
real_recompute,real_outcome=api.recompute_native_execution,controller.evidence_outcome
definitions(OLD/'real_api_probe.py',{'state'})
cas=json.loads((SNAP/'worker-v108/CAS_RECEIPT.json').read_bytes())
runtime=dict(version=cas['version'],source_hash=cas['source_sha256'],
             package_hash=cas['package_sha256'],manifest_identity_hash=cas['manifest_identity_sha256'])

def stamp(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat()

def successor_state(name):
    s=state('successor-'+name)
    s['params']['require_cashflow_worker_identity']=runtime.copy()
    for row in [s['result'],*s['sources']]:
        observed=row['producer_attestation']['runtime_identity']
        observed.update(worker_version=runtime['version'],
            **{k:runtime[k] for k in ('source_hash','package_hash','manifest_identity_hash')})
    # Existing canonical task/index schema, explicitly supplied, never source backfill.
    s['claim'].update(target_node='local-01',claimed_at=stamp(F['RUN']-1),
                      lease_expires_at=stamp(F['RUN']+600))
    s['sources'][0]['timestamp']=stamp(F['RUN']+6.25)
    s['result']['timestamp']=stamp(F['RUN']+7.5)
    return s

rows=[]
def run(name,mutation=lambda s:None,error=None,source_count=None):
    s=successor_state(name);mutation(s)
    try:
        value=invoke(s,True,native_recompute=real_recompute,outcome_reader=real_outcome)
        accepted=True
        detail=dict(hub_recomputed=value['hub_recomputed'],conformant=value['report']['conformant'],
            cashflow_status=value['report']['cashflow_status'],source_count=len(value['sources']),
            claim_time_bound=value.get('claim_time_bound'),formal_acceptance=value['formal_acceptance'])
        met=error is None and value['hub_recomputed'] is True and value['report']['conformant'] is True
        met=met and value['formal_acceptance'] is False
        if source_count is not None:met=met and len(value['sources'])==source_count
    except Exception as exc:
        accepted=False;detail=dict(error_class=type(exc).__name__,error=str(exc))
        met=error is not None and error in str(exc)
    row=dict(name=name,expected_error=error,accepted=accepted,met=met,detail=detail)
    rows.append(row);print(json.dumps(row))

run('legitimate_canonical_schema_positive',source_count=1)
run('wrong_canonical_generation',lambda s:s['claim'].update(worker_generation='other'),
    error='result_generation_vs_claim')
run('null_receipt_and_descriptor_generation',lambda s:[
    row['producer_attestation']['runtime_identity'].update(runtime_instance_id=None)
    for row in [s['result'],*s['sources']]] +
    [s['ev']['structured_backtest_result']['native_execution_conformance']['producer_claim'].update(worker_generation=None)],
    error='result_generation_vs_claim')
run('blank_canonical_generation',lambda s:s['claim'].update(worker_generation=' '),error='canonical_generation')
run('wrong_canonical_target_node',lambda s:s['claim'].update(target_node='other-node'),error='canonical_claim_target')
run('missing_canonical_target_not_backfilled',lambda s:s['claim'].pop('target_node'),error='canonical_claim_target')
run('old_native_run_five_minutes_before_claim',lambda s:s['claim'].update(claimed_at=stamp(F['RUN']+300)),
    error='execution_predates_claim')
run('claim_clock_exact_two_seconds_allowed',lambda s:s['claim'].update(claimed_at=stamp(F['RUN']+2)))
run('claim_clock_three_seconds_rejected',lambda s:s['claim'].update(claimed_at=stamp(F['RUN']+3)),
    error='execution_predates_claim')
run('source_receipt_exact_two_seconds_allowed',lambda s:s['sources'][0].update(timestamp=stamp(F['RUN']+3)))
run('command_after_source_receipt_beyond_tolerance',lambda s:s['sources'][0].update(timestamp=stamp(F['RUN']+2)),
    error='execution_after_source_receipt')
run('naive_claim_time_rejected',lambda s:s['claim'].update(claimed_at='2026-09-09T12:00:00'),
    error='canonical_claim_time')
run('missing_source_hub_timestamp_rejected',lambda s:s['sources'][0].pop('timestamp'),
    error='canonical_source_receipt_time')
run('source_node_mismatch',lambda s:[s['sources'][0].update(node_id='other-node'),
    s['sources'][0]['producer_attestation'].update(node_id='other-node'),
    s['sources'][0]['producer_attestation']['lineage'].update(node_id='other-node')],error='receipt_node')
run('source_evidence_id_mismatch',lambda s:
    s['sources'][0]['producer_attestation']['lineage'].update(evidence_id='other'),error='receipt_evidence_identity')
run('source_artifact_hash_mismatch',lambda s:
    s['sources'][0]['producer_attestation']['artifact_binding'].update(artifact_sha256='f'*64),error='receipt_artifact_binding')
run('result_evidence_id_mismatch',lambda s:
    s['result']['producer_attestation']['lineage'].update(evidence_id='other'),error='receipt_evidence_identity')
run('result_artifact_id_mismatch',lambda s:
    s['result']['producer_attestation']['artifact_binding'].update(artifact_id='other.json'),error='receipt_artifact_binding')
run('physical_claim_sequence_contradiction',lambda s:s.update(physical_claim_seq=40),
    error='canonical_task_sequence_contradiction')
run('absent_claim_sequence_tag_uses_actual_SQL',lambda s:s['claim'].pop('_v8_commit_seq'))
run('identical_late_duplicate_ignored',lambda s:
    s['sources'].append(dict(copy.deepcopy(s['sources'][0]),kernel_commit_seq=31)),source_count=1)
run('only_late_source_cannot_rescue_result',lambda s:s['sources'][0].update(kernel_commit_seq=31),
    error='source_receipt_missing')

def conflicting(s,sequence):
    other=copy.deepcopy(s['sources'][0]);other.update(kernel_commit_seq=sequence,content_sha256='f'*64)
    other['producer_attestation']['artifact_binding']['artifact_sha256']='f'*64
    s['sources'].append(other)
run('later_conflicting_source_does_not_rewrite_past_result',lambda s:conflicting(s,31),source_count=1)
run('eligible_conflicting_source_still_rejected',lambda s:conflicting(s,21),error='conflicting_current_claim_capsules')

def absent_optional(s):
    for row in [s['result'],*s['sources']]:
        att=row['producer_attestation'];att.pop('node_id');att.pop('artifact_binding')
        att['lineage'].pop('node_id');att['lineage'].pop('evidence_id')
run('optional_attestation_fields_absent_not_fabricated',absent_optional)
run('wrong_sealed_source_hash_control',lambda s:
    s['sources'][0]['producer_attestation']['runtime_identity'].update(source_hash='0'*64),error='source_runtime_mismatch')
run('tampered_capsule_bytes_control',lambda s:
    (s['root']/'03_evidence/inbox/capsule.bin').write_bytes(b'changed'),error='received_bytes_mutated')

result=dict(cases=rows,total=len(rows),met=sum(row['met'] for row in rows),
    actual_sealed_native_recompute=True,actual_cashflow_consumer=True,native_API_oracle_used=False,
    runtime_identity=runtime,
    fixture_schema=dict(claim_fields=['task_id','claim_id','target_node','worker_generation','claimed_at'],
                        source_receipt_fields=['node_id','timestamp','kernel_commit_seq']),
    limits=['synthetic canonical SQLite and VERIFIED objects, no authentication entry exercised',
            'actual custody/native recompute paths; only unrelated compatibility/economic selection stubbed',
            'clock policy is floor/ceil integer seconds plus explicit 2 seconds, not subsecond attestation'])
with (OWN/'RESULTS.json').open('x') as handle:json.dump(result,handle,indent=2)
print(json.dumps({k:v for k,v in result.items() if k!='cases'},indent=2))
sys.exit(0 if all(row['met'] for row in rows) else 1)
