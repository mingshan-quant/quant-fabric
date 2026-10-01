"""Independent Main custody boundary probes; no engine, live DB, or economic reads.

The unfrozen v108 recompute entry is replaced ONLY by a deterministic synthetic
report oracle for Main custody cases. Its real file reader/hash/window APIs remain
in use. Actual capsule/API smoke is separate and never counted as custody success.
"""
import ast
import copy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

OWN = Path(__file__).resolve().parent
SNAP = OWN/'snapshot'
sys.path[:0] = [str(SNAP/'candidate'), str(SNAP/'worker-v108'), str(OWN.parent)]
import native_execution_result_custody as custody
import research_program_controller as controller
import qf_native_execution_artifact as api
import qf_research_cashflow as cf
from official_projection import native_projection

def load_fixture():
    tree = ast.parse((OWN.parent/'probe.py').read_text())
    names = {'STRATEGY','BODY','START','END','RUN'}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'fixture' or
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
    # START, END, RUN use tuple assignment in the independent fixture.
    nodes += [n for n in tree.body if isinstance(n, ast.Assign) and any(
        isinstance(t, ast.Tuple) and any(isinstance(v, ast.Name) and v.id == 'RUN' for v in t.elts)
        for t in n.targets)]
    env = dict(cf=cf, hashlib=hashlib, Decimal=Decimal, native_projection=native_projection)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<independent-fixture-definitions>', 'exec'), env)
    return env

F = load_fixture()
RESULTS = []

def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()

def oracle(raw, params, structured, window):
    value = json.loads(raw)
    assert value['window'] == window
    assert value['report']['fixture_marker'] == 'independent-custody-only'
    return value['report']

def new_state(name):
    root = OWN/'cases'/name
    inbox = root/'03_evidence/inbox'
    inbox.mkdir(parents=True, exist_ok=True)
    _, _, params = F['fixture']()
    runtime = dict(version='1.1.23.108', package_hash='1'*64,
                   source_hash='2'*64, manifest_identity_hash='3'*64)
    params.update(require_native_execution_contract_v1=True, research_only=True,
        candidate_stage='discovery', live_forbidden=True, dry_run_forbidden=True,
        require_cashflow_worker_identity=runtime, strategy_class=F['STRATEGY'],
        research_program_id='independent-program', research_program_trial_id='trial-a',
        research_input_artifact=dict(research_identity={'fixture':'only'},artifact_id='input',
            artifact_version='1',bundle_sha256='4'*64,manifest_sha256='5'*64),
        execution_contract_sha256='6'*64)
    window = [F['RUN'], F['RUN']+5]
    report = dict(conformant=True, fixture_marker='independent-custody-only',
                  original_window=window)
    raw = encode(dict(window=window, report=report))
    (inbox/'capsule.bin').write_bytes(raw)
    def att(evidence_id, stored_as, content):
        return dict(attestation_status='VERIFIED', runtime_identity_match=True,
            authenticated_scope='node_bound', conflicts=[], node_id='local-01',
            lineage=dict(task_id='task-a',claim_id='claim-a',evidence_id=evidence_id,node_id='local-01'),
            artifact_binding=dict(bound=True,hub_computed=True,artifact_id=stored_as,
                                  artifact_sha256=content),
            runtime_identity=dict(worker_version=runtime['version'],runtime_instance_id='generation-a',
                **{k:runtime[k] for k in ('package_hash','source_hash','manifest_identity_hash')}))
    source = dict(task_id='task-a',node_id='local-01',evidence_id='source-a',
        evidence_type=api.ARCHIVE_TYPE,stored_as='capsule.bin',content_sha256=api.sha(raw),
        kernel_commit_seq=20,producer_attestation=att('source-a','capsule.bin',api.sha(raw)))
    cash = {'strategy':F['STRATEGY'], 'contract_sha256':controller.digest(params['cashflow_evidence_contract'])}
    ev = dict(task_id='task-a',node_id='local-01',status_ok=True,
        timerange=params['timerange'],external_fetch_allowed=False,
        research_input_artifact=dict(ok=True, **params['research_input_artifact']),
        deterministic_validator_metadata=dict(runtime_audit_valid=True,execution_contract_sha256='6'*64),
        backtest_command=dict(started_at=datetime.fromtimestamp(window[0],timezone.utc).isoformat(),
                              finished_at=datetime.fromtimestamp(window[1],timezone.utc).isoformat()),
        structured_backtest_result=dict(trade_cashflow_evidence=cash,
            native_execution_conformance=dict(schema_version=api.SCHEMA,requested=True,
                producer_claim=dict(task_id='task-a',claim_id='claim-a',worker_generation='generation-a'),
                report=report)))
    result = dict(task_id='task-a',node_id='local-01',evidence_id='result-a',
        evidence_type='freqtrade_min_backtest',stored_as='result.json',kernel_commit_seq=30,
        producer_attestation=att('result-a','result.json','will-bind'))
    claim = dict(task_id='task-a',claim_id='claim-a',worker_generation='generation-a',
        _v8_commit_seq=10,status='running',params=params,
        timestamp=datetime.fromtimestamp(window[0]-1,timezone.utc).isoformat())
    return dict(root=root,params=params,ev=ev,result=result,sources=[source],claim=claim,
                physical_claim_seq=10)

def invoke(s, use_controller=False, native_recompute=oracle, outcome_reader=None):
    outcome_reader = outcome_reader or (lambda ev,p:ev['structured_backtest_result']['trade_cashflow_evidence'])
    with patch.object(api, 'recompute_native_execution', native_recompute):
        if not use_controller:
            return custody.recompute_received(s['ev'],s['result'],s['sources'],s['params'],s['claim'],s['root'])
        root=s['root']; (root/'14_ledgers').mkdir(exist_ok=True)
        raw=encode(s['ev']); (root/'03_evidence/inbox/result.json').write_bytes(raw)
        s['result']['content_sha256']=api.sha(raw)
        s['result']['producer_attestation']['artifact_binding']['artifact_sha256']=api.sha(raw)
        database=root/'14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(database) as conn:
            conn.execute('CREATE TABLE outbox (ledger_path TEXT, payload_json TEXT, commit_seq INTEGER, ordinal INTEGER)')
            conn.execute('INSERT INTO outbox VALUES (?,?,?,0)',
                (str(root/'14_ledgers/tasks.jsonl'),encode(s['claim']).decode(),s['physical_claim_seq']))
            for row in [*s['sources'],s['result']]:
                conn.execute('INSERT INTO outbox VALUES (?,?,?,0)',
                    (str(root/'14_ledgers/evidence_index.jsonl'),encode(row).decode(),row['kernel_commit_seq']))
        program=dict(program_id='independent-program',trials=[dict(research_identity={'fixture':'only'})])
        with patch.object(controller,'compatibility_parent',return_value=None), \
             patch.object(controller,'pre_execution_transport_failure',return_value=False), \
             patch.object(controller,'evidence_outcome',side_effect=outcome_reader), \
             patch.object(controller,'branch_class',return_value=None), \
             patch.object(controller,'interpretation',return_value={'fixture':'not_economic_analysis'}), \
             patch.object(controller,'select_trial',side_effect=lambda p,t,o,*a:dict(observed_trials=sorted(o))):
            selection, refs=controller.program_runtime(program,root)
        assert selection['observed_trials']==['trial-a'] and refs['trial-a']['native_execution_conformance']['hub_recomputed']
        return refs['trial-a']['native_execution_conformance']

def case(name, change=lambda s:None, *, controller_path=False, should_reject=False):
    s=new_state(name); change(s)
    try:
        value=invoke(s,controller_path)
        accepted=True; detail={'hub_recomputed':value['hub_recomputed'],'formal_acceptance':value['formal_acceptance']}
    except Exception as exc:
        accepted=False; detail={'error_class':type(exc).__name__,'error':str(exc)}
    row=dict(name=name,controller_path=controller_path,expected_reject=should_reject,
             accepted=accepted,met=(not accepted if should_reject else accepted),detail=detail)
    RESULTS.append(row)
    print(json.dumps(row))

case('baseline_real_reader_controller_receipt',controller_path=True)
case('claim_generation_changed',lambda s:s['claim'].update(worker_generation='generation-other'),
     controller_path=True,should_reject=True)
case('null_generation_on_both_receipts',lambda s:[
    row['producer_attestation']['runtime_identity'].update(runtime_instance_id=None)
    for row in [s['result'],*s['sources']]] +
    [s['ev']['structured_backtest_result']['native_execution_conformance']['producer_claim'].update(worker_generation=None)],
    controller_path=True,should_reject=True)
case('physical_claim_after_capsule_and_result_payload_before',lambda s:s.update(physical_claim_seq=40),
     controller_path=True,should_reject=True)
case('source_authenticated_for_other_node',lambda s:[s['sources'][0].update(node_id='other-node'),
    s['sources'][0]['producer_attestation'].update(node_id='other-node'),
    s['sources'][0]['producer_attestation']['lineage'].update(node_id='other-node')],
    controller_path=True,should_reject=True)
case('source_attestation_evidence_id_contradiction',lambda s:
    s['sources'][0]['producer_attestation']['lineage'].update(evidence_id='different-evidence'),
    controller_path=True,should_reject=True)
case('source_attestation_artifact_hash_contradiction',lambda s:
    s['sources'][0]['producer_attestation']['artifact_binding'].update(artifact_sha256='f'*64),
    controller_path=True,should_reject=True)
case('old_command_capsule_replayed_under_new_claim',lambda s:
    s['claim'].update(timestamp='2026-09-10T00:00:00+00:00'),controller_path=True,should_reject=True)
case('hash_mutation_negative_control',lambda s:
    (s['root']/'03_evidence/inbox/capsule.bin').write_bytes(b'wrong'),should_reject=True)
case('wrong_source_generation_negative_control',lambda s:
    s['sources'][0]['producer_attestation']['runtime_identity'].update(runtime_instance_id='different'),should_reject=True)
case('source_receipt_after_result_negative_control',lambda s:
    s['sources'][0].update(kernel_commit_seq=40),should_reject=True)
case('source_symlink_negative_control',lambda s:[
    (s['root']/'03_evidence/inbox/link.bin').symlink_to('capsule.bin'),
    s['sources'][0].update(stored_as='link.bin')],should_reject=True)
case('recompute_mismatch_negative_control',lambda s:
    s['ev']['structured_backtest_result']['native_execution_conformance']['report'].update(extra=True),should_reject=True)
case('same_hash_duplicate_receipt_before_result',lambda s:s['sources'].append(copy.deepcopy(s['sources'][0])))
case('same_hash_late_duplicate_invalidates_prior_result',lambda s:
    s['sources'].append(dict(copy.deepcopy(s['sources'][0]),kernel_commit_seq=31)))

def api_smoke():
    export,metadata,params=F['fixture']()
    params['strategy_class']=F['STRATEGY']
    params['deterministic_validator_metadata']=dict(bundle_sha256='7'*64,
        execution_contract_sha256='8'*64,freqtrade_version_expected='2026.8')
    audit=dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1',status='installed',
        installed_at=datetime.fromtimestamp(F['RUN'],timezone.utc).isoformat(),bundle_sha256='7'*64,
        contract_sha256='8'*64,freqtrade_version='2026.8',network_block='ccxt_sync_and_async_fetch_for_binanceusdm')
    snapshot=dict(archive=b'synthetic-archive-hash-subject',basename='backtest-result-fixture.zip',
        stats=cf.canonical_bytes(export),metadata=cf.canonical_bytes(metadata),embedded=F['BODY'])
    raw=api.make_capsule(snapshot,encode(audit),[F['RUN'],F['RUN']+5])
    (OWN/'api-smoke-capsule.zip').write_bytes(raw)
    try:
        value=api.recompute_native_execution(raw,params,{},[F['RUN'],F['RUN']+5])
        outcome={'returned':True,'conformant_key_present':'conformant' in value}
    except Exception as exc:
        outcome={'returned':False,'error_class':type(exc).__name__,'error':str(exc)}
    return dict(scope='unfrozen_v108_api_observation_not_Main_failure',**outcome)

summary=dict(cases=RESULTS,met=sum(r['met'] for r in RESULTS),total=len(RESULTS),
    real_api_smoke=api_smoke(),limits=['synthetic authentication rows, no signature or real ingestion exercised',
    'native recompute boundary oracle only; real reader/hash/window APIs retained',
    'controller outcome/classification functions stubbed; custody and SQLite selection not stubbed'])
with (OWN/'RESULTS.json').open('x') as handle:
    json.dump(summary,handle,indent=2)
print(json.dumps({k:v for k,v in summary.items() if k!='cases'},indent=2))
