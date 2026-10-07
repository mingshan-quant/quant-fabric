"""One unaccepted mechanism candidate through original deterministic consumers.

No admission, model, Worker, migration resolve, Freqtrade execution or PnL.
Only generated dataframe methods execute on the original exposed 48+48 rows.
"""
import ast
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types

HERE = Path(__file__).resolve().parent
BASE = Path('/workspace/source24-pr4-offline')
P = 'candidates/g1g2/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/transport-initial-r12'
INPUT = BASE / P / 'offline-loader-20261003'
PINS = {
 'request001/request.json': '45142891ad6e5064e51749d1ce1b6f8157c914521c93e96990dd02787cae0aba',
 'policy.json': 'cd29b64e4d4f4a1831650bc809f5407481ae3dfc70c61ef1e37a1600ee43821c',
 'throttle12.identity-r1.task.json': '96a119fd3c6220fd7e3962782ebf5d59510464a8603ce8a1325a84b4821220ff',
 'qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.json': 'bb1dc25042422a169d36f1b15268e5a0fbb200785a97350e0ceb1765e1c647d0',
}

def sha(raw): return hashlib.sha256(raw).hexdigest()

def emit(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n')

def fixed(path, pin):
    raw = path.read_bytes()
    if sha(raw) != pin: raise ValueError('candidate_input_pin:' + str(path))
    return raw

def module(path, pin, name):
    raw = fixed(path, pin)
    m = types.ModuleType(name); m.__file__ = str(path)
    sys.modules[name] = m
    exec(compile(raw, str(path), 'exec'), m.__dict__)
    return m

def candidate():
    # Frozen before sample signal counting; no grid search or optimized threshold.
    def raw(name, kind, column, transforms=()):
        return dict(name=name, source=dict(kind=kind, column=column, lag_buckets=1), transforms=list(transforms))
    def derived(name, source, transforms):
        return dict(name=name, source=dict(kind='feature', feature=source), transforms=transforms)
    def pred(name, op): return dict(op=op, feature=name, value=0)
    def fresh(args): return dict(op='fresh_true', arg=dict(op='all', args=args))
    return dict(schema_version='deterministic_hypothesis_dsl_v3', research_only=True,
        live_forbidden=True, deploy_forbidden=True, dry_run_forbidden=True,
        timeframe='1h', startup_candle_count=240, can_short=True,
        features=[raw('futures_lag1', 'candle', 'close'), raw('mark_lag1', 'informative', 'mark_close'),
            derived('basis_value', 'futures_lag1', [dict(op='divide', feature='mark_lag1', zero_denominator_policy='propagate_missing_no_fill'), dict(op='subtract', value=1)]),
            derived('basis_compression', 'basis_value', [dict(op='difference', periods=1)]),
            derived('futures_direction', 'futures_lag1', [dict(op='pct_change', periods=1)])],
        runtime_inputs=dict(data_quality=dict(schema_version='feature_sidecar_data_quality_v2',
            missing_value_policy='propagate_missing_no_fill', sidecar_payload_schema='quant_fabric_feature_sidecar_v2'),
            informative_columns=['mark_close'], sidecar_fields=[],
            informative_pairs=[dict(pair='BTC/USDT:USDT', timeframe='1h', candle_type='mark', fmt='mark_{column}', method_name='populate_informative_0')]),
        signals=dict(enter_long=fresh([pred('basis_value','lt'), pred('basis_compression','gt'), pred('futures_direction','gt')]),
            enter_short=fresh([pred('basis_value','gt'), pred('basis_compression','lt'), pred('futures_direction','lt')]),
            exit_long=dict(op='any', args=[pred('basis_value','gte'), pred('futures_direction','lt')]),
            exit_short=dict(op='any', args=[pred('basis_value','lte'), pred('futures_direction','gt')])),
        risk=dict(stoploss=-0.05, minimal_roi={'0':0.05}))

def generated_methods(source, contract):
    # Exact original rendered bodies; never import Freqtrade or sidecar I/O.
    tree = ast.parse(source)
    original = next(n for n in tree.body if isinstance(n, ast.ClassDef))
    names = {'_source_series','_transform','_condition','populate_indicators','populate_entry_trend','populate_exit_trend'}
    methods = [copy.deepcopy(n) for n in original.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in methods} == names
    proof = sha(ast.dump(ast.Module(body=methods,type_ignores=[]), include_attributes=False).encode())
    for n in methods:
        n.decorator_list=[];n.returns=None
        for arg in n.args.args:arg.annotation=None
    cls = ast.ClassDef(name='RenderedDataframeMethods', bases=[], keywords=[], body=methods, decorator_list=[])
    import numpy as np
    import pandas as pd
    ns={'np':np,'pd':pd}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])), '<original-rendered-dataframe-methods>', 'exec'), ns)
    obj=ns['RenderedDataframeMethods']();obj.DSL_CONTRACT=contract
    return obj,proof

def evaluate(obj, frame):
    out=obj.populate_indicators(frame.copy(deep=True),{})
    out=obj.populate_entry_trend(out,{})
    return obj.populate_exit_trend(out,{})

def main():
    records=[]
    def read(name, folder):
        p=INPUT/folder/name;raw=fixed(p,PINS[name]);records.append(dict(path=str(p.relative_to(BASE)),sha256=sha(raw),size_bytes=len(raw)))
        return json.loads(raw)
    request=read('request001/request.json','source60-supplement')
    policy=read('policy.json','source60-supplement')
    task=read('throttle12.identity-r1.task.json','frozen-inputs')
    manifest=read('qf_research_artifact_economic-loop-btc-turnover-20260919-throttle12_v1.json','frozen-inputs')
    assert sha(task['params']['strategy_file_content'].encode())==task['params']['strategy_file_sha256']
    helper=module(Path('/workspace/material-semantic-preflight-r2-20261006/preflight_material.py'), '8fd0fb8ea32c9f4b78330b153fc7d46ccc106e29cfb1e58e8cff276734ad8557','_fixed_original_closure')
    source_map=json.loads(Path('/workspace/material-semantic-preflight-r1-20261006/local-source-map.json').read_text())
    feasibility=module(Path('/workspace/quant-fabric/runtime/hub/research_proposal_feasibility.py'), '615c6256415870839f35a421892de85b32b6bbb0362b4e8a1f72a29b0f471c0f','_original_feasibility')
    c=candidate();emit(HERE/'execution-contract.json',c)
    with helper.pure_closure(source_map) as (loaded,receipts,_):
        dsl=loaded['deterministic_hypothesis_dsl'];interface=loaded['research_proposal_interface']
        validated=interface.strict_validate(c,dsl,task['params'],manifest,policy['risk_limits'])
        base=loaded['research_development_supply_contract'];p=Path(source_map['research_development_supply_contract.py'])
        contract_tools,closure=helper.selected_module('_actual_feature_scope',p,p.read_bytes(),
            {'validate_proposal_feature_scope','semantic_dsl','typed_dsl_guidance_v2'}, {**base.__dict__,'copy':copy})
        contract_tools.validate_proposal_feature_scope(validated,request['context']['material_projection']['feature_scope'])
        proof=feasibility.reject_provably_impossible_entries(validated)
        source=dsl.render_strategy_source('QFBasisCompressionConfirmationR1',validated)
        (HERE/'rendered-strategy.py').write_text(source)
        strategy,ast_pin=generated_methods(source,validated)
        import pandas as pd
        import numpy as np
        proj=request['context']['material_projection'];o=proj['ohlcv'];f=proj['feature_materials'][0]
        assert len(o['rows'])==len(f['rows'])==48
        assert [r[0] for r in o['rows']]==[r[0] for r in f['rows']]
        frame=pd.DataFrame(o['rows'],columns=o['columns']);frame['mark_close']=[r[1] for r in f['rows']]
        frame['date']=pd.to_datetime(frame['timestamp_ms'],unit='ms',utc=True)
        result=evaluate(strategy,frame)
        counts={k:int(result[k].sum()) for k in ('enter_long','enter_short','exit_long','exit_short')}
        diagnostics=[]
        unused=copy.deepcopy(c);unused['features'].append(dict(name='unused_mean',source=dict(kind='feature',feature='basis_value'),transforms=[dict(op='rolling_mean',window=2,min_periods=2,baseline_lag=1)]))
        try:interface.strict_validate(unused,dsl,task['params'],manifest,policy['risk_limits'])
        except ValueError as e:
            assert str(e)=='proposal_interface:declared_features_not_executed:unused_mean'
            diagnostics.append(dict(case='declared_unused_feature',status='PASS_REJECTED',reason=str(e)))
        else:raise AssertionError('unused feature accepted')
        impossible=copy.deepcopy(validated)
        impossible['features'].append(dict(name='nonnegative_std',source=dict(kind='feature',feature='basis_value'),transforms=[dict(op='rolling_std',window=2,min_periods=2,baseline_lag=1)]))
        for key in ('enter_long','enter_short'):impossible['signals'][key]=dict(op='lt',feature='nonnegative_std',value=0)
        impossible=dsl.validate_execution_contract(impossible)
        try:feasibility.reject_provably_impossible_entries(impossible)
        except feasibility.ImpossibleEntries as e:diagnostics.append(dict(case='std_less_than_zero',status='PASS_REJECTED',proof=e.proof))
        else:raise AssertionError('provably impossible entry accepted')
        altered=frame.copy(deep=True);altered.loc[25:,'close']*=2;altered.loc[25:,'mark_close']*=3
        changed=evaluate(strategy,altered)
        for key in [x['name'] for x in c['features']]+list(counts):
            pd.testing.assert_series_equal(result[key].iloc[:26],changed[key].iloc[:26])
        diagnostics.append(dict(case='future_and_current_close_causality',status='PASS',unchanged_through_index=25,source_change_starts_index=25))
        missing=frame.copy(deep=True);missing.loc[10,'mark_close']=np.nan
        zero=frame.copy(deep=True);zero.loc[10,'mark_close']=0
        for name,changed_frame in [('missing_mark',missing),('zero_mark_denominator',zero)]:
            out=evaluate(strategy,changed_frame)
            assert pd.isna(out.loc[11,'basis_value']) and pd.isna(out.loc[11,'basis_compression'])
            assert out.loc[11,'enter_long']==out.loc[11,'enter_short']==0
            diagnostics.append(dict(case=name,status='PASS_NO_FILL_NO_ENTRY',affected_index=11))
        emit(HERE/'consumption-result.json',dict(status='ORIGINAL_DETERMINISTIC_CONSUMPTION_LIMITED',
            input_records=records,source_functions=receipts,feature_scope_closure=closure,feasibility=proof,
            source_sha256=sha(source.encode()),rendered_methods_ast_sha256=ast_pin,
            execution_semantic_sha256=base.digest(contract_tools.semantic_dsl(validated)),
            calls=['research_proposal_interface.strict_validate','research_development_materializer._validate_dsl','research_development_supply_contract.validate_proposal_feature_scope','research_proposal_feasibility.reject_provably_impossible_entries','deterministic_hypothesis_dsl.render_strategy_source'],
            declared_feature_finite_rows={x['name']:int(np.isfinite(result[x['name']]).sum()) for x in c['features']},
            raw_predicate_events=counts,first_raw_trigger_ms={k:None if not result[k].any() else int(result.loc[result[k]>0,'timestamp_ms'].iloc[0]) for k in ('enter_long','enter_short')},
            rows_ohlcv=48,rows_mark=48,rows_lost=0,full_history_9984_consumed=False,
            dataframe_merge_scope='Exact timestamp alignment from original projection; live Freqtrade informative merge NOT_TESTED',
            formal_startup_count=240,formal_startup_eligible_rows_in_preview=0,
            sample_class='DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS',new_independent_information=False,
            worker_backtest=False,pnl=None,provider_worker_calls=0,original001_unchanged=True,
            counterexamples=diagnostics,financial_admission='HELD',runtime_acceptance=False))
        rows=[]
        for i,row in result.iterrows():
            rows.append(dict(timestamp_ms=int(row.timestamp_ms),features={x['name']:None if not np.isfinite(row[x['name']]) else float(row[x['name']]) for x in c['features']},signals={k:int(row[k]) for k in counts}))
        emit(HERE/'preview-execution.json',rows)
    print(json.dumps({'status':'PASS_LIMITED','raw_events':counts,'counterexamples':len(diagnostics),'formal_eligible_rows':0}))

if __name__=='__main__':main()
