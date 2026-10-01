"""Bounded existing-interface tests; synthetic cashflows, no strategy execution."""
import ast
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import types

B=Path(__file__).resolve().parent
S=B/'source'
I=B/'isolated-tests-v112'
I.mkdir(exist_ok=True)
sys.path.insert(0,str(S/'11_packages/local-worker-client_windows_v1'))
import qf_research_cashflow as cashflow
import qf_native_execution_contract as native


def audit(event,args):
    if event in ('subprocess.Popen','os.system','socket.connect'):
        raise RuntimeError('forbidden_effect:'+event)
    if event=='open' and isinstance(args[0],(str,bytes)):
        p=Path(os.fsdecode(args[0])).resolve()
        if any(x in str(p) for x in ('protected_escrow','forward_outcome','oos_outcome')):
            raise RuntimeError('protected_read')
        if isinstance(args[2],int) and args[2] & (1|2|64|512|1024):
            p.relative_to(B)


sys.addaudithook(audit)


def functions(relative,names,namespace,classname=None):
    p=S/relative
    tree=ast.parse(p.read_bytes())
    nodes=tree.body
    if classname:nodes=next(n.body for n in nodes if isinstance(n,ast.ClassDef) and n.name==classname)
    selected=[n for n in nodes if isinstance(n,ast.FunctionDef) and n.name in names]
    assert len(selected)==len(names)
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*selected],type_ignores=[])
    exec(compile(ast.fix_missing_locations(module),str(p),'exec'),namespace)
    return namespace


results=[]


def record(name,actual,expected):
    assert actual==expected,(name,actual,expected)
    results.append({'id':name,'actual':actual,'expected':expected,'pass':True})


program_ns=functions('10_scripts/research_program_controller.py',
    ['digest','file_sha','load','timestamp','resolve','validate_program','build_task','validate_registered_task'],
    {'hashlib':hashlib,'json':json,'datetime':datetime,'timezone':timezone,'Path':Path,'ROOT':I,
     'SCHEMA':'governed_research_program_v1','KINDS':{'EVALUATOR_CALIBRATION'}})
template=json.loads((B/'native-fields/legacy.task-template.json').read_bytes())
payload=I/'candidate.task.json';payload.write_text(json.dumps(template,sort_keys=True))
identity={'mechanism':'cross_asset_basis_crowding','information_source':'frozen public 73-event basis features',
          'intervention':'legacy versus per-operator sign calibration','window':'frozen/events-precommit.json',
          'cost_model':'native-notional-fees-signed-funding-explicit-overlay'}
trial={'trial_id':'single_calibration','experiment_kind':'EVALUATOR_CALIBRATION','research_identity':identity,
       'independent_mechanism_increment':False,'task_payload_path':'candidate.task.json',
       'task_payload_sha256':hashlib.sha256(payload.read_bytes()).hexdigest()}
program={'schema_version':'governed_research_program_v1','program_id':'ISOLATED_GRAMMAR_FIXTURE',
         'owner_contract':'SYNTHETIC_NOT_AUTHORITY','expires_at':'2030-01-01T00:00:00Z',
         'research_only':True,'no_real_funds':True,'no_automatic_promotion':True,
         'sample_class':'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',
         'budget':{'max_executions':1,'max_task_seconds':1800},
         'cost_model':{'fee_per_side':.0005,'slippage_per_side':.0005},'trials':[trial]}
record('existing_program_accepts_calibration_kind',
       program_ns['validate_program'](program,datetime(2026,9,13,tzinfo=timezone.utc))['trials'][0]['experiment_kind'],
       'EVALUATOR_CALIBRATION')
selection={'trial':trial,'research_semantic_sha256':program_ns['digest'](identity)}
built=program_ns['build_task'](program,selection,I)
built=json.loads(json.dumps(built))
(I/'serialized-built-task.json').write_text(json.dumps(built,indent=2))
record('existing_builder_preserves_three_pairs',built['params']['pairs'],template['params']['pairs'])
record('existing_builder_not_new_mechanism',built['params']['independent_mechanism_increment'],False)
ungranted=copy.deepcopy(program);ungranted['owner_contract']=None
try:program_ns['validate_program'](ungranted,datetime(2026,9,13,tzinfo=timezone.utc));raise AssertionError('accepted')
except ValueError as exc:record('missing_authority_rejected',str(exc),'program_identity_authority_missing')
(I/'09_configs').mkdir(exist_ok=True)
(I/'09_configs/research_programs_v1.json').write_text('{"programs": []}')
try:program_ns['validate_registered_task'](built,I);raise AssertionError('admitted')
except ValueError as exc:record('no_registry_no_admission',str(exc),'program_admission_registry_ambiguous')

worker_relative='current-worker.py'
tree=ast.parse((S/worker_relative).read_bytes())
worker_class=next(n.name for n in tree.body if isinstance(n,ast.ClassDef) and any(isinstance(m,ast.FunctionDef) and m.name=='_run_structured_backtest' for m in n.body))
ns=functions(worker_relative,['_run_structured_backtest','_execute_freqtrade_min_backtest'],
             {'math':math,'os':os,'re':re},worker_class)


class BoundaryStop(Exception):pass


class WorkerStub:
    _run_structured_backtest=ns['_run_structured_backtest']
    _execute_freqtrade_min_backtest=ns['_execute_freqtrade_min_backtest']

    def __init__(self,ready):self.ready=ready;self.calls=[]
    def _prepare_research_input_artifact(self,task_id,params):
        self.calls.append('artifact_preflight')
        return {'requested':True,'ok':self.ready,'data_root':str(I/'data'),'errors':[] if self.ready else ['frozen_input_bundle_not_materialized']}
    def _finalize_light_evidence(self,task_id,kind,evidence):
        self.calls.append('isolated_sink')
        (I/'blocked-worker-evidence.json').write_text(json.dumps(evidence,indent=2))
        return evidence
    def _freqtrade_layout(self,p):return {k:I/k for k in ('user_data_path','backtest_results_path','data_path','strategies_path','repo_dir')}
    def _ensure_freqtrade_dirs(self,layout):pass
    def _resolve_backtest_strategy(self,layout,p,**kw):return p['strategy'],I/'strategy',{}
    def _normalize_market_type(self,p,pairs):return p['market_type']
    def _normalize_pairs_for_market(self,pairs,market):return pairs
    def _freqai_backtest_profile(self,*a):return {'enabled':False}
    def _write_public_freqtrade_config(self,*a):return I/'not-written-config.json'
    def _read_json_config_safe(self,*a):return {}
    def _prepare_backtest_data(self,*a):return {'all_ready':True}
    def _prepare_feature_sidecars(self,*a):return {'all_ready':True,'environment':{}}
    def _prepare_deterministic_validator_metadata(self,*a,**kw):return {'all_ready':True,'required':True,'environment':{}}
    def _backtest_input_dataset_manifest(self,*a):return {}
    def _freqtrade_execution_command(self,layout,metadata,*args):return ['DETERMINISTIC_STUB_NEVER_EXECUTED',*args]
    def _run_process(self,command,**kw):
        self.calls.append({'process_boundary_only':command,'timeout':kw['timeout']})
        raise BoundaryStop()


worker=WorkerStub(False)
evidence=worker._execute_freqtrade_min_backtest(built['task_id'],built['params'])
record('actual_handler_input_block_no_engine',
       [evidence['engine_started'],evidence['failure_reason'],worker.calls],
       [False,'research_input_artifact_invalid',['artifact_preflight','isolated_sink']])
worker=WorkerStub(True)
try:worker._execute_freqtrade_min_backtest(built['task_id'],built['params']);raise AssertionError('continued')
except BoundaryStop:pass
command=worker.calls[-1]['process_boundary_only']
(I/'worker-command-boundary.json').write_text(json.dumps(worker.calls[-1],indent=2))
record('positive_worker_three_pairs_one_strategy',
       [command.count('--strategy'), '--strategy-list' in command,command[command.index('--pairs')+1:command.index('--pairs')+4],worker.calls[-1]['timeout']],
       [1,False,template['params']['pairs'],1800])
negative=native.check_execution({'strategy':{'Legacy':{},'Corrected':{}}},{'Legacy':{},'Corrected':{}},{},'Legacy',b'',None)
record('existing_native_verifier_rejects_combined_strategy_export',negative['checks']['strategy_bytes_and_metadata'],{'quality':'MISMATCH','field':'strategy_set'})

source=S/'engine/optimize/backtesting.py'
tree=ast.parse(source.read_bytes())
klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Backtesting')
method=next(n for n in klass.body if isinstance(n,ast.FunctionDef) and n.name=='backtest')
outer=next(n for n in ast.walk(method) if isinstance(n,ast.If) and isinstance(n.test,ast.BoolOp) and '_can_short' in ast.unparse(n.test))
route=ast.parse('def route(self,row,pair,current_time,trade_dir,is_last_row):\n pass').body[0]
route.body=[copy.deepcopy(outer)]
local=types.SimpleNamespace(bt_trades_open_pp={},bt_open_open_trade_count=1)
bt_ns={'LocalTrade':local,'PairLocks':types.SimpleNamespace(is_pair_locked=lambda *a:False),'DATE_IDX':0}
functions('engine/optimize/backtesting.py',['backtest_loop'],bt_ns,'Backtesting')
exec(compile(ast.fix_missing_locations(ast.Module(body=[route],type_ignores=[])),str(source),'exec'),bt_ns)
for desired,expected in [('long',0),('short',1)]:
    trade=types.SimpleNamespace(is_short=False,has_open_position=True,entry_side='buy',exit_side='sell')
    trade.select_order=lambda side,**kw:None if side=='buy' else object()
    local.bt_trades_open_pp={'BNB':[trade]}
    calls=[]
    stub=types.SimpleNamespace(_position_stacking=False,_can_short=True,wallets=types.SimpleNamespace(update=lambda:None),
        manage_open_orders=lambda *a:False,trade_slot_available=lambda *a:True,
        _enter_trade=lambda *a:calls.append('entry_attempt'),_try_close_open_order=lambda *a:False,
        _check_trade_exit=lambda *a:None,_process_exit_order=lambda *a:local.bt_trades_open_pp['BNB'].clear())
    stub.backtest_loop=types.MethodType(bt_ns['backtest_loop'],stub)
    bt_ns['route'](stub,[datetime(2020,1,1,tzinfo=timezone.utc)],'BNB',datetime(2020,1,1,tzinfo=timezone.utc),desired,False)
    record('same_bar_existing_flow_'+desired,len(calls),expected)

contract=json.loads((B/'cashflow-contract.json').read_bytes())['native_cashflow_evidence_contract']
cash_rows=[]
for index,(pair,amount,short) in enumerate([('BNB/USDT:USDT',1,False),('BTC/USDT:USDT',.5,True),('ETH/USDT:USDT',.5,True)]):
    trade={'pair':pair,'is_open':False,'is_short':short,'amount':str(amount),'open_rate':'100','close_rate':'110','leverage':'1',
           'stake_amount':str(amount*100),'open_timestamp':0,'close_timestamp':3600000,'fee_open':'.0005','fee_close':'.0005',
           'funding_fees':'0','profit_abs':str((-1 if short else 1)*amount*10-amount*210*.0005),
           'orders':[{'ft_is_entry':True,'ft_order_side':'sell' if short else 'buy','amount':str(amount),'safe_price':'100','order_filled_timestamp':0},
                     {'ft_is_entry':False,'ft_order_side':'buy' if short else 'sell','amount':str(amount),'safe_price':'110','order_filled_timestamp':3600000}]}
    trade['fee_open']=trade['fee_close']='0.0005'
    row,_,_=cashflow._trade(trade,index,contract)
    cash_rows.append(row)
record('actual_notional_fee_sizing',[r['fee_close'] for r in cash_rows],['0.055','0.0275','0.0275'])
record('synthetic_cashflow_reconciliation',[r['native_reconciliation_ok'] for r in cash_rows],[True]*3)
(I/'synthetic-cashflow-rows.json').write_text(json.dumps(cash_rows,indent=2))
report={'role':'Builder challenger, not Hermes formal Acceptor','scope':'isolated schema, serialization, Worker boundary and engine-control-flow units only',
        'cases':results,'passed':len(results),'engine_runs':0,'economic_tasks':0,'model_calls':0,'network_calls_in_test_process':0,
        'guard':'audit hook rejects network/subprocess/system and writes outside successor',
        'test_limit':'Positive process boundary uses deterministic input/config/metadata stubs; no claim of live artifact or native run acceptance.',
        'source_worker_sha256':hashlib.sha256((S/worker_relative).read_bytes()).hexdigest()}
(B/'preparation-test-results-v112.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'passed':len(results),'engine_runs':0,'economic_tasks':0,'case_ids':[r['id'] for r in results]},indent=2))
