"""Affected-only independent synthetic challenge; all output is local evidence."""
import copy
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE/'snapshot/worker-v105'))
OUT = HERE/'sandbox'
OUT.mkdir(exist_ok=True)
os.environ['QF_ROOT'] = str(OUT)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode())
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod
pins = {}
for rel, expected in [('candidate/original_export_custody.py','d4ecb64d98c1ded589907bd57257f6ea2a12558aaa4bb46c21d7652e07fa84e3'),('candidate/safe_task_ingestion.py','39f7aa243b4ff45481b53223760eda874cc776c86d9e0079fccd7789a6c1f825'),('tests/test_original_custody.py',None)]:
    raw = (BASE/rel).read_bytes()
    assert expected is None or sha(raw) == expected, (rel, sha(raw))
    target = HERE/'snapshot/main-final'/rel
    if target.exists(): assert target.read_bytes() == raw
    else: write(target, raw)
    pins[rel] = sha(raw)
write(HERE/'MAIN_FINAL_PIN.json', pins)
g = load('original_export_custody', HERE/'snapshot/main-final/candidate/original_export_custody.py')
wmod = load('independent_r2s_worker', HERE/'snapshot/worker-v105/local_worker_client.py')
import qf_original_export_recovery as recovery
RESULTS = []
def probe(name, fn, expect='accepted'):
    try:
        detail = fn()
        actual = 'accepted'
    except (ValueError, recovery.RecoveryError) as exc:
        detail, actual = str(exc), 'rejected'
    except Exception as exc:
        detail, actual = type(exc).__name__+': '+str(exc), 'harness_error'
    row = dict(name=name, expected=expect, actual=actual, met_expectation=actual==expect, detail=detail)
    RESULTS.append(row)
    write(HERE/'results.json', RESULTS)
    print(json.dumps(row), flush=True)

# Independent received-evidence input. No trading or economic fields exist.
root = OUT/'hub'
tid = g.TASK_PREFIX+'inventory-001'
ident = dict(version='1.1.23.105',source_hash='4'*64,package_hash='5'*64,manifest_identity_hash='6'*64)
claim = dict(task_id=tid,task_type=g.TYPE,claim_id='synthetic-new-claim',worker_generation='synthetic-generation-105',_v8_commit_seq=2700,recovery_worker_identity=ident)
runtime = dict(ident,worker_version='V1.1.23.105',runtime_instance_id=claim['worker_generation'])
body = dict(task_id=tid,node_id='local-01',status_ok=True)
raw = json.dumps(body).encode()
write(root/'03_evidence/inbox/synthetic.json', raw)
index = dict(task_id=tid,node_id='local-01',stored_as='synthetic.json',content_sha256=sha(raw),evidence_type=g.TYPE,kernel_commit_seq=2701,producer_attestation=dict(attestation_status='VERIFIED',runtime_identity_match=True,authenticated_scope='node_bound',conflicts=[],lineage=dict(task_id=tid,claim_id=claim['claim_id']),runtime_identity=runtime))
def received(mutate=lambda c,i:None):
    c,i = copy.deepcopy(claim),copy.deepcopy(index)
    mutate(c,i)
    doc,_ = g.read_received(root,i,[('/synthetic/tasks.jsonl',c)],g.TYPE)
    assert doc == body
    return dict(claim_id=c.get('claim_id'),generation=c.get('worker_generation'))
probe('hub_valid_new_claim', received)
def missing(c,i):
    c.pop('claim_id');c.pop('worker_generation')
    i['producer_attestation']['lineage'].pop('claim_id')
    i['producer_attestation']['runtime_identity'].pop('runtime_instance_id')
probe('hub_missing_claim_and_generation',lambda:received(missing),'rejected')
def paired(c,i,key,value):
    c[key]=value
    if key=='claim_id': i['producer_attestation']['lineage'][key]=value
    else: i['producer_attestation']['runtime_identity']['runtime_instance_id']=value
for key in ('claim_id','worker_generation'):
    for label,value in [('null',None),('blank',''),('whitespace',' ')]:
        probe('hub_'+key+'_'+label,lambda key=key,value=value:received(lambda c,i:paired(c,i,key,value)),'rejected')
probe('hub_original_claim_rejected',lambda:received(lambda c,i:paired(c,i,'claim_id',g.OLD_CLAIM)),'rejected')
probe('hub_wrong_runtime_rejected',lambda:received(lambda c,i:i['producer_attestation']['runtime_identity'].update(runtime_instance_id='different')),'rejected')
probe('hub_wrong_bytes_rejected',lambda:received(lambda c,i:i.update(content_sha256='0'*64)),'rejected')
probe('hub_path_escape_rejected',lambda:received(lambda c,i:i.update(stored_as='../escape')),'rejected')
probe('hub_preclaim_receipt_rejected',lambda:received(lambda c,i:i.update(kernel_commit_seq=2699)),'rejected')

def worker_case(mutate=None, receipts=None):
    w = wmod.LocalWorker.__new__(wmod.LocalWorker)
    w.node_id='local-01'; w.config={'current_task':tid}
    w._runtime_instance_id='synthetic-generation-105'; w._runtime_source_hash='1eeb1bffc664e5af6b0c8a9db30eb61e56e9808f94268e1532b3ee6f874fae30'
    w.work_dir=OUT/'worker';w.evidence_dir=w.work_dir/'evidence';w.evidence_dir.mkdir(parents=True,exist_ok=True)
    w.logger=logging.getLogger('independent')
    params={'original_custody':dict(recovery.ORIGINAL,runtime_instance_id='synthetic-old-104')}
    task=dict(task_id=tid,task_type=g.TYPE,claim_id='synthetic-new-claim',lease_token='synthetic-not-a-secret',worker_generation=w._runtime_instance_id,params=params)
    w._current_claim_context={k:task[k] for k in ('task_id','claim_id','lease_token','worker_generation')}
    counts={'layout':0,'recover':0,'upload':0}
    def layout(_):counts['layout']+=1;return {'backtest_results_path':OUT/'unused'}
    w._freqtrade_layout=layout
    w._local_package_identity=lambda:ident
    w._extract_backtest_metrics=lambda *a,**k:{'trade_cashflow_evidence':{'status':'SYNTHETIC_NOT_ACCOUNTING_TEST'}}
    w._autonomy_fields=lambda *a,**k:{}
    queue=list(receipts or [{'status':'stored','evidence_id':'archive-new'},{'status':'stored','evidence_id':'json-new'}])
    def upload(*args):counts['upload']+=1;return queue.pop(0)
    w.upload_evidence=upload
    def recover(*args):
        counts['recover']+=1
        return dict(export_data={},original_export_raw=b'SYNTHETIC-NO-ECONOMIC-DATA',original_params=dict(pair='synthetic',timeframe='5m',timerange='synthetic'),strategy='Synthetic',original_export_sha256=sha(b'SYNTHETIC-NO-ECONOMIC-DATA'),original_export_basename='synthetic.zip',original_execution_audit=dict(freqtrade_version='2026.8',native_export_version='2026.8'))
    if mutate: mutate(w,task)
    with patch.object(recovery,'recover_original_export',recover),patch('socket.socket',side_effect=AssertionError('network forbidden')),patch('subprocess.Popen',side_effect=AssertionError('engine forbidden')):
        result=w._execute_freqtrade_original_export_recovery(task['task_id'],params,task=task)
    if mutate:
        assert result['status']=='failed' and counts=={'layout':0,'recover':0,'upload':0},(result,counts)
        return dict(status=result['status'],reason=result['details']['failure_reason'],calls=counts)
    assert 'lease_token' not in result['details']['recovery_maintenance_claim']
    return dict(status=result['status'],status_ok=result['details']['status_ok'],reason=result['details'].get('failure_reason'),calls=counts)
def both(w,t,key,value):t[key]=value;w._current_claim_context[key]=value
for name,mutate in [('old_task',lambda w,t:(both(w,t,'task_id',recovery.ORIGINAL['task_id']),w.config.update(current_task=recovery.ORIGINAL['task_id']))),('old_claim',lambda w,t:both(w,t,'claim_id',recovery.ORIGINAL['claim_id'])),('old_generation',lambda w,t:both(w,t,'worker_generation','synthetic-old-104')),('stale_generation',lambda w,t:both(w,t,'worker_generation','stale')),('blank_lease',lambda w,t:both(w,t,'lease_token',' ')),('missing_context',lambda w,t:setattr(w,'_current_claim_context',None)),('wrong_current_task',lambda w,t:w.config.update(current_task='other')),('context_claim_mismatch',lambda w,t:t.update(claim_id='other'))]:
    probe('worker_'+name,lambda mutate=mutate:worker_case(mutate))
stored={'status':'stored','evidence_id':'synthetic-new-receipt'}
duplicate={'status':'skipped_duplicate','evidence_id':'duplicate_local'}
probe('worker_valid_new_envelope_receipts',worker_case)
for name,receipts,reason in [('archive_duplicate',[duplicate,stored],'original_archive_current_claim_receipt_missing'),('json_duplicate',[stored,duplicate],'recovery_evidence_current_claim_receipt_missing'),('both_duplicate',[duplicate,duplicate],'original_archive_current_claim_receipt_missing')]:
    def check(receipts=receipts,reason=reason):
        result=worker_case(receipts=receipts)
        assert result['status']=='partial' and result['status_ok'] is False and result['reason']==reason,result
        return result
    probe('worker_'+name,check)
for receipt in [duplicate,{'evidence_id':'duplicate_local'},{'file_id':'duplicate_local'},{'status':'skipped_duplicate','file_id':'some-id'},None,{}]:
    probe('receipt_reject_'+str(receipt),lambda receipt=receipt: False if not wmod.LocalWorker._original_export_recovery_upload_ok(receipt) else (_ for _ in ()).throw(AssertionError('accepted duplicate')))

# Reuse only the builder's synthetic setup for integration-shaped closed-schema
# inputs. Our assertions/mutations below are independent, not its test verdict.
import tempfile
tempfile.tempdir=str(OUT)
fixtures=load('builder_fixture_only',HERE/'snapshot/main-final/tests/test_original_custody.py')
f=fixtures.Custody();f.setUp()
try:
    before=f.connection.execute('SELECT * FROM outbox').fetchall()
    probe('hub_canonical_inventory_positive',lambda:g.validate_recovery_task(copy.deepcopy(f.task),f.root))
    for name,change in [('rehashed_changed_old_params',lambda t:(t['params']['original_params'].update(strategy_class='different'),t['params'].update(original_params_sha256=g.digest(t['params']['original_params'])))),('old_task_envelope',lambda t:t.update(task_id=g.ORIGINAL_TASK)),('unknown_new_task',lambda t:t.update(task_id=g.TASK_PREFIX+'inventory-004')),('prefilled_claim',lambda t:t.update(claim_id='injected')),('current105_as_original',lambda t:t['params']['original_custody'].update(worker_version='1.1.23.105')),('extra_path',lambda t:t['params'].update(path='../escape'))]:
        def run(change=change):
            task=copy.deepcopy(f.task);change(task);return g.validate_recovery_task(task,f.root)
        probe('hub_closed_'+name,run,'rejected')
    assert before==f.connection.execute('SELECT * FROM outbox').fetchall()
    probe('hub_canonical_readonly',lambda:True)
    f.store('evidence_index',dict(task_id=tid,kernel_commit_seq=999999),2701)
    probe('hub_physical_index_sequence',lambda:next(v['kernel_commit_seq']==2701 or (_ for _ in ()).throw(AssertionError('wrong sequence')) for p,v in g.task_rows(f.root,tid) if p.endswith('/evidence_index.jsonl')))
    f.connection.execute("DELETE FROM outbox WHERE ledger_path LIKE '%evidence_index.jsonl'")
    f.connection.commit()
    inventory_claim=dict(f.task,_v8_commit_seq=2700,status='pending')
    payload=dict(task_id=tid,node_id='local-01',schema_version='original_export_recovery_evidence_v1',operation='inventory',status_ok=True,recovery_request_sha256=g.digest(f.task['params']),original_custody=f.task['params']['original_custody'],original_exports=[dict(basename='synthetic.zip',sha256='7'*64,local_audit_pins={'synthetic':'8'*64})])
    raw=json.dumps(payload).encode()
    write(f.root/'03_evidence/inbox/synthetic.json',raw)
    bad_index=copy.deepcopy(index)
    bad_index.update(content_sha256=sha(raw),evidence_id='synthetic-inventory-evidence')
    bad_index['producer_attestation']['lineage'].pop('claim_id')
    bad_index['producer_attestation']['runtime_identity']=dict(f.identity,worker_version='V1.1.23.105')
    f.store('tasks',inventory_claim,2700)
    f.store('evidence_index',bad_index,2701)
    recover_task=copy.deepcopy(f.task)
    recover_task.update(task_id=g.TASK_PREFIX+'recover-001',recovery_inventory_task_id=tid,recovery_inventory_evidence_id='synthetic-inventory-evidence')
    recover_task['params'].update(operation='recover',export_basename='synthetic.zip',export_sha256='7'*64,local_audit_pins={'synthetic':'8'*64})
    probe('hub_full_recover_accepts_unclaimed_inventory',lambda:g.validate_recovery_task(recover_task,f.root),'rejected')
finally:
    f.doCleanups()
print('TOTAL',len(RESULTS),'UNEXPECTED',sum(not r['met_expectation'] for r in RESULTS))
