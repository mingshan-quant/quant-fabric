"""Affected R3 source fixtures only; no network, subprocess or native library."""
import ast
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import textwrap
import time
from types import SimpleNamespace

HERE=Path(__file__).absolute().parent
OLD=HERE.parent/'windows-full-namespace-adoption-r1'
spec=importlib.util.spec_from_file_location('owned_r3',HERE/'adopt_namespace.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
cases=[];traces=[]
def check(name,ok):
    assert ok,name
    cases.append({'name':name,'status':'PASS'})
def rejected(name,fn,code):
    try:fn()
    except a.Refusal as error:check(name,error.code==code)
    else:raise AssertionError(name)

# Reuse ONLY the old explicit OS fixture class/setup, never execute its 89 tests.
tree=ast.parse((OLD/'test_source.py').read_bytes())
selected=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in ('OSBoundary','setup')]
env=dict(a=a,contextmanager=contextmanager,Path=Path)
exec(compile(ast.Module(body=selected,type_ignores=[]),'original_fixture_boundaries','exec'),env)
setup=env['setup'];Boundary=env['OSBoundary']
meta=a.decode((OLD/'inputs/local-worker-client_windows_v1.1.23.195_manifest.json').read_bytes())
raw=(OLD/'inputs/local-worker-client_windows_v1.1.23.195_manifest.json').read_bytes()
members={'local_worker_client.py':b'SYNTHETIC ALREADY VERIFIED MATERIALIZATION BOUNDARY\n'}

def primitive(fsroot):
    # Only these selected original pure functions plus explicit own-file
    # read/queue/preserve adapters. No Worker, source bootstrap or SDK import.
    p=HERE/'inputs/qf_active_state_results.py'
    assert a.sha(p.read_bytes())=='7359d8da1d93d88811c5445c54af4017492a7ab494f572de6d9336ca57979deb'
    nodes=[n for n in ast.parse(p.read_bytes()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))]
    def plain(path):
        assert Path(path).is_relative_to(fsroot)
    def immutable(path,data):
        plain(path)
        if path.exists():assert path.read_bytes()==data
        else:path.write_bytes(data)
    def read(path,limit,deadline):
        plain(path);data=path.read_bytes();assert len(data)<=limit;return data
    lifecycle=SimpleNamespace(_encoded=a.encoded,_plain=plain,_immutable=immutable,
        _result_name=plain,_hold_dir=lambda p:p.with_name(p.name+'.custody'),MAX_RESULT_BYTES=16*1024**2)
    ns=dict(deepcopy=deepcopy,hashlib=hashlib,json=json,Path=Path,re=re,time=time,
        source=SimpleNamespace(read=read,strict_json=a.decode),lifecycle=lifecycle,
        MAX_STATE=512*1024,FIELD='result_record_ref',SCHEMA='worker_active_result_original_v1',_PREPARED_SEAL=object())
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),ns)
    return SimpleNamespace(**{n.name:ns[n.name] for n in nodes})

def reference_state(base):
    C=primitive(base)
    q=base/'original-queue';q.mkdir()
    task=dict(task_id='synthetic-claim',claim_id='synthetic-claim-identity',worker_generation='old-generation',lease_token='synthetic-not-secret',task_type='synthetic',params={})
    worker=SimpleNamespace(node_id='local-01',config={},result_outbox_dir=q,_active_task_state_path=base/'active_task_state.json',
        _research_outbox_for=lambda *args:q,_ensure_autonomy_result_fields=lambda *args:args[-1])
    worker._queue_pending_result=lambda payload,prepared:C.stage_in_original_queue(worker,payload,prepared)
    record={'status':'success','summary':'synthetic530KiB','details':{'padding':'x'*(530*1024)}}
    state=C.prepare(worker,dict(phase='COMMITTING',task_id=task['task_id'],task=task,result_record=record),lambda w,s:s)
    statepath=base/'active_task_state.json';statepath.write_bytes(C.encoded(state))
    worker._active_task_state_path=statepath
    assert 'result_record_ref' in state and 'result_record' not in state
    assert C.result_record(worker,state)==record
    oldbody=ast.parse(textwrap.dedent((HERE/'inputs/original193_resume_method.py.inc').read_text()))
    ns=dict(json=json);exec(compile(oldbody,'original193_exact_inverse_method','exec'),ns)
    assert ns['_resume_interrupted_commit'](worker)=={'resumed':False,'reason':'commit_payload_missing'}
    return {str(p.relative_to(base)):p.read_bytes() for p in base.rglob('*') if p.is_file() and 'original-queue' in p.parts or p==statepath}

for interrupted in (False,True):
    with tempfile.TemporaryDirectory() as d:
        base,v,b=setup(Path(d),'activation');sentinels=reference_state(base)
        tx=a.Transaction(base,v,b)
        if interrupted:
            b.observe=lambda *args:(_ for _ in ()).throw(SystemExit('own fixture START_INTENT interruption'))
            try:tx.run(meta,members,raw)
            except SystemExit:pass
            result=tx.recover()
        else:result=tx.run(meta,members,raw)
        label='START_INTENT_reference' if interrupted else 'normal_failure_reference'
        check(label+'_no_old_restart',b.events.count('enable_start')==1 and not b.enabled and tx.marker.read_bytes()==tx.marker_raw)
        check(label+'_all_new_custody_state_preserved',all((base/p).read_bytes()==data for p,data in sentinels.items()))
        check(label+'_held_state_reader_unproven',result.get('rollback',result['status'])=='HELD_STATE_COMPATIBLE_RESTART_UNPROVEN')
        first=tx.journal.read_bytes()
        again=tx.recover()
        check(label+'_repeat_recover_only_containment',not b.enabled and b.events.count('enable_start')==1 and again['restart_requested'] is False)
        check(label+'_first_failure_not_replaced',tx.journal.read_bytes().startswith(first) and (interrupted or again['first_failure_predicate']=='LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED'))
        traces.append({'scenario':label,'original195_helper_reads_synthetic530KiB':True,'old193_method':'commit_payload_missing','candidate_start_requests':1,'old_start_requests':0,'new_state_bytes_unchanged':True,'native_execution':False})

for interrupted in (False,True):
    with tempfile.TemporaryDirectory() as d:
        base,v,b=setup(Path(d),'activation');tx=a.Transaction(base,v,b)
        def drift(*args):
            tx.config.write_bytes(b'{"SECRET":"not_exported","current_task":"old_UNKNOWN","nonsecret_change":true}')
            if interrupted:raise SystemExit('own fixture interrupted after config drift')
            raise a.Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
        b.observe=drift
        try:result=tx.run(meta,members,raw)
        except SystemExit:result=tx.recover()
        label='interrupted_config' if interrupted else 'normal_config'
        check(label+'_drift_keeps_disabled_marker',not b.enabled and tx.marker.read_bytes()==tx.marker_raw)
        check(label+'_exact_config_refusal',result['containment_predicate']=='RECOVERY_CONFIG_BINDING_CHANGED')
        check(label+'_new_pointer_and_config_not_rewound',a.decode(tx.pointer.read_bytes())['maintenance_transaction']==tx.n and b'nonsecret_change' in tx.config.read_bytes())
        check(label+'_no_old_restart',b.events.count('enable_start')==1)

for mode in ('foreign_pointer','occupied_lock','foreign_marker'):
    with tempfile.TemporaryDirectory() as d:
        base,v,b=setup(Path(d),'activation');tx=a.Transaction(base,v,b)
        def failed(*args):
            if mode=='foreign_pointer':tx.pointer.write_bytes(b'{"foreign":true}')
            elif mode=='foreign_marker':tx.marker.write_bytes(b'{"foreign_marker":true}')
            else:
                @contextmanager
                def occupied():raise a.Refusal('ORIGINAL_INSTANCE_LOCK_OCCUPIED');yield
                b.original_locks=occupied
            raise a.Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
        b.observe=failed;result=tx.run(meta,members,raw)
        check(mode+'_held_without_start',not b.enabled and b.events.count('enable_start')==1 and result['rollback']=='HELD_NO_FORCED_RESTART_OR_OVERWRITE')
        check(mode+'_first_failure_retained',result['predicate']=='LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
        if mode=='foreign_pointer':check('foreign_pointer_no_overwrite',tx.pointer.read_bytes()==b'{"foreign":true}')
        if mode=='foreign_marker':check('foreign_marker_no_overwrite',tx.marker.read_bytes()==b'{"foreign_marker":true}')

for kind,new_config in [('malformed',b'{'),('layout',b'{"work_dir":"C:/unqualified"}'),('missing',None)]:
    for interrupted in (False,True):
        with tempfile.TemporaryDirectory() as d:
            base,v,b=setup(Path(d),'activation');tx=a.Transaction(base,v,b)
            # Explicit backend boundary: fixed containment operations do not
            # consult mutable config. Ordinary recovery Probe still refuses it.
            def recovery_probe(binding,fingerprint):
                assert not b.enabled and tx.marker.exists() and b.locked
                assert b.fingerprint==fingerprint
                raise a.Refusal('BACKEND_CONFIG_'+kind.upper())
            b.recovery_preflight=recovery_probe
            def change(*args):
                if new_config is None:tx.config.unlink()
                else:tx.config.write_bytes(new_config)
                if interrupted:raise SystemExit('own fixture interrupted with invalid config')
                raise a.Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
            b.observe=change
            try:result=tx.run(meta,members,raw)
            except SystemExit:result=tx.recover()
            label=kind+('_interrupted' if interrupted else '_normal')
            check(label+'_contained_before_config_refusal',not b.enabled and tx.marker.read_bytes()==tx.marker_raw and b.events.count('enable_start')==1)
            check(label+'_pointer_not_reverted',a.decode(tx.pointer.read_bytes())['maintenance_transaction']==tx.n)
            check(label+'_no_config_repair',(tx.config.read_bytes() if tx.config.exists() else None)==new_config)

with tempfile.TemporaryDirectory() as d:
    base,v,b=setup(Path(d),'activation');tx=a.Transaction(base,v,b)
    def change_then_fail(*args):
        tx.config.write_bytes(b'{"nonsecret_change":true}')
        raise a.Refusal('LOCAL_ACTIVATION_TIMEOUT_NOT_HUB_ACCEPTED')
    b.observe=change_then_fail;result=tx.run(meta,members,raw)
    tx.config.write_bytes(b.old_conf) # explicit fixture actor, NOT the source
    again=tx.recover()
    check('external_config_repair_only_reestablishes_containment',not b.enabled and tx.marker.read_bytes()==tx.marker_raw and again['status']=='HELD_STATE_COMPATIBLE_RESTART_UNPROVEN')
    check('external_config_repair_does_not_grant_LKG_restart',b.events.count('enable_start')==1 and not again['restart_requested'])

with tempfile.TemporaryDirectory() as d:
    base,v,b=setup(Path(d));tx=a.Transaction(base,v,b);tx.run(meta,members,raw)
    rejected('completed_success_recover_not_replayed',tx.recover,'RECOVERY_NOT_AN_UNFINISHED_TRANSACTION')
    check('successful_forward_path_unmodified',b.enabled and b.events.count('enable_start')==1)

with tempfile.TemporaryDirectory() as d:
    base,v,b=setup(Path(d),'activation',old=False);tx=a.Transaction(base,v,b);tx.run(meta,members,raw)
    check('old_absence_restored_but_never_started',not tx.pointer.exists() and not b.enabled and tx.marker.exists() and b.events.count('enable_start')==1)

# Real Windows.recovery_preflight must compare the backend's observed config.
w=a.Windows.__new__(a.Windows);w.call=lambda verb:dict(host_source_sha256=a.HOST,task_fingerprint='f'*64,config_sha256='0'*64)
rejected('real_backend_probe_config_mismatch_refused',lambda:w.recovery_preflight({'config_sha256':'1'*64},'f'*64),'RECOVERY_CONFIG_BINDING_CHANGED')
check('backend_forward_exact_pin',a.sha((HERE/'maintenance_host_backend.ps1').read_bytes())==a.BACKEND_SHA)
check('binding_schema_unchanged',(HERE/'BINDING_SCHEMA.json').read_bytes()==(OLD/'BINDING_SCHEMA.json').read_bytes())
backend=(HERE/'maintenance_host_backend.ps1').read_text()
guard="if ($Verb -notin @('Disable','Stop','ContainmentProbe')) {"
private=backend[backend.index(guard):backend.index('    $Before=Task-Snapshot')]
check('containment_config_exclusion_is_explicit_closed_set',private.count('Plain $Config')==1 and private.count('ConvertFrom-Json')==1 and private.rstrip().endswith('}'))
check('all_containment_verbs_still_require_saved_fingerprint',"if ($Verb -ne 'Probe' -or $ExpectedFingerprint)" in backend and backend.index('TASK_EXPECTED_FINGERPRINT')<backend.index("if ($Verb -eq 'Disable')"))
probe=a.Windows.__new__(a.Windows);seen=[]
probe.call=lambda verb:(seen.append(verb) or {'task_enabled':False,'task_state':'Ready','node_processes':[],'unreadable_candidate_processes':0})
probe.assert_quiescent()
check('actual_python_closure_uses_only_fixed_ContainmentProbe',seen==['ContainmentProbe'])
for sensitive in ('HOST_SOURCE','TASK_ACTION','TASK_PRINCIPAL_OR_MULTIPLE','DIRECTORY_ALIAS','UNQUALIFIED_DIRECTORY_WRITER','TASK_CHANGED_DURING_ACTION'):
    check('retained_backend_security_'+sensitive,sensitive in backend)
oldtree=ast.parse((OLD/'adopt_namespace.py').read_bytes());newtree=ast.parse((HERE/'adopt_namespace.py').read_bytes())
def mapping(tree):
    result={}
    for n in tree.body:
        if isinstance(n,ast.ClassDef):
            for m in n.body:
                if isinstance(m,ast.FunctionDef):result[n.name+'.'+m.name]=ast.dump(m,include_attributes=False)
        elif isinstance(n,ast.FunctionDef):result[n.name]=ast.dump(n,include_attributes=False)
    return result
before=mapping(oldtree);after=mapping(newtree)
delta=sorted(k for k in before if before[k]!=after[k])
check('only_six_affected_functions_changed',delta==sorted(['Transaction.run','Transaction.rollback','Transaction.recover','Windows.recovery_preflight','Windows.assert_quiescent','main']))
out={'schema':'full_namespace_containment_affected_r3','tests':len(cases),'cases':cases,'reference_traces':traces,
     'changed_functions':delta,'prior89_and11':'unchanged applicable verifier/helper/security checks reused; obsolete automatic restart expectations superseded, not rerun',
     'explicit_doubles':['OS/Task/locks/clock','bounded own-file source.read and lifecycle queue/preserve adapters','already-verified staging boundary'],
     'Windows_PowerShell_network_subprocess_native_calls':0,'production_or_grant':False}
(HERE/'AUTHOR_RESULTS.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,sort_keys=True))
