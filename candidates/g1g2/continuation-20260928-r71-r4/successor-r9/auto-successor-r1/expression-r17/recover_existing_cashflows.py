"""Reconcile an existing native execution; preserve the frozen INVALID witness.

The second witness is explicitly post-execution arithmetic under a separately
versioned processing bound. It is not a new trial or canonical acceptance.
"""
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import resource
import zipfile

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent
EVIDENCE = ROOT/'03_evidence/inbox/2026-09-30T20-07-00_local-01_67eafc266bce_freqtrade_min_backtest_local-01_20260930T200658Z.json'
CAPSULE = ROOT/'03_evidence/inbox/2026-09-30T20-06-56_local-01_c82358868c4f_native_execution_sources_dbedee1e11359858fa127fd467d1dad7bea42ec0ced4b18e38d89a5648f868ef.zip'

def raw(path, maximum=2097152):
    if not path.is_file() or path.resolve()!=path or path.stat().st_size>maximum:
        raise ValueError('bounded_physical_input')
    return path.read_bytes()

def ref(path):
    data=raw(path)
    return dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))

def freeze(path, data):
    with path.open('xb') as f:
        f.write(data)

def main():
    resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
    resource.setrlimit(resource.RLIMIT_CPU,(60,60))
    if ref(EVIDENCE)['sha256']!='d54afd85a5475590adf79bb8a3c7aed4446f2389d19950da50fdf7dce631f964':
        raise ValueError('original_worker_evidence_identity')
    if ref(CAPSULE)['sha256']!='dbedee1e11359858fa127fd467d1dad7bea42ec0ced4b18e38d89a5648f868ef':
        raise ValueError('existing_source_capsule_identity')
    evidence=json.loads(raw(EVIDENCE))
    old=evidence['structured_backtest_result']['trade_cashflow_evidence']
    conformance=evidence['structured_backtest_result']['native_execution_conformance']['report']
    with zipfile.ZipFile(CAPSULE) as z:
        if set(z.namelist())!={'stats.json','strategy.py','source.json','runtime_audit.json','export_metadata.json'}:
            raise ValueError('exact_capsule_members')
        if z.getinfo('stats.json').file_size>32*1024*1024:
            raise ValueError('native_stats_bound')
        stats=z.read('stats.json')
        for name,row in conformance['source']['files'].items():
            data=z.read(name)
            if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
                raise ValueError('native_source_member:'+name)
    module_path=ROOT/'10_scripts/qf_research_cashflow.py'
    spec=importlib.util.spec_from_file_location('_existing_cashflow_engine',module_path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.IMPLEMENTATION_VERSION!='1.0.2' or module.MAX_TRADES!=10000 or module.SOURCES!=old['source']:
        raise ValueError('exact_arithmetic_engine_identity')
    export=module.load_export_bytes(stats)
    contract=json.loads(json.dumps(old['contract']))
    original=module.build_cashflow_evidence(export,evidence['strategy_class'],
        dict(require_trade_cashflows=True,cashflow_evidence_contract=contract))
    if original['canonical_sha256']!=old['canonical_sha256'] or original['errors']!=[dict(code='trade_limit_exceeded',field='trades')]:
        raise ValueError('frozen_invalid_witness_not_reproduced')
    new_contract=dict(contract,max_trades=10000)
    if {k:v for k,v in new_contract.items() if k!='max_trades'}!={k:v for k,v in contract.items() if k!='max_trades'}:
        raise ValueError('economic_terms_changed')
    params=dict(require_trade_cashflows=True,cashflow_evidence_contract=new_contract)
    report=module.build_cashflow_evidence(export,evidence['strategy_class'],params)
    replay=module.build_cashflow_evidence(export,evidence['strategy_class'],params)
    if report['canonical_sha256']!=replay['canonical_sha256']:
        raise ValueError('replay_changed')
    out=HERE/'existing-execution-cashflow-recovery'
    out.mkdir(exist_ok=False)
    encoded=module.canonical_bytes(report)
    report_path=out/'post_execution_arithmetic_witness.json.gz'
    freeze(report_path,gzip.compress(encoded,mtime=0))
    result=dict(schema_version='post_execution_processing_capacity_audit_v1',
        at=datetime.now(timezone.utc).isoformat(),builder='OpenAI Codex',
        task_id=evidence['task_id'],claim_id=conformance['producer_claim']['claim_id'] if 'producer_claim' in conformance else evidence['structured_backtest_result']['native_execution_conformance']['producer_claim']['claim_id'],
        original_worker_evidence=ref(EVIDENCE),original_source_capsule=ref(CAPSULE),
        original_processing_contract=contract,original_invalid_witness_sha256=old['canonical_sha256'],
        original_invalid_witness_reproduced=True,
        capacity_revision=dict(original_max_trades=1000,post_execution_audit_max_trades=10000,
            bound_source='existing_engine_1.0.2_MAX_TRADES',economic_terms_changed=False,
            frozen_contract_changed=False,post_execution=True,not_frozen_trial_conformance=True),
        arithmetic_engine=ref(module_path),execution_returncode=evidence['backtest_command']['returncode'],
        native_strategy=evidence['strategy_class'],native_stats_sha256=hashlib.sha256(stats).hexdigest(),
        processing_result=dict(status=report['status'],valid=report['valid'],complete=report['complete'],
            errors=report['errors'],count=report['count'],totals=report.get('totals'),
            reconciliation=report.get('reconciliation'),canonical_sha256=report['canonical_sha256']),
        original_data_semantics_not_upgraded=True,independent_acceptance=False,
        economic_promotion=False,new_economic_attempts=0,new_model_calls=0,
        replay_same=True,report=ref(report_path),uncompressed_report_sha256=hashlib.sha256(encoded).hexdigest(),
        report_uncompressed_bytes=len(encoded),needs_independent_arithmetic_and_capacity_classification=True)
    body=(json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
    freeze(out/'receipt.json',body)
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
    main()
