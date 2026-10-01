"""Affected scalar/resolved-settings and exact106 identity challenge only."""
import ast
import base64
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import zipfile

HERE=Path(__file__).resolve().parent;SNAP=HERE/'snapshot'
sys.dont_write_bytecode=True
os.environ['QF_ROOT']=str(HERE/'sandbox')
sys.path[:0]=[str(SNAP/'worker-v106'),str(SNAP/'candidate')]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
builder=load('round5_fixture_only',SNAP/'tests/test_original_export_consumer.py')
s=builder.subject;c=builder.custody
base_params=builder.fixture.legacy.params
builder.fixture.legacy.params=lambda *a,**k:dict(base_params(*a,**k),research_only=True,candidate_stage='development')
PROGRAM={'program_id':'carry-cashflow-development-20260909-v6'};RESULTS=[]
def run(name,fn,expect='return'):
    try:detail=fn();actual='return'
    except (ValueError,TypeError,KeyError) as exc:actual='reject';detail=type(exc).__name__+': '+str(exc)
    except Exception as exc:actual='harness_error';detail=type(exc).__name__+': '+str(exc)
    row=dict(name=name,expected=expect,actual=actual,met=actual==expect,detail=detail)
    RESULTS.append(row);(HERE/'results.json').write_text(json.dumps(RESULTS,indent=2)+'\n')
    print(json.dumps(row),flush=True)
tree=ast.parse((HERE.parent/'consumer-round3/challenge.py').read_text())
keep={'fixture','db_mutate','received_mutation'}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],type_ignores=[]),'unchanged-private-round3-helpers','exec'),globals())
f=fixture()
receipt=json.loads((SNAP/'worker-v106/CAS_RECEIPT.json').read_bytes())
assert builder.fixture.worker.__file__==str(SNAP/'worker-v106/local_worker_client.py')
assert s.build_cashflow_evidence.__module__=='qf_research_cashflow'
assert hashlib.sha256(Path(sys.modules['qf_research_cashflow'].__file__).read_bytes()).hexdigest()=='9b33a43e351e6c1674eb9da58e8cf50de32d496cd8d0ad47d1a3d2e17251bd6e'

def replay(document=None,archive=None,request=None):
    with patch('socket.socket',side_effect=AssertionError('NO_NETWORK')),patch('subprocess.Popen',side_effect=AssertionError('NO_ENGINE')):
        cash=s.recompute_original(document or f.document,archive or f.archive,request or f.request)
    return dict(cashflow_status=cash['status'],native=cash['totals']['native_profit_abs'],fees=cash['totals']['fees'],funding=cash['totals']['funding_pnl'])
def positive():
    out=replay();assert out==dict(cashflow_status='VALID',native='22.79',fees='0.21',funding='3')
    audit=f.document['original_execution_audit'];settings=audit['native_execution_settings']
    config=json.loads(base64.b64decode(audit['source_bodies_base64']['native_config']))
    assert config['stake_amount']==0 and config['max_open_trades']==0 and 'fee' not in config
    assert settings['stake_amount']=='40' and settings['max_open_trades_setting']=='1'
    assert settings['starting_balance']=='10000' and settings['requested_initial_balance']=='1000'
    assert settings['starting_balance_matches_requested'] is False
    return dict(out,precli_stake=0,native_stake=40,actual_balance=10000,requested_balance=1000,balance_match=False,worker_source=receipt['source_sha256'])
run('actual106_precli_resolved_positive',positive)
for label,value in [('corrupt','999999'),('none',None),('bool',True),('nanstr','NaN'),('inf',float('inf')),('huge','1e25'),('equivalent_string','22.790')]:
    def scalar(value=value):
        d=copy.deepcopy(f.document);d['structured_backtest_result']['profit_total_abs']=value;return replay(d)
    run('scalar_'+label,scalar,'return' if label=='equivalent_string' else 'reject')
def missing_scalar():
    d=copy.deepcopy(f.document);d['structured_backtest_result'].pop('profit_total_abs');return replay(d)
run('scalar_missing',missing_scalar,'reject')

native_base=builder.fixture.cf.load_export_bytes(f.archive,True)['strategy']['Control']
def resolved(key,value):
    native=copy.deepcopy(native_base);native[key]=value
    return s.resolved_execution_settings(native,f.request['original_params'])
for key in ('stake_amount','max_open_trades_setting','max_open_trades','starting_balance'):
    for label,value in [('nan','NaN'),('inf','Infinity'),('none',None),('bool',True),('huge','1e25')]:
        run('finite_'+key+'_'+label,lambda key=key,value=value:resolved(key,value),'reject')
for key,value in [('stake_amount',41),('max_open_trades_setting',2),('trading_mode','spot'),('stake_currency','BTC')]:
    run('resolved_semantic_mismatch_'+key,lambda key=key,value=value:resolved(key,value),'reject')

def native_change(key,value,rebind_settings=False,change_ratio=False):
    native=copy.deepcopy(f.f.native_data);native['strategy']['Control'][key]=value
    if change_ratio:
        native['strategy']['Control'].update(profit_total=.004558,profit_total_pct=.4558)
    d,a,r=f.replace_archive_member(f.f.export.stem+'.json',json.dumps(native).encode())
    if rebind_settings:
        settings=d['original_execution_audit']['native_execution_settings']
        settings[key]=str(value)
        if key=='starting_balance':settings['starting_balance_matches_requested']=value==1000
        # The canonical cashflow envelope includes an export hash. Refresh that
        # envelope as an honest producer would; assert economic totals unchanged.
        parsed_export=builder.fixture.cf.load_export_bytes(a,True)
        cash=builder.fixture.cf.build_cashflow_evidence(parsed_export,'Control',r['original_params'])
        assert cash['totals']==f.document['structured_backtest_result']['trade_cashflow_evidence']['totals']
        d['structured_backtest_result']['trade_cashflow_evidence']=cash
    if change_ratio:
        parsed=builder.fixture.cf.load_export_bytes(a,True)['strategy']['Control']
        d['structured_backtest_result']['native_profit_fields']=builder.fixture.cf.native_profit_fields_for_json(parsed)
    return d,a,r
for key in ('max_open_trades','starting_balance'):
    run('archive_nonfinite_'+key,lambda key=key:replay(*native_change(key,'NaN')),'reject')
def audit_falsified_balance():
    d=copy.deepcopy(f.document);d['original_execution_audit']['native_execution_settings']['starting_balance']='1000'
    return replay(d)
run('audit_balance_rewrite_rejected',audit_falsified_balance,'reject')
def missing_scope():
    d=copy.deepcopy(f.document);d['original_execution_audit'].pop('native_config_scope');return replay(d)
run('missing_precli_scope',missing_scope,'reject')
def wrong_fee():
    d,r=copy.deepcopy(f.document),copy.deepcopy(f.request);r['original_params']['fee']=.001
    r['original_params_sha256']=c.digest(r['original_params']);d['original_params_sha256']=r['original_params_sha256'];d['recovery_request_sha256']=c.digest(r)
    return replay(d,request=r)
run('task_fee_contract_mismatch',wrong_fee,'reject')

# Native max is min(configured max, pair count) in official2026.8. For setting1,
# actual2, negative or fractional values cannot be generated by that operation.
for label,value in [('above_setting',2),('fractional',.5),('negative',-1)]:
    run('finite_but_impossible_native_max_'+label,lambda value=value:replay(*native_change('max_open_trades',value,True)),'reject')
run('observation_rehashed_balance_without_ratio_recompute',lambda:replay(*native_change('starting_balance',5000,True)))
run('rehashed_balance_with_consistent_ratio',lambda:replay(*native_change('starting_balance',5000,True,True)))

def full(change=lambda ff,h,cn,t,ix:None):
    ff=fixture()
    try:
        hub,cn,t,ix=ff.canonical_fixture();change(ff,hub,cn,t,ix)
        before=cn.execute('SELECT * FROM outbox').fetchall()
        with patch('socket.socket',side_effect=AssertionError('NO_NETWORK')),patch('subprocess.Popen',side_effect=AssertionError('NO_ENGINE')):
            cash,ref=s.recovered_outcome(PROGRAM,hub)
        assert before==cn.execute('SELECT * FROM outbox').fetchall()
        return dict(cashflow_status=cash['status'],native=cash['totals']['native_profit_abs'],interpreted_cashflow=ref['development_interpretation']['cashflow']['status'],settings=ref['native_execution_settings'],formal_acceptance=ref['formal_acceptance'],new_economic_execution=ref['new_economic_execution'])
    finally:ff.doCleanups()
run('full_exact106_positive',full)
run('round4_scalar_full_retest',lambda:full(lambda ff,h,cn,t,ix:received_mutation(ff,h,cn,lambda d:d['structured_backtest_result'].update(profit_total_abs='999999'))),'reject')
for key,value in [('source_hash','0'*64),('package_hash','0'*64),('manifest_identity_hash','0'*64),('worker_version','1.1.23.105'),('runtime_instance_id','OLD-105')]:
    run('real106_identity_wrong_'+key,lambda key=key,value=value:full(lambda ff,h,cn,t,ix:db_mutate(cn,lambda p,v,q:p.endswith('/evidence_index.jsonl'),lambda v:v['producer_attestation']['runtime_identity'].update({key:value}))),'reject')
def true106_guard():
    gfmod=load('guard_setup_only',SNAP/'tests/test_original_custody.py');gf=gfmod.Custody()
    import tempfile
    (HERE/'sandbox').mkdir(exist_ok=True);tempfile.tempdir=str(HERE/'sandbox');gf.setUp()
    try:
        manifest=json.loads((SNAP/'worker-v106/local-worker-client_windows_v1_v106_manifest.json').read_bytes())
        (gf.root/'11_packages/local-worker-client_windows_v1_manifest.json').write_text(json.dumps(manifest))
        gf.task.update(require_worker_version='V1.1.23.106',recovery_worker_identity=dict(version='1.1.23.106',source_hash=receipt['source_sha256'],package_hash=receipt['package_sha256'],manifest_identity_hash=receipt['manifest_identity_sha256']))
        c.validate_recovery_task(gf.task,gf.root)
        return dict(source=receipt['source_sha256'],package=receipt['package_sha256'])
    finally:gf.doCleanups()
run('guard_exact_sealed106_manifest',true106_guard)
def precision_projection(corrupt=False):
    from decimal import Decimal
    exact='22.790000000000000000123'
    native_raw=json.dumps(f.f.native_data).replace('"profit_total_abs": 22.79','"profit_total_abs": '+exact).encode()
    assert exact.encode() in native_raw
    d,a,r=f.replace_archive_member(f.f.export.stem+'.json',native_raw)
    parsed=builder.fixture.cf.load_export_bytes(a,True);value=parsed['strategy']['Control']
    st=d['structured_backtest_result'];st['native_profit_fields']=builder.fixture.cf.native_profit_fields_for_json(value)
    st['profit_total_abs']=str(Decimal(exact)) if corrupt else float(Decimal(exact))
    st['trade_cashflow_evidence']=builder.fixture.cf.build_cashflow_evidence(parsed,'Control',r['original_params'])
    result=replay(d,a,r)
    assert st['native_profit_fields']['profit_total_abs']==exact
    return dict(result,lossless_native=exact,summary_projection=st['profit_total_abs'])
run('lossless_native_official_float_projection',precision_projection)
run('lossless_decimal_not_substitute_for_summary_float',lambda:precision_projection(True),'reject')
def stake100():
    d,a,r=native_change('stake_amount',100,True)
    r['original_params']['stake_amount']=100
    r['original_params_sha256']=c.digest(r['original_params'])
    d['original_params_sha256']=r['original_params_sha256'];d['recovery_request_sha256']=c.digest(r)
    parsed=builder.fixture.cf.load_export_bytes(a,True)
    d['structured_backtest_result']['trade_cashflow_evidence']=builder.fixture.cf.build_cashflow_evidence(parsed,'Control',r['original_params'])
    result=replay(d,a,r)
    assert result['fees']=='0.21' and result['native']=='22.79'
    return dict(result,precli_stake=0,requested_and_native_stake=100,actual_trade_stake=40)
run('requested100_native100_actual_notional_fee_unchanged',stake100)
def impossible_max_full(ff,h,cn,t,ix):
    native=copy.deepcopy(ff.f.native_data);native['strategy']['Control']['max_open_trades']=2
    d,a,r=ff.replace_archive_member(ff.f.export.stem+'.json',json.dumps(native).encode())
    d['original_execution_audit']['native_execution_settings']['max_open_trades']='2'
    parsed=builder.fixture.cf.load_export_bytes(a,True)
    d['structured_backtest_result']['trade_cashflow_evidence']=builder.fixture.cf.build_cashflow_evidence(parsed,'Control',r['original_params'])
    raw=json.dumps(d).encode();(h/'03_evidence/inbox/recovery.json').write_bytes(raw);(h/'03_evidence/inbox/original.zip').write_bytes(a)
    db_mutate(cn,lambda p,v,q:q==2700,lambda v:v.update(params=r))
    db_mutate(cn,lambda p,v,q:v.get('evidence_type')==c.TYPE,lambda v:v.update(content_sha256=s.sha(raw)))
    db_mutate(cn,lambda p,v,q:v.get('evidence_type')=='freqtrade_original_export_archive',lambda v:v.update(content_sha256=s.sha(a)))
run('full_impossible_native_max_above_setting',lambda:full(impossible_max_full),'reject')
f.doCleanups()
print('TOTAL',len(RESULTS),'UNEXPECTED',sum(not r['met'] for r in RESULTS))
