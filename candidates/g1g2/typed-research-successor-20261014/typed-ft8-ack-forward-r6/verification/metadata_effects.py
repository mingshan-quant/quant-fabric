"""Actual original CP/ACK writers in isolated scratch behind source counters.

Metadata/native/claim/C-window/check qualification is an explicit seam here;
this tests effect counting, exact original writers, CAS/replay/crash retention.
"""
import contextlib,copy,io,json,runpy,tempfile,types
from pathlib import Path
HERE=Path(__file__).absolute().parent
with contextlib.redirect_stdout(io.StringIO()) as capture:e=runpy.run_path(str(HERE/'cp_writer_binding.py'))
assert json.loads(capture.getvalue())['tests']==8
from qf_typed_migration_r2 import metadata_window as m
meta=e['meta'];c=e['consumer'];cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def reject(name,call):
    try:call()
    except (ValueError,KeyError,TypeError,AttributeError):passed(name)
    else:raise AssertionError(name+'_accepted')
@contextlib.contextmanager
def original_boundary(task_id):
    yield dict(task_id=task_id,claim_id='CLAIM',generation='GEN',scope_sha256=scope_sha,
        source='EXPLICIT_SYNTHETIC_METADATA_BOUNDARY',metadata_only=True,
        new_execution_permission=False,live_lease_issued=False)
with tempfile.TemporaryDirectory(prefix='typed-original-ACK-CP-') as temp:
    scope=copy.deepcopy(e['scope']);scope_sha=c.scope_identity(scope)
    cp=meta.MetadataCheckpoint(Path(temp),scope,lambda:original_boundary('TASK'))
    cp.uuid=__import__('uuid');e['cp'].uuid=__import__('uuid')
    state,head=cp.load()
    record=dict(status='STARTED',claim_id='CLAIM',generation='GEN',
                request=dict(input_sha256='a'*64),ack=None,settlement_custody=None)
    state['reservations']['TASK']=copy.deepcopy(record)
    boundary=dict(task_id='TASK',claim_id='CLAIM',generation='GEN',scope_sha256=scope_sha,
        source='EXPLICIT_SYNTHETIC_METADATA_BOUNDARY',metadata_only=True,new_execution_permission=False)
    cp.commit(state,head,boundary,'SYNTHETIC_START_FOR_WRITER_REPLAY')
    target=m.MetadataWindow.__new__(m.MetadataWindow);target.io=types.SimpleNamespace(checkpoint=cp)
    target.task_id='TASK';target.count=0;target.bytes=0;target.hooks={};target.original={}
    target.check=lambda:True # explicit physical/clock/current claim/C window seam
    target.bind();target.check_hooks();passed('actual_CP_methods_bound_and_counted_before_writes')
    receipt=dict(original_hub_ack_verified=True,source='original_lifecycle.post_result',task_id='TASK',
        claim_id='CLAIM',worker_generation='GEN',input_sha256='a'*64,result_sha256='b'*64,
        result_status='success',finished_at='2026-10-14T00:00:00+00:00')
    cp.save_original_success_ack('TASK',receipt,original_boundary)
    saved=cp.load()[0]['reservations']['TASK'];assert cp.ack(saved)==receipt
    assert saved['settlement_custody'] is not None and target.count==10
    passed('actual_original_ACK_and_custody_two_CAS_transactions_ten_effects')
    prior=target.count;cp.save_original_success_ack('TASK',receipt,original_boundary)
    assert target.count==prior;passed('exact_success_ACK_replay_no_new_counted_effect')
    conflict=dict(receipt,result_sha256='c'*64)
    reject('original_ACK_replay_conflict_retains_record',lambda:cp.save_original_success_ack('TASK',conflict,original_boundary))
    assert cp.ack(cp.load()[0]['reservations']['TASK'])==receipt
    original=cp.immutable;cp.immutable=lambda *args:None
    reject('foreign_CP_writer_shadow_refuses',target.check_hooks);cp.immutable=original
    original=cp.commit;cp.commit=lambda *args:None
    reject('foreign_CP_commit_shadow_refuses',target.check_hooks);cp.commit=original
    count=target.count;target.count=m.MAX_EFFECTS
    before=set(Path(temp).iterdir())
    reject('metadata_full_capacity_refuses_before_new_original_file',lambda:cp.immutable('forbidden',{'value':1}))
    assert set(Path(temp).iterdir())==before;target.count=count
    before=set(Path(temp).iterdir())
    reject('oversize_metadata_refuses_before_original_file',lambda:cp.immutable('oversize',{'value':'x'*m.MAX_RECORD}))
    assert set(Path(temp).iterdir())==before
    def fault(stage):
        if stage=='intent_durable':raise RuntimeError('SYNTHETIC_STOP_AFTER_ORIGINAL_DURABLE_INTENT')
    cp.fault=fault
    state,head=cp.load();state['SYNTHETIC_RECONCILIATION']=True
    try:cp.commit(state,head,boundary,'SYNTHETIC_INTERRUPTION')
    except RuntimeError:passed('original_durable_pending_retained_on_interruption')
    else:raise AssertionError('interruption_missing')
    assert (Path(temp)/'pending.json').exists() and cp.load()[1]==head
    assert cp.recovery()['pending'] is not None
    passed('original_head_and_pending_not_reset_or_refunded')
print(json.dumps(dict(schema='typed_ACK_effect_counter_original_CP_author_r6',tests=len(cases),cases=cases,
 actual_original_CP_and_Metadata_writers=True,scratch_only=True,
 seams=['physical/native/clock/claim/C-window source qualification not exercised','synthetic protected metadata boundary'],
 native=False,Provider=False,production=False,actual_resource_or_grant=False,independent_review=False),indent=2))
