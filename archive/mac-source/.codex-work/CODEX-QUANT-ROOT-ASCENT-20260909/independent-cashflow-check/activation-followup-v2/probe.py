"""Independent synthetic policy/activation boundary probes, all writes local here.

No builder test imports. The only frozen data constant changed in memory is OLD_SHA
to bind a synthetic old program, avoiding any access to real economic program bytes.
Production admission/dispatch are finite stand-ins; file operations and locks are real.
"""
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch

OWN=Path(__file__).resolve().parent
TARGET=OWN/'snapshot/activation/followup-v2/enable_v7.py'
spec=importlib.util.spec_from_file_location('independent_followup',TARGET)
e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
NATIVE={'TERMINAL':{'accepted','archived','completed','failed','partial','stale','stale_claim','superseded'},
        'ACTIVE':{'pending','claimed','running','need_worker_upgrade'}}
POLICY=("TERMINAL = {"+','.join(repr(v) for v in sorted(NATIVE['TERMINAL']))+"}\n"+
        "ACTIVE = {"+','.join(repr(v) for v in sorted(NATIVE['ACTIVE']))+"}\n"+
        "raise RuntimeError('THIS_POLICY_MUST_NOT_EXECUTE')\n").encode()
ORIGINAL_GLOBALS={key:getattr(e.base,key) for key in ('TERMINAL','canonical_rows','recount')}
RESULTS=[]

class Fixture:
    def __init__(self,name):
        self.root=OWN/'cases'/name
        for directory in ('09_configs','14_ledgers','10_scripts',str(Path(e.OLD_PATH).parent),str(Path(e.NEW_PATH).parent)):
            (self.root/directory).mkdir(parents=True,exist_ok=True)
        self.old_program=b'{"synthetic_old_program":true}\n'
        self.old_sha=e.sha(self.old_program)
        (self.root/e.OLD_PATH).write_bytes(self.old_program)
        self.original=e.encoded({'schema_version':'governed_research_program_registry_v1','retained':'sentinel',
            'programs':[{'enabled':True,'path':e.OLD_PATH,'sha256':self.old_sha}]})
        (self.root/e.REGISTRY).write_bytes(self.original)
        self.program={'program_id':e.NEW,'budget':{'max_executions':1},
            'trials':[{'trial_id':'baseline','research_identity':{'independent_fixture':True}}]}
        (self.root/e.NEW_PATH).write_bytes(e.encoded(self.program))
        (self.root/e.POLICY).write_bytes(POLICY)
        self.db=self.root/'14_ledgers/v8_canonical_core.sqlite3'
        with sqlite3.connect(self.db) as conn:
            conn.execute('CREATE TABLE outbox(commit_seq INTEGER,ordinal INTEGER,ledger_path TEXT,payload_json TEXT)')
        self.seq=0
        for i,tid in enumerate(sorted(e.ORIGINALS)):
            self.add(tid=tid,claim='initial-'+str(i),program=e.OLD)
        self.expected={'version':'1.1.23.108','source_hash':'850948d90b455c4265bc182b7e5dc257e514f8f4a6a858f25ec68474c1eb1c44',
            'package_hash':'13932980864954c1ed680ca9daf8d69e4f83b5aabc72b87e824090dc2965a3fc',
            'manifest_identity_hash':'cb4b2586fc28ee6952c0ec6a0de27f872179f5537665038ef0dbd7e22468f861'}
        self.task={'task_id':'independent-next-baseline','task_type':'freqtrade_min_backtest',
            'require_worker_version':'V1.1.23.108','required_capabilities':[e.CAP],
            'params':{'research_program_id':e.NEW,'research_semantic_sha256':'new-fixture-semantic',
                'require_native_execution_contract_v1':True,'require_cashflow_worker_identity':self.expected}}
        self.identity={'worker_version':'V1.1.23.108','runtime_instance_id':'fixture-generation',
            'runtime_source_hash':self.expected['source_hash'],
            'package_hash':self.expected['package_hash'],'manifest_identity_hash':self.expected['manifest_identity_hash']}
        self.gate={'dispatch_eligible':True,'decision':'ALLOW','blockers':[],
                   'canonical_runtime_age_seconds':1,'canonical_identity':self.identity}
        self.held=False;self.gate_calls=0;self.after_dry=None;self.last_worker_hook=None;self.postwrite_failure=False
        @contextmanager
        def guard(tasks,root):
            assert not self.held
            with e.base.observer_lock(root/'admission.lock'):
                self.held=True
                try:yield
                finally:self.held=False
        controller=SimpleNamespace(load=lambda path:json.loads(path.read_bytes()),digest=lambda value:'new-fixture-semantic',
            validate_program=lambda program,now:program,build_task=lambda *a:copy.deepcopy(self.task),admission_guard=guard)
        def validate(task,root):
            selected=[r for r in controller.load(root/e.REGISTRY)['programs'] if r.get('enabled')]
            if selected[0]['path']!=e.NEW_PATH:raise ValueError('program_admission_identity')
            if self.postwrite_failure and self.held and (root/e.REGISTRY).read_bytes()!=self.original:
                raise ValueError('injected_postwrite_validation')
        controller.validate_registered_task=validate
        def ingest(tasks,**kw):
            assert kw['dry_run'] is True and kw['write_evidence'] is False
            with guard(tasks,self.root):validate(tasks[0],self.root)
            assert (self.root/e.REGISTRY).read_bytes()==self.original
            if self.after_dry:self.after_dry()
            return {'manifest':{'ingested':[{'task_id':self.task['task_id']}],
                'errors':[],'skipped':[],'canonical_transaction':None}}
        def dispatch(*a,**kw):
            assert kw['require_idle'] is True
            self.gate_calls+=1
            if self.gate_calls==2 and self.last_worker_hook:self.last_worker_hook()
            return copy.deepcopy(self.gate)
        self.api=SimpleNamespace(controller=controller,
            rows=lambda root:e.base.canonical_rows(root),now=lambda:datetime.now(timezone.utc),
            lifecycle_policy_sha256=e.sha(POLICY),annotate=lambda task:{'status':'PASS'},
            ingest=ingest,capacity=lambda tasks:{'fixture':'bounded'},
            dispatch=SimpleNamespace(evaluate_worker_dispatch=dispatch,
                classify_task_risk=lambda kind,p:'RESEARCH_EXECUTION' if kind=='freqtrade_min_backtest' else 'RECOVERY_SAFE'))

    def add(self,tid='independent-expired',status='failed',claim=None,program='unrelated',expiry=None,semantic='prior'):
        self.seq+=1
        row={'task_id':tid,'task_type':'freqtrade_min_backtest','status':status,'claim_id':claim,
             'params':{'research_program_id':program,'research_semantic_sha256':semantic},'lease_expires_at':expiry}
        with sqlite3.connect(self.db) as conn:
            conn.execute('INSERT INTO outbox VALUES(?,0,?,?)',(self.seq,str(self.root/'14_ledgers/tasks.jsonl'),json.dumps(row)))

    def run(self,enable=False,fault=None):
        atomic=e.base.atomic
        def injected(path,raw,mode):
            if fault=='final_receipt' and path.name=='receipt.json' and json.loads(raw)['status']=='ENABLED_NO_ENQUEUE':
                raise OSError('injected_final_receipt_write')
            if fault=='rollback_write' and path==self.root/e.REGISTRY and raw==self.original:
                raise OSError('injected_rollback_write')
            return atomic(path,raw,mode)
        with patch.object(e.base,'OLD_SHA',self.old_sha),patch.object(e.base,'atomic',injected):
            try:
                out=e.run(self.root,e.sha(self.original),e.sha((self.root/e.NEW_PATH).read_bytes()),
                    self.api,self.root/'report',self.root/'observer.lock',enable)
                error=None
            except Exception as exc:
                out=None;error={'class':type(exc).__name__,'message':str(exc)}
        receipt=self.root/'report/receipt.json'
        saved=json.loads(receipt.read_bytes()) if receipt.exists() else None
        registry=json.loads((self.root/e.REGISTRY).read_bytes())
        return {'output':out,'error':error,'registry_v7_enabled':any(v['enabled'] and v['path']==e.NEW_PATH for v in registry['programs']),
            'receipt_status':saved['status'] if saved else None,
            'registry_original':(self.root/e.REGISTRY).read_bytes()==self.original,
            'globals_restored':all(getattr(e.base,k) is value for k,value in ORIGINAL_GLOBALS.items())}

def record(name,operation):
    try:
        met,detail=operation()
        row={'name':name,'met':met,'detail':detail}
    except Exception as exc:
        row={'name':name,'met':False,'harness_or_unexpected_error':type(exc).__name__+':'+str(exc)}
    RESULTS.append(row);print(json.dumps(row))

def policy_cases(kind):
    f=Fixture('policy-'+kind)
    f.add(status='stale_claim',claim='expired-1',expiry='2000-01-01T00:00:00+00:00')
    if kind=='charged':f.add(tid='root-ascent-extra-expired',status='stale_claim',claim='extra',expiry='2000-01-01T00:00:00+00:00')
    if kind=='second_claim':
        tid=sorted(e.ORIGINALS)[0];f.add(tid=tid,status='stale_claim',claim='second',program=e.OLD,expiry='2000-01-01T00:00:00+00:00')
    if kind=='budget_full':
        for i in range(3):f.add(tid='root-ascent-spent-'+str(i),status='stale_claim',claim='spent-'+str(i),expiry='2000-01-01T00:00:00+00:00')
    if kind in ('future','missing','naive'):
        expiry={'future':'2099-01-01T00:00:00Z','missing':None,'naive':'2000-01-01T00:00:00'}[kind]
        f.add(status='stale_claim',claim='expired-1',expiry=expiry)
    if kind=='reopened':f.add(status='pending',claim='new-claim')
    if kind=='unknown':f.add(status='not_a_known_status')
    if kind=='stage_failed':f.gate.update(dispatch_eligible=False,decision='BLOCK',blockers=['STAGE_FAILED'])
    out=f.run()
    error={'future':'expiry_unproven','missing':'expiry_unproven','naive':'expiry_unproven',
           'reopened':'competing_economic_attempt','unknown':'competing_economic_attempt',
           'budget_full':'six_attempt_ceiling','stage_failed':'worker_dispatch_gate_not_allow'}.get(kind)
    if error:met=bool(out['error']) and error in out['error']['message'] and out['registry_original']
    else:
        expected=4 if kind in ('charged','second_claim') else 3
        met=out['error'] is None and out['registry_original'] and out['output']['canonical_recount']['consumed_attempts']==expected
    return met,out
for kind in ('expired','charged','second_claim','budget_full','future','missing','naive','reopened','unknown','stage_failed'):
    record('policy_'+kind,lambda k=kind:policy_cases(k))

def failure_case(kind):
    f=Fixture('failure-'+kind)
    if kind in ('normal_rollback','rollback_write'):f.postwrite_failure=True
    out=f.run(True,None if kind=='normal_rollback' else kind)
    if kind=='normal_rollback':met=out['registry_original'] and out['receipt_status']=='ROLLED_BACK'
    else:met=not out['registry_v7_enabled'] or out['receipt_status'] not in (None,'PREVIEW_PASS_NOT_ENABLED')
    return met,out
for kind in ('normal_rollback','final_receipt','rollback_write'):
    record(kind,lambda k=kind:failure_case(k))

def race(kind):
    f=Fixture('race-'+kind)
    f.add(status='stale_claim',expiry='2000-01-01T00:00:00Z')
    change=lambda:(f.root/e.POLICY).write_bytes(POLICY+b'# concurrent change\n')
    if kind=='policy_during_preview':f.after_dry=change
    if kind=='policy_after_final_recount':f.last_worker_hook=change
    if kind=='task_after_final_recount':f.last_worker_hook=lambda:f.add(status='pending',claim='new')
    out=f.run(True)
    out['conditional_reachability']='injected competing writer; no real writer/lock reachability established'
    return not out['registry_v7_enabled'],out
for kind in ('policy_during_preview','policy_after_final_recount','task_after_final_recount'):
    record(kind,lambda k=kind:race(k))

def restore_case():
    f=Fixture('enable-then-explicit-restore')
    first=f.run(True)
    with patch.object(e.base,'OLD_SHA',f.old_sha):
        proof=e.restore(f.root,f.root/'report/receipt.json',f.api,f.root/'observer.lock')
    return first['registry_v7_enabled'] and (f.root/e.REGISTRY).read_bytes()==f.original,proof
record('explicit_restore_real_registry_bytes',restore_case)

def global_exception_restore():
    f=Fixture('integration-exception')
    try:
        with e.integration(f.root,f.api.lifecycle_policy_sha256):raise RuntimeError('fixture')
    except RuntimeError:pass
    return all(getattr(e.base,k) is v for k,v in ORIGINAL_GLOBALS.items()),{'single_context_exception_cleanup':True}
record('integration_exception_cleanup',global_exception_restore)

def concurrent_patch():
    a,b=Fixture('concurrent-a'),Fixture('concurrent-b')
    a_entered,b_entered,a_exited=threading.Event(),threading.Event(),threading.Event()
    errors=[]
    def one():
        try:
            with e.integration(a.root,a.api.lifecycle_policy_sha256):
                a_entered.set();assert b_entered.wait(3)
            a_exited.set()
        except Exception as exc:errors.append(str(exc));a_exited.set()
    def two():
        try:
            assert a_entered.wait(3)
            with e.integration(b.root,b.api.lifecycle_policy_sha256):
                b_entered.set();assert a_exited.wait(3)
        except Exception as exc:errors.append(str(exc));b_entered.set()
    threads=[threading.Thread(target=one),threading.Thread(target=two)]
    for thread in threads:thread.start()
    for thread in threads:thread.join(5)
    assert not any(thread.is_alive() for thread in threads)
    restored={k:getattr(e.base,k) is v for k,v in ORIGINAL_GLOBALS.items()}
    try:
        e.base.canonical_rows(b.root);wrong_root_refusal=None
    except Exception as exc:wrong_root_refusal=str(exc)
    finally:
        for k,v in ORIGINAL_GLOBALS.items():setattr(e.base,k,v)
    return all(restored.values()) and not errors,{'restored':restored,'errors':errors,
        'later_global_call':wrong_root_refusal,'scope':'concurrent embedding only, not separate CLI processes'}
record('concurrent_integration_global_cleanup',concurrent_patch)

def argv_restore():
    before=list(sys.argv);inside=[]
    def failing_main():inside.append(list(sys.argv));raise RuntimeError('mocked_base_cli_stop')
    supplied=['fixture','--lifecycle-policy-sha256','a'*64,'--old-registry-sha256','b'*64]
    with patch.object(e,'policy',return_value=copy.deepcopy(NATIVE)),patch.object(e.base,'main',failing_main),patch.object(sys,'argv',supplied):
        try:e.main()
        except RuntimeError:pass
        inner_restored=sys.argv==supplied
    return inner_restored and sys.argv==before and '--lifecycle-policy-sha256' not in inside[0],{
        'argv_restored':inner_restored,'base_main_stubbed_no_opt_quant_fabric_access':True,
        'scope':'argv/context cleanup only; original CLI QF_ROOT/sys.path mutations remain single-process assumptions'}
record('argv_restored_after_base_cli_exception',argv_restore)

report={'cases':RESULTS,'met':sum(row['met'] for row in RESULTS),'total':len(RESULTS),
    'actual_Hub_access':False,'production_writes':False,'native_policy_fixture_only':True,
    'frozen_OLD_SHA_patched_in_memory_to_synthetic_program_only':True}
with (OWN/'RESULTS.json').open('x') as handle:json.dump(report,handle,indent=2)
print(json.dumps({k:v for k,v in report.items() if k!='cases'},indent=2))
