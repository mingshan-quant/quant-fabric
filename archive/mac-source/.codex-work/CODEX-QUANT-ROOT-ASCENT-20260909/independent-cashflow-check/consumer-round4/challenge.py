"""Affected-only replay of independent Round3 cases, plus narrow fix boundaries."""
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

HERE=Path(__file__).resolve().parent
SNAP=HERE/'snapshot'
sys.dont_write_bytecode=True
os.environ['QF_ROOT']=str(HERE/'sandbox')
sys.path[:0]=[str(SNAP/'worker-v105'),str(SNAP/'candidate')]
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec)
    sys.modules[name]=mod;spec.loader.exec_module(mod);return mod
c=load('original_export_custody',HERE/'snapshot-final/candidate/original_export_custody.py')
s=load('original_export_consumer',HERE/'snapshot-final/candidate/original_export_consumer.py')
builder=load('pinned_builder_fixture_only',SNAP/'tests/test_original_export_consumer.py')
base_params=builder.fixture.legacy.params
builder.fixture.legacy.params=lambda *a,**k:dict(base_params(*a,**k),research_only=True,candidate_stage='development')
PROGRAM={'program_id':'carry-cashflow-development-20260909-v6'}
RESULTS=[]
def run(name,fn,expect='return'):
    try:detail=fn();actual='return'
    except (ValueError,TypeError,KeyError) as exc:actual='reject';detail=type(exc).__name__+': '+str(exc)
    except Exception as exc:actual='harness_error';detail=type(exc).__name__+': '+str(exc)
    row=dict(name=name,expected=expect,actual=actual,met=actual==expect,detail=detail)
    RESULTS.append(row);(HERE/'results.json').write_text(json.dumps(RESULTS,indent=2)+'\n')
    print(json.dumps(dict(row,detail=detail if not isinstance(detail,dict) else {k:v for k,v in detail.items() if k in {'cashflow_status','percentage','interpreted_cashflow','formal_acceptance'}})),flush=True)

# Load only our own helper definitions; no Round3 calls, writes, or pins execute.
tree=ast.parse((HERE.parent/'consumer-round3/challenge.py').read_text())
keep={'fixture','replay','integration','db_mutate','received_mutation'}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],type_ignores=[]),'unchanged-independent-round3-helpers','exec'),globals())
f=fixture()
run('full_positive_105',integration)
for name,mutate in [('missing_schema',lambda d:d.pop('schema_version')),('unknown_schema',lambda d:d.update(schema_version='future')),('partial_status',lambda d:d.update(result_status='partial')),('missing_status',lambda d:d.pop('result_status')),('missing_maintenance_claim',lambda d:d.pop('recovery_maintenance_claim')),('old_body_claim',lambda d:d['recovery_maintenance_claim'].update(task_id=c.ORIGINAL_TASK,claim_id=c.OLD_CLAIM,worker_generation='old-104')),('summary_percentage',lambda d:d['structured_backtest_result']['native_profit_fields'].update(profit_total_pct='999999')),('summary_count',lambda d:d['structured_backtest_result'].update(total_trades=999)),('summary_count_bool',lambda d:d['structured_backtest_result'].update(total_trades=True)),('summary_scalar_profit_abs',lambda d:d['structured_backtest_result'].update(profit_total_abs='999999'))]:
    run(name,lambda mutate=mutate:integration(lambda ff,h,cn,t,ix:received_mutation(ff,h,cn,mutate)),'reject')
for key in ('task_id','claim_id','worker_generation'):
    for label,value in [('null',None),('empty',''),('space',' ')]:
        run('body_'+key+'_'+label,lambda key=key,value=value:integration(lambda ff,h,cn,t,ix:received_mutation(ff,h,cn,lambda d:d['recovery_maintenance_claim'].update({key:value}))),'reject')
def repin_runid(value):
    d,r=f.changed_source('export_metadata',lambda v:dict(v,Control=dict(v['Control'],run_id=value)))
    d['original_execution_audit']['native_run_id']=value
    return s.recompute_original(d,f.archive,r)['status']
for label,value in [('null',None),('empty',''),('space',' '),('nonhex','g'*64),('short','a'*39)]:
    run('native_runid_'+label,lambda value=value:repin_runid(value),'reject')
for size in (40,64):run('native_runid_valid_'+str(size),lambda size=size:repin_runid('a'*size))

def bind_optional(v):
    att=v['producer_attestation'];att['node_id']=v['node_id']
    att['lineage']['evidence_id']=v['evidence_id']
    att['artifact_binding']=dict(bound=True,hub_computed=True,artifact_id=v['stored_as'],artifact_sha256=v['content_sha256'])
for kind in (c.TYPE,'freqtrade_original_export_archive'):
    def mutate_index(ff,h,cn,t,ix,change,kind=kind):
        def apply(v):bind_optional(v);change(v)
        db_mutate(cn,lambda p,v,q:v.get('evidence_type')==kind,apply)
    run('optional_binding_positive_'+kind,lambda mutate_index=mutate_index:integration(lambda *args:mutate_index(*args,lambda v:None)))
    changes=[('att_node',lambda v:v['producer_attestation'].update(node_id='OTHER')),
             ('lineage_evidence',lambda v:v['producer_attestation']['lineage'].update(evidence_id='OTHER')),
             ('artifact_id',lambda v:v['producer_attestation']['artifact_binding'].update(artifact_id='OTHER')),
             ('artifact_sha',lambda v:v['producer_attestation']['artifact_binding'].update(artifact_sha256='0'*64)),
             ('not_bound',lambda v:v['producer_attestation']['artifact_binding'].update(bound=False)),
             ('not_hub_computed',lambda v:v['producer_attestation']['artifact_binding'].update(hub_computed=False))]
    for label,change in changes:
        run('optional_'+kind+'_'+label,lambda mutate_index=mutate_index,change=change:integration(lambda *args:mutate_index(*args,change)),'reject')

def sequence_conflict(ff,h,cn,t,ix):
    cn.execute("UPDATE outbox SET commit_seq=2800 WHERE ledger_path LIKE '%tasks.jsonl' AND commit_seq=2700");cn.commit()
run('claim_payload2700_physical2800',lambda:integration(sequence_conflict),'reject')
def no_payloadseq(ff,h,cn,t,ix):
    db_mutate(cn,lambda p,v,q:q==2700,lambda v:v.pop('_v8_commit_seq'))
run('claim_sequence_from_actual_when_payload_absent',lambda:integration(no_payloadseq))
def failstate(ff,h,cn,t,ix):db_mutate(cn,lambda p,v,q:q==2700,lambda v:v.update(status='failed'))
run('failed_maintenance_auth_cashflow_observation',lambda:integration(failstate))

# Validate only the new 105/106 version/hash allowlist against synthetic manifest.
import tempfile
(HERE/'sandbox').mkdir(exist_ok=True);tempfile.tempdir=str(HERE/'sandbox')
guard_fixture=load('guard_fixture_only',SNAP/'tests/test_original_custody.py')
def version_guard(version='1.1.23.105',mutate=lambda gf,t:None):
    gf=guard_fixture.Custody();gf.setUp()
    try:
        task=copy.deepcopy(gf.task)
        manifest=dict(gf.manifest,worker_version='V'+version)
        (gf.root/'11_packages/local-worker-client_windows_v1_manifest.json').write_text(json.dumps(manifest))
        task['require_worker_version']='V'+version
        task['recovery_worker_identity'].update(version=version,manifest_identity_hash=c.digest(manifest))
        mutate(gf,task)
        before=gf.connection.execute('SELECT * FROM outbox').fetchall()
        c.validate_recovery_task(task,gf.root)
        assert before==gf.connection.execute('SELECT * FROM outbox').fetchall()
        return version
    finally:gf.doCleanups()
for ver in ('1.1.23.105','1.1.23.106'):run('desired_version_'+ver,lambda ver=ver:version_guard(ver))
for ver in ('1.1.23.104','1.1.23.107'):run('desired_forbidden_'+ver,lambda ver=ver:version_guard(ver),'reject')
for key in ('source_hash','package_hash','manifest_identity_hash'):
    run('desired106_wrong_'+key,lambda key=key:version_guard('1.1.23.106',lambda gf,t:t['recovery_worker_identity'].update({key:'0'*64})),'reject')
run('required105_expected106',lambda:version_guard('1.1.23.106',lambda gf,t:t.update(require_worker_version='V1.1.23.105')),'reject')

def receiver106(ff,h,cn,t,ix,corrupt=None):
    def new_task(v):v['recovery_worker_identity']['version']='1.1.23.106'
    db_mutate(cn,lambda p,v,q:q==2700,new_task)
    def new_runtime(v):
        rt=v['producer_attestation']['runtime_identity'];rt.update(version='1.1.23.106',worker_version='1.1.23.106')
        if corrupt:rt[corrupt]='WRONG'
    db_mutate(cn,lambda p,v,q:p.endswith('/evidence_index.jsonl'),new_runtime)
run('received106_exact_claim_identity',lambda:integration(receiver106))
for key in ('source_hash','package_hash','manifest_identity_hash','runtime_instance_id'):
    run('received106_wrong_'+key,lambda key=key:integration(lambda *a:receiver106(*a,corrupt=key)),'reject')
f.doCleanups()
print('TOTAL',len(RESULTS),'UNEXPECTED',sum(not r['met'] for r in RESULTS))
