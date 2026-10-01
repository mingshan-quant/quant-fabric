"""Independent negative mutations over pinned, synthetic development inputs."""
import base64
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SNAP=HERE/'snapshot'
sys.dont_write_bytecode=True
os.environ['QF_ROOT']=str(HERE/'sandbox')
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    mod=importlib.util.module_from_spec(spec);sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
builder=load('synthetic_fixture_only',SNAP/'tests/test_original_export_consumer.py')
s=builder.subject;c=builder.custody
# Exercise the actual development interpretation branch, which the base fixture
# leaves out. This changes only this process's synthetic parameter factory.
base_params=builder.fixture.legacy.params
builder.fixture.legacy.params=lambda *a,**k:dict(base_params(*a,**k),research_only=True,candidate_stage='development')
RESULTS=[]
def run(name,fn,expect='return'):
    try: detail=fn();actual='return'
    except (ValueError,KeyError,TypeError) as exc:actual='reject';detail=type(exc).__name__+': '+str(exc)
    except Exception as exc:actual='harness_error';detail=type(exc).__name__+': '+str(exc)
    row=dict(name=name,expected=expect,actual=actual,met=actual==expect,detail=detail)
    RESULTS.append(row);(HERE/'results.json').write_text(json.dumps(RESULTS,indent=2)+'\n');print(json.dumps(row),flush=True)
def fixture():
    f=builder.Consumer();f.setUp();return f
f=fixture()
# Persist only these synthetic inputs; they contain no market or original outcome.
(HERE/'synthetic_document.json').write_text(json.dumps(f.document,indent=2)+'\n')
(HERE/'synthetic_request.json').write_text(json.dumps(f.request,indent=2)+'\n')
(HERE/'synthetic_archive.zip').write_bytes(f.archive)
def replay(mutate=lambda d,r:None):
    d,r=copy.deepcopy(f.document),copy.deepcopy(f.request);mutate(d,r)
    with patch('socket.socket',side_effect=AssertionError('NO_NETWORK')),patch('subprocess.Popen',side_effect=AssertionError('NO_ENGINE')):
        cash=s.recompute_original(d,f.archive,r)
    return {'status':cash['status'],'native':cash['totals']['native_profit_abs'],'fees':cash['totals']['fees'],'funding':cash['totals']['funding_pnl']}
def positive():
    out=replay();assert out==dict(status='VALID',native='22.79',fees='0.21',funding='3'),out;return out
run('independent_literal_long_cashflow',positive)
for name,mutate in [('missing_schema',lambda d,r:d.pop('schema_version')),('unknown_schema',lambda d,r:d.update(schema_version='unsupported_future')),('partial_result_status',lambda d,r:d.update(result_status='partial')),('contradictory_maintenance_claim',lambda d,r:d['recovery_maintenance_claim'].update(task_id=c.ORIGINAL_TASK,claim_id=c.OLD_CLAIM,worker_generation='old-104')),('missing_maintenance_claim',lambda d,r:d.pop('recovery_maintenance_claim')),('missing_engine_flag',lambda d,r:d.pop('engine_started')),('changed_cashflow_fee',lambda d,r:d['structured_backtest_result']['trade_cashflow_evidence']['totals'].update(fees='0'))]:
    run('pure_'+name,lambda mutate=mutate:replay(mutate),'reject')
def strict_duplicate():
    d,r=f.changed_source('local_task_error',lambda v: ('{"task_id":"wrong",'+json.dumps(v)[1:]).encode())
    return s.recompute_original(d,f.archive,r)
run('strict_audit_duplicate_rehashed',strict_duplicate,'reject')
def strict_nonfinite():
    d,r=f.changed_source('local_task_error',lambda v:dict(v,unused=float('nan')))
    return s.recompute_original(d,f.archive,r)
run('strict_audit_nonfinite_rehashed',strict_nonfinite,'reject')
def extra_strategy():
    native=copy.deepcopy(f.f.native_data);native['strategy']['Extra']=copy.deepcopy(native['strategy']['Control'])
    d,a,r=f.replace_archive_member(f.f.export.stem+'.json',json.dumps(native).encode())
    return s.recompute_original(d,a,r)
run('native_strategy_set_rehashed',extra_strategy,'reject')
def extra_metadata():
    d,r=f.changed_source('export_metadata',lambda v:dict(v,Extra=v['Control']))
    return s.recompute_original(d,f.archive,r)
run('metadata_strategy_set_rehashed',extra_metadata,'reject')
def null_run_id():
    d,r=f.changed_source('export_metadata',lambda v:dict(v,Control=dict(v['Control'],run_id=None)))
    d['original_execution_audit']['native_run_id']=None
    return s.recompute_original(d,f.archive,r)['status']
run('null_native_run_id_paired_equality',null_run_id,'reject')

PROGRAM={'program_id':'carry-cashflow-development-20260909-v6'}
def db_mutate(connection,predicate,change):
    for rowid,path,raw,seq in connection.execute('SELECT rowid,ledger_path,payload_json,commit_seq FROM outbox').fetchall():
        value=json.loads(raw)
        if predicate(path,value,seq):
            change(value)
            connection.execute('UPDATE outbox SET payload_json=? WHERE rowid=?',(json.dumps(value),rowid))
    connection.commit()
def received_mutation(f,hub,connection,change):
    path=hub/'03_evidence/inbox/recovery.json'
    value=json.loads(path.read_bytes());change(value);raw=json.dumps(value).encode();path.write_bytes(raw)
    db_mutate(connection,lambda p,v,q:v.get('evidence_type')==c.TYPE,lambda v:v.update(content_sha256=s.sha(raw)))
def integration(change=lambda f,h,cn,t,ix:None):
    ff=fixture()
    try:
        hub,cn,t,ix=ff.canonical_fixture()
        change(ff,hub,cn,t,ix)
        before=cn.execute('SELECT * FROM outbox').fetchall()
        with patch('socket.socket',side_effect=AssertionError('NO_NETWORK')),patch('subprocess.Popen',side_effect=AssertionError('NO_ENGINE')):
            result=s.recovered_outcome(PROGRAM,hub)
        assert before==cn.execute('SELECT * FROM outbox').fetchall()
        if result is None:return None
        cash,ref=result
        return dict(cashflow_status=cash['status'],native=cash['totals']['native_profit_abs'],percentage=ref['development_interpretation'].get('percentage'),interpreted_cashflow=ref['development_interpretation'].get('cashflow'),source_evidence_id=ref['evidence_id'],archive_evidence_id=ref['archive_evidence_id'],hub_arithmetic_recomputed=ref['hub_arithmetic_recomputed'],formal_acceptance=ref['formal_acceptance'])
    finally:ff.doCleanups()
run('canonical_authenticated_positive',integration)
run('unbound_structured_percentage',lambda:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d['structured_backtest_result']['native_profit_fields'].update(profit_total_pct='999999'))),'reject')
run('unbound_structured_trade_count',lambda:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d['structured_backtest_result'].update(total_trades=999))),'reject')
run('unbound_body_claim',lambda:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d['recovery_maintenance_claim'].update(task_id=c.ORIGINAL_TASK,claim_id=c.OLD_CLAIM,worker_generation='old-104'))),'reject')
for kind in (c.TYPE,'freqtrade_original_export_archive'):
    for field in ('evidence_id','node_id'):
        run('attestation_'+kind+'_'+field+'_contradiction',lambda kind=kind,field=field:integration(lambda f,h,cn,t,ix:db_mutate(cn,lambda p,v,q:v.get('evidence_type')==kind,lambda v:v['producer_attestation']['lineage'].update({field:'CONTRADICTORY'}))),'reject')
run('full_missing_schema',lambda:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d.pop('schema_version'))),'reject')
run('full_partial_status',lambda:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d.update(result_status='partial'))),'reject')
run('archive_old_claim',lambda:integration(lambda f,h,cn,t,ix:db_mutate(cn,lambda p,v,q:v.get('evidence_type')=='freqtrade_original_export_archive',lambda v:v['producer_attestation']['lineage'].update(claim_id=c.OLD_CLAIM))),'reject')
run('archive_runtime_mismatch',lambda:integration(lambda f,h,cn,t,ix:db_mutate(cn,lambda p,v,q:v.get('evidence_type')=='freqtrade_original_export_archive',lambda v:v['producer_attestation']['runtime_identity'].update(runtime_instance_id='other-runtime'))),'reject')
def late_claim(f,h,cn,t,ix):
    cn.execute("UPDATE outbox SET commit_seq=2800 WHERE ledger_path LIKE '%tasks.jsonl' AND commit_seq=2700")
    cn.commit()
run('physical_claim_after_receipts_payload_seq_still2700',lambda:integration(late_claim),'reject')
def failed_task(f,h,cn,t,ix):
    db_mutate(cn,lambda p,v,q:q==2700,lambda v:v.update(status='failed'))
run('observation_failed_task_with_authenticated_export',lambda:integration(failed_task))
def failed_first(f,h,cn,t,ix):
    path=h/'03_evidence/inbox/earlier-failed.json';doc=copy.deepcopy(f.document);doc.update(status_ok=False,result_status='failed')
    raw=json.dumps(doc).encode();path.write_bytes(raw)
    index=copy.deepcopy(next(v for v in ix if v['evidence_type']==c.TYPE));index.update(stored_as=path.name,content_sha256=s.sha(raw),evidence_id='earlier-failed')
    index['producer_attestation'].update(attestation_status='UNVERIFIED')
    cn.execute('INSERT INTO outbox VALUES(?,?,?,0)',(str(h/'14_ledgers/evidence_index.jsonl'),json.dumps(index),2701));cn.commit()
run('observation_invalid_earlier_document_poison_later_valid',lambda:integration(failed_first),'reject')
def wrong_bytes(f,h,cn,t,ix):(h/'03_evidence/inbox/original.zip').write_bytes(b'altered')
run('archive_bytes_mismatch',lambda:integration(wrong_bytes),'reject')
for key,value in [('independent_acceptance',True),('oos_promotion_eligible',True)]:
    run('observation_authority_flag_'+key,lambda key=key,value=value:integration(lambda f,h,cn,t,ix:received_mutation(f,h,cn,lambda d:d.update({key:value}))))
def wrong_task_body(f,h,cn,t,ix):
    received_mutation(f,h,cn,lambda d:d.update(task_id=c.ORIGINAL_TASK))
run('body_task_id_mismatch',lambda:integration(wrong_task_body),'reject')
def request_repin_old_custody(f,h,cn,t,ix):
    params=copy.deepcopy(t['params']);params['original_custody']['runtime_instance_id']='SYNTHETIC-105-PRESENTED-AS-OLD'
    db_mutate(cn,lambda p,v,q:q==2700,lambda v:v.update(params=params))
    received_mutation(f,h,cn,lambda d:d.update(original_custody=params['original_custody'],recovery_request_sha256=c.digest(params)))
run('observation_canonical_request_old_runtime_self_repin',lambda:integration(request_repin_old_custody))
f.doCleanups()
print('TOTAL',len(RESULTS),'UNEXPECTED',sum(not x['met'] for x in RESULTS))
