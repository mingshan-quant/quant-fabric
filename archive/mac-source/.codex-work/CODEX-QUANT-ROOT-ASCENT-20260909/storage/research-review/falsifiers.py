#!/usr/bin/env python3
"""Builder-side review: run candidate code only against synthetic owned fixtures."""
import contextlib
import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
from datetime import datetime, timezone

OWN=Path(__file__).resolve().parent
MISSION=OWN.parents[1]
TARGETS={
    'controller':MISSION/'candidate/research_program_controller.py',
    'strategy':MISSION/'research/FundingCarryTemplate.py',
    'builder':MISSION/'research/build_frozen_program.py',
    'cashflow':MISSION/'worker-candidate/qf_research_cashflow.py',
    'worker_client':MISSION/'worker-candidate/local_worker_client.py',
}
SOURCES={k:p.read_text() for k,p in TARGETS.items()}
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def mod(name,key):
    m=types.ModuleType(name);m.__file__=str(TARGETS[key]);exec(compile(SOURCES[key],str(TARGETS[key]),'exec'),m.__dict__);return m
def write(p,value):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value))
result={'review_class':'BUILDER_SIDE_INDEPENDENT_ENGINEERING_NOT_FORMAL_ACCEPTANCE',
        'source_sha256':{str(TARGETS[k]):hashlib.sha256(v.encode()).hexdigest() for k,v in SOURCES.items()},
        'shared_writes':False,'production_calls':False,'falsifiers':{}}
with tempfile.TemporaryDirectory(dir=OWN) as tmp:
    root=Path(tmp);os.environ['QF_ROOT']=str(root)
    c=mod('review_controller','controller');b=mod('review_builder','builder');cashmod=mod('review_cashflow','cashflow')
    b.REPORT.mkdir(parents=True);(b.REPORT/'FundingCarryTemplate.py').write_text(SOURCES['strategy'])
    write(root/'09_configs/research_artifact_bindings_v1.json',{'bindings':[{'binding_id':'n1-cross-asset-funding-price-20260831'}]})
    metadata=types.ModuleType('deterministic_validator_metadata_artifact_producer')
    metadata.ensure_contracts=lambda *args,**kwargs:{'status':'SYNTHETIC_METADATA_OK'}
    ingestion=types.ModuleType('safe_task_ingestion')
    ingestion.lookup_deterministic_validator_metadata_contract=lambda *args:{'execution_contract_sha256':'a'*64}
    ingestion.validate_deterministic_validator_metadata_contract=lambda task:[]
    producer=types.ModuleType('research_artifact_revision_producer')
    producer.LOCK_PATH=root/'synthetic-producer.lock';producer.PUBLICATION_STATE=root/'synthetic-publication.json'
    producer.read_json=lambda *args:{};producer.atomic_json=lambda *args:None
    producer.publish=lambda binding,previous,write:{'status':'PUBLISHED','latest':{'material_signature_sha256':'b'*64,'bundle_sha256':'c'*64,'research_identity':binding['research_identity']}}
    sys.modules.update(deterministic_validator_metadata_artifact_producer=metadata,safe_task_ingestion=ingestion,research_artifact_revision_producer=producer)
    with contextlib.redirect_stdout(io.StringIO()):b.build()
    program=json.loads((b.DEST/'program.json').read_text());now=datetime.now(timezone.utc)
    write(root/'09_configs/research_programs_v1.json',json.loads((getattr(b,'OUT',b.REPORT)/'program_registry_candidate.json').read_text()))
    tasks={t['trial_id']:c.build_task(program,{'trial':t,'research_semantic_sha256':c.digest(t['research_identity'])},root) for t in program['trials']}
    db=root/'14_ledgers/v8_canonical_core.sqlite3';db.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(db);conn.execute('CREATE TABLE outbox (ledger_path TEXT, payload_json TEXT, commit_seq INTEGER, ordinal INTEGER)')
    conn.commit();conn.close()
    # Exact emitted task, real proposed Worker cashflow validator. No backtest/imports.
    outcome=cashmod.build_cashflow_evidence({},tasks['carry']['params']['strategy'],tasks['carry']['params'])
    result['falsifiers']['missing_cashflow_contract']={'generated_param_present':'cashflow_evidence_contract' in tasks['carry']['params'],
        'worker_status':outcome['status'],'worker_errors':outcome['errors']}
    strategy_name=tasks['carry']['params']['strategy']
    zero_export={'strategy':{strategy_name:{'trades':[],'total_trades':0,'trading_mode':'futures',
                                            'stake_currency':'USDT','profit_total_abs':0}}}
    valid_cash=cashmod.build_cashflow_evidence(zero_export,strategy_name,tasks['carry']['params'])
    result['falsifiers']['generated_contract_worker_smoke']={'status':valid_cash['status'],
        'valid':valid_cash['valid'],'complete':valid_cash['complete'],'errors':valid_cash['errors'],
        'scope':'SYNTHETIC_ZERO_TRADES_SCHEMA_SMOKE_NOT_BACKTEST'}
    # Recheck the current-state admission fix against real synthetic SQL history.
    admitted=[];rejected={}
    for trial_id,task in tasks.items():
        try:
            c.validate_registered_task(task,root);admitted.append(trial_id)
        except ValueError as exc:rejected[trial_id]=str(exc)
    result['falsifiers']['unselected_branches_admitted']={'normal_selector':c.select_trial(program,[],{},now)['trial']['trial_id'],
        'gate_admits_before_any_result':admitted,'rejected':rejected,'max_executions':program['budget']['max_executions'],
        'metadata_checker_stubbed':True}
    # Additional executable cost contract is not compared against frozen key set.
    graft=copy.deepcopy(tasks['carry'])
    graft['params']['cashflow_evidence_contract']={
        'schema':'cashflow_evidence_v1','evidence_class':'development','freqtrade_version':'2026.8',
        'market_type':'futures','stake_currency':'USDT','amount_semantics':'freqtrade_base_currency',
        'position_model':'single_entry_single_exit','max_trades':10000,'fee_rate_per_leg':'0.0005',
        'slippage':{'open_rate':'0','close_rate':'0'},
        'preregistered_stress':{'registration_id':'UNFROZEN_INJECTED_COST_CONTRACT','open_slippage_rate':'0',
                              'close_slippage_rate':'0','additional_fee_rate':'0','adverse_funding_rate_once':'0'}}
    try:c.validate_registered_task(graft,root);graft_admission='PASSED'
    except ValueError as exc:graft_admission='REJECTED:'+str(exc)
    accepted_contract=cashmod._contract(graft['params'])
    result['falsifiers']['unfrozen_zero_cost_contract_admitted']={'admission':graft_admission,
        'program_slippage_per_side':program['cost_model']['slippage_per_side'],
        'worker_used_slippage':accepted_contract['slippage'],'worker_used_stress':accepted_contract['preregistered_stress']}
    extra=copy.deepcopy(tasks['carry']);extra['params']['venv_path']=str(root/'UNFROZEN_RUNTIME')
    try:c.validate_registered_task(extra,root);extra_admission='PASSED'
    except ValueError as exc:extra_admission='REJECTED:'+str(exc)
    tree=ast.parse(SOURCES['worker_client'])
    layout_function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_freqtrade_layout')
    ns={'Path':Path};exec(compile(ast.Module(body=[layout_function],type_ignores=[]),str(TARGETS['worker_client']),'exec'),ns)
    layout=ns['_freqtrade_layout'](None,extra['params'])
    result['falsifiers']['unfrozen_runtime_parameter_admitted']={'admission':extra_admission,
        'extra_key':'venv_path','worker_python_selection_changed':'UNFROZEN_RUNTIME' in str(layout['python_exe']),
        'worker_code_scope':'EXACT_AST_LAYOUT_FUNCTION_ONLY_NO_INTERPRETER_EXECUTION'}
    invalid_cash={'status':'VALID','valid':False,'complete':False,'schema':'WRONG_SCHEMA',
                  'strategy':'WRONG_STRATEGY','contract_sha256':'d'*64,'totals':{'price_pnl':'0','funding_pnl':'0','fees':'0','slippage_cost':'0'}}
    wrong={'task_id':'UNRELATED_TASK','node_id':'UNRELATED_NODE','status_ok':True,
           'structured_backtest_result':{'trade_cashflow_evidence':invalid_cash}}
    result['falsifiers']['invalid_cash_accepted']={'accepted':c.evidence_outcome(wrong,tasks['carry']['params']) is not None,
        'cash_valid':False,'cash_complete':False,'declared_strategy':'WRONG_STRATEGY'}
    # Real canonical SQL query over a synthetic sqlite DB, no production evidence.
    conn=sqlite3.connect(db)
    completed=copy.deepcopy(tasks['carry']);completed['status']='completed'
    ep=root/'03_evidence/inbox/synthetic-wrong-identity.json';write(ep,wrong)
    index={'task_id':completed['task_id'],'evidence_type':'freqtrade_min_backtest','stored_as':ep.name,'content_sha256':hashlib.sha256(ep.read_bytes()).hexdigest()}
    conn.execute('INSERT INTO outbox VALUES (?,?,?,0)',(str(root/'14_ledgers/tasks.jsonl'),json.dumps(completed),20))
    conn.execute('INSERT INTO outbox VALUES (?,?,?,0)',(str(root/'14_ledgers/evidence_index.jsonl'),json.dumps(index),10))
    conn.commit();conn.close()
    def next_trial():
        try:
            candidate=c.observer_candidate()
            return {'next_emitted_trial':candidate['planned_task']['params']['research_program_trial_id'] if candidate else None}
        except ValueError as exc:return {'rejected':str(exc)}
    result['falsifiers']['wrong_outer_identity']=next_trial()
    matching=copy.deepcopy(wrong);matching.update(task_id=completed['task_id'],node_id='local-01')
    write(ep,matching);index['content_sha256']=hashlib.sha256(ep.read_bytes()).hexdigest()
    conn=sqlite3.connect(db);conn.execute('UPDATE outbox SET payload_json=? WHERE ledger_path=?',
        (json.dumps(index),str(root/'14_ledgers/evidence_index.jsonl')));conn.commit();conn.close()
    result['falsifiers']['invalid_cash_pre_task_evidence_advances']={**next_trial(),
        'evidence_commit_seq':10,'task_commit_seq':20,'outer_identity_matches':True,
        'cash_valid':False,'cash_complete':False,'cash_schema':'WRONG_SCHEMA','cash_strategy':'WRONG_STRATEGY',
        'note':'Local synthetic canonical outbox; upstream receiver validation not exercised'}
    matching['structured_backtest_result']['trade_cashflow_evidence']=valid_cash
    write(ep,matching);index['content_sha256']=hashlib.sha256(ep.read_bytes()).hexdigest()
    conn=sqlite3.connect(db);conn.execute('UPDATE outbox SET payload_json=? WHERE ledger_path=?',
        (json.dumps(index),str(root/'14_ledgers/evidence_index.jsonl')));conn.commit();conn.close()
    result['falsifiers']['valid_cash_pre_task_evidence_advances']={**next_trial(),
        'evidence_commit_seq':10,'task_commit_seq':20,'cash_generated_by_real_worker_validator':True}
    outside=root/'14_ledgers/synthetic-non-input.json';write(outside,matching)
    escaped=copy.deepcopy(index);escaped['stored_as']='../../14_ledgers/synthetic-non-input.json'
    escaped['content_sha256']=hashlib.sha256(outside.read_bytes()).hexdigest()
    conn=sqlite3.connect(db);conn.execute('UPDATE outbox SET payload_json=? WHERE ledger_path=?',
        (json.dumps(escaped),str(root/'14_ledgers/evidence_index.jsonl')));conn.commit();conn.close()
    result['falsifiers']['inbox_escape_consumed']={**next_trial(),'stored_as':escaped['stored_as'],
        'data':'SYNTHETIC_ONLY; no protected production data accessed'}
    # Fee-only evidence with no actual executed trades drives an economic branch.
    result['falsifiers']['zero_trade_branch']={'branch':c.branch_class(valid_cash),
        'minimum_trade_count_checked':False}
    result['falsifiers']['strategy_static_causality']={'future_shift_or_forward_asof':False,
        'settlement_lag_hours':1,'asof_direction':'backward','trend_shift':1,
        'runtime_dataframe_test':'NOT_RUN_LOCAL_PANDAS_UNAVAILABLE','config_precedence':'NEEDS_RUNTIME_CHECK'}
result['source_unchanged']={str(p):hashlib.sha256(p.read_bytes()).hexdigest()==result['source_sha256'][str(p)] for p in TARGETS.values()}
print(json.dumps(result,indent=2,sort_keys=True))
