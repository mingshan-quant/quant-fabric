"""Affected confirmation using actual consulted v108 capsule/cash APIs, no oracle."""
import ast
import copy
import json
from pathlib import Path

OWN=Path(__file__).resolve().parent
tree=ast.parse((OWN/'probe.py').read_text())
stop=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.Expr) and
          isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='case')
env={'__file__':str(OWN/'probe.py')}
exec(compile(ast.Module(body=tree.body[:stop],type_ignores=[]),'<own-probe-definitions>','exec'),env)
api,cf,F,controller= [env[k] for k in ('api','cf','F','controller')]
real_recompute,real_outcome=api.recompute_native_execution,controller.evidence_outcome

def state(name):
    s=env['new_state']('real-'+name)
    export,metadata,_=F['fixture']()
    p=s['params']; p['slippage_assumption']=0.0002
    p['cashflow_evidence_contract']['slippage']['close_rate']='0.0002'
    p['deterministic_validator_metadata']=dict(bundle_sha256='7'*64,
        execution_contract_sha256='8'*64,freqtrade_version_expected='2026.8')
    cash=cf.build_cashflow_evidence(export,F['STRATEGY'],p)
    native=export['strategy'][F['STRATEGY']]
    summary=dict(strategy=F['STRATEGY'],pairs=p['pairs'],timeframe=p['timeframe'],timerange=p['timerange'],
        total_trades=1,profit_total_abs=float(native['profit_total_abs']),
        profit_total_pct=float(native['profit_total'])*100,
        native_profit_fields=cf.native_profit_fields_for_json(native),trade_cashflow_evidence=cash)
    audit=dict(schema_version='freqtrade_offline_metadata_runtime_audit_v1',status='installed',
        installed_at=s['ev']['backtest_command']['started_at'],bundle_sha256='7'*64,
        contract_sha256='8'*64,freqtrade_version='2026.8',network_block='ccxt_sync_and_async_fetch_for_binanceusdm')
    snapshot=dict(archive=b'synthetic-native-archive-hash-subject',basename='backtest-result-fixture.zip',
        stats=cf.canonical_bytes(export),metadata=cf.canonical_bytes(metadata),embedded=F['BODY'])
    window=api.execution_window(s['ev']['backtest_command'])
    raw=api.make_capsule(snapshot,env['encode'](audit),window)
    report=real_recompute(raw,p,summary,window)
    assert report['conformant'] is True, report['checks']
    descriptor=s['ev']['structured_backtest_result']['native_execution_conformance']
    descriptor['report']=report
    summary['native_execution_conformance']=descriptor
    s['ev']['structured_backtest_result']=summary
    (s['root']/'03_evidence/inbox/capsule.bin').write_bytes(raw)
    src=s['sources'][0]; src['content_sha256']=api.sha(raw)
    src['producer_attestation']['artifact_binding']['artifact_sha256']=api.sha(raw)
    return s

rows=[]
def run(name,change=lambda s:None,should_reject=True):
    s=state(name);change(s)
    try:
        value=env['invoke'](s,True,native_recompute=real_recompute,outcome_reader=real_outcome)
        accepted=True;detail={'hub_recomputed':value['hub_recomputed'],
            'conformant':value['report']['conformant'],'cashflow_status':value['report']['cashflow_status']}
    except Exception as exc:
        accepted=False;detail={'error_class':type(exc).__name__,'error':str(exc)}
    row=dict(name=name,expected_reject=should_reject,accepted=accepted,
             met=(not accepted if should_reject else accepted),detail=detail)
    rows.append(row);print(json.dumps(row))

run('baseline',should_reject=False)
run('claim_generation_changed',lambda s:s['claim'].update(worker_generation='generation-other'))
run('null_generation_on_both_receipts',lambda s:[
    row['producer_attestation']['runtime_identity'].update(runtime_instance_id=None)
    for row in [s['result'],*s['sources']]] +
    [s['ev']['structured_backtest_result']['native_execution_conformance']['producer_claim'].update(worker_generation=None)])
run('physical_claim_after_result',lambda s:s.update(physical_claim_seq=40))
run('other_source_node',lambda s:[s['sources'][0].update(node_id='other-node'),
    s['sources'][0]['producer_attestation'].update(node_id='other-node'),
    s['sources'][0]['producer_attestation']['lineage'].update(node_id='other-node')])
run('source_evidence_id_contradiction',lambda s:
    s['sources'][0]['producer_attestation']['lineage'].update(evidence_id='other-evidence'))
run('source_artifact_hash_contradiction',lambda s:
    s['sources'][0]['producer_attestation']['artifact_binding'].update(artifact_sha256='f'*64))
run('old_command_under_new_claim',lambda s:s['claim'].update(timestamp='2026-09-10T00:00:00+00:00'))
run('old_command_inside_claim_but_before_new_lease',lambda s:s['claim'].update(
    lease_issued_at='2026-09-10T00:00:00+00:00',lease_expires_at='2026-09-10T01:00:00+00:00'))
run('same_hash_late_duplicate',lambda s:s['sources'].append(dict(copy.deepcopy(s['sources'][0]),kernel_commit_seq=31)),
    should_reject=False)
run('real_api_wrong_source_runtime_control',lambda s:
    s['sources'][0]['producer_attestation']['runtime_identity'].update(source_hash='0'*64))

result=dict(cases=rows,total=len(rows),met=sum(r['met'] for r in rows),
    actual_v108_recompute_used=True,actual_cashflow_consumer_used=True,
    limits=['synthetic attestation rows, not real signatures or live ingestion',
            'unfrozen v108 snapshot API only, no release acceptance',
            'only economic branch/interpretation/selection and compatibility prechecks stubbed'])
with (OWN/'RESULTS-real-api.json').open('x') as handle:
    json.dump(result,handle,indent=2)
print(json.dumps({k:v for k,v in result.items() if k!='cases'},indent=2))
