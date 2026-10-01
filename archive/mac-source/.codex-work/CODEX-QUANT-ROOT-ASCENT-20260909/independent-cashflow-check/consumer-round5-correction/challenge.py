"""Exactly four unchanged max falsifiers and three positive controls."""
import ast
import base64
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;SNAP=HERE/'snapshot'
sys.dont_write_bytecode=True;os.environ['QF_ROOT']=str(HERE/'sandbox')
sys.path[:0]=[str(SNAP/'worker-v106'),str(SNAP/'candidate')]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
builder=load('correction_fixture_only',SNAP/'tests/test_original_export_consumer.py')
s=builder.subject;c=builder.custody
base_params=builder.fixture.legacy.params
builder.fixture.legacy.params=lambda *a,**k:dict(base_params(*a,**k),research_only=True,candidate_stage='development')
PROGRAM={'program_id':'carry-cashflow-development-20260909-v6'};RESULTS=[]
def run(name,fn,expect='return'):
    try:detail=fn();actual='return'
    except (ValueError,TypeError,KeyError) as exc:actual='reject';detail=type(exc).__name__+': '+str(exc)
    except Exception as exc:actual='harness_error';detail=type(exc).__name__+': '+str(exc)
    row=dict(name=name,expected=expect,actual=actual,met=actual==expect,detail=detail)
    RESULTS.append(row);print(json.dumps(row),flush=True)
for source,keep in [('consumer-round3',{'fixture','db_mutate','received_mutation'}),('consumer-round5',{'replay','native_change','full','stake100','impossible_max_full'})]:
    tree=ast.parse((HERE.parent/source/'challenge.py').read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep]
    assert len(nodes)==len(keep)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'unchanged-'+source+'-helpers','exec'),globals())
f=fixture()
try:
    for label,value in [('above_setting',2),('fractional',.5),('negative',-1)]:
        run('finite_but_impossible_native_max_'+label,lambda value=value:replay(*native_change('max_open_trades',value,True)),'reject')
    run('full_impossible_native_max_above_setting',lambda:full(impossible_max_full),'reject')
    run('full_exact106_positive_1_1',full)
    def capped7():
        d,a,r=native_change('max_open_trades_setting',7,True)
        r['original_params']['max_open_trades']=7
        r['original_params_sha256']=c.digest(r['original_params'])
        d['original_params_sha256']=r['original_params_sha256'];d['recovery_request_sha256']=c.digest(r)
        parsed=builder.fixture.cf.load_export_bytes(a,True)
        d['structured_backtest_result']['trade_cashflow_evidence']=builder.fixture.cf.build_cashflow_evidence(parsed,'Control',r['original_params'])
        result=replay(d,a,r)
        assert result['cashflow_status']=='VALID'
        return dict(result,configured_max=7,actual_max=1,distinct_requested_pairs=1)
    run('configured7_capped1_positive',capped7)
    run('requested100_native100_actual_notional_fee_unchanged',stake100)
finally:f.doCleanups()
(HERE/'results.json').write_text(json.dumps(RESULTS,indent=2)+'\n')
assert len(RESULTS)==7 and all(r['met'] for r in RESULTS),RESULTS
print('EXACT_SEVEN_EXPECTATIONS_MET')
