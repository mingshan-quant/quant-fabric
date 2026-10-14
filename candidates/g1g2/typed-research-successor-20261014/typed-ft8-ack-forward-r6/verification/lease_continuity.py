"""Real original renewal body on scratch; API/window edges explicit doubles."""
import builtins,copy,io,json,runpy,tempfile,threading,types
from contextlib import redirect_stdout
from datetime import datetime,timezone,timedelta
from pathlib import Path
HERE=Path(__file__).absolute().parent
with redirect_stdout(io.StringIO()) as capture:e=runpy.run_path(str(HERE/'storage_authorization.py'))
assert json.loads(capture.getvalue())['tests']==20
s=e['s'];worker=e['worker'];task=e['task'];ctx=e['ctx'];active=e['active'];reply=e['reply'];engine=e['engine'];io_state=e['io'];live=e['live']
ctx['task_id']=task['task_id'];worker._current_claim_context=copy.deepcopy(ctx)
worker._research_d_state_lock=threading.RLock()
code=compile(Path(live.__file__).read_bytes(),live.__file__,'exec',dont_inherit=True) if hasattr(live,'__file__') else None
live.__file__=str(e['ROOT']/'frozen/runtime277/actual186-maintenance/qf_research_d_live.py')
code=compile(Path(live.__file__).read_bytes(),live.__file__,'exec',dont_inherit=True)
live.contextmanager=__import__('contextlib').contextmanager;live.deepcopy=copy.deepcopy
live.c=types.SimpleNamespace(require=engine.require,instant=engine.instant)
live.decode=json.loads;live.read_plain=e['owner'].read_plain
live.utc=lambda:datetime.now(timezone.utc).isoformat()
live.OnDemandStorageOwner=builtins.__build_class__(types.FunctionType(e['nested'](code,'OnDemandStorageOwner'),vars(live)),
    'OnDemandStorageOwner',e['owner'].LocalStorageOwner)
owned=live.OnDemandStorageOwner.__new__(live.OnDemandStorageOwner);owned.worker=worker;owned.renewed_lease=None
io_state.owner=owned
scratch=tempfile.TemporaryDirectory(prefix='typed-lease-real-body-')
worker._active_task_state_path=Path(scratch.name)/'active.json'
worker._research_d_atomic_active_state=lambda value:worker._active_task_state_path.write_text(json.dumps(value))
cases=[]
def allow(name,call):call();cases.append({'name':name,'status':'PASS'})
def reject(name,call):
    try:call()
    except (ValueError,TypeError,KeyError,AttributeError):cases.append({'name':name,'status':'EXPECTED_REJECTION'})
    else:raise AssertionError(name+'_accepted')
def reset():
    active.clear();active.update(phase='RUNNING',task=copy.deepcopy(task));io_state._task=copy.deepcopy(task)
    worker._active_task_state_path.write_text(json.dumps(active));owned.renewed_lease=None
    reply['lease_expires_at']=task['lease_expires_at'];reply['engine_limits']['expires_at']=task['lease_expires_at']
    reply['checked_at']=datetime.now(timezone.utc).isoformat();reply['engine_limits']['checked_at']=reply['checked_at']
    return s.prepare(worker,io_state,copy.deepcopy(task),copy.deepcopy(e['request']))
def renew():
    expiry=(engine.instant(task['lease_expires_at'])+timedelta(minutes=3)).isoformat()
    ack=dict(status='ack',node_id=worker.node_id,lease_renewal=dict(renewed=True,task_id=task['task_id'],lease_expires_at=expiry))
    sent=dict(node_id=worker.node_id,current_task=task['task_id'],current_claim_id=ctx['claim_id'],
        worker_generation=ctx['worker_generation'],lease_token=ctx['lease_token'])
    assert owned.note_original_lease_renewal(ack,sent) is True
    reply['lease_expires_at']=expiry;reply['engine_limits']['expires_at']=expiry
    reply['checked_at']=datetime.now(timezone.utc).isoformat();reply['engine_limits']['checked_at']=reply['checked_at']
    return expiry
value=reset();allow('initial_authority_unchanged',value.check)
expiry=renew();before=len(e['requests']);allow('actual_original_authenticated_renewal_then_same_API_readback',value.check)
assert value.lease_reply['lease_expires_at']==expiry and value.reply['lease_expires_at']==task['lease_expires_at']
assert len(e['requests'])==before+1
allow('stable_renewal_no_repeated_API',value.check);assert len(e['requests'])==before+1
value=reset();renew();doc=json.loads(worker._active_task_state_path.read_text());doc['lease_renewal_observation']['claim_id']='WRONG'
worker._active_task_state_path.write_text(json.dumps(doc));before=len(e['requests'])
reject('foreign_renewal_receipt_before_API',value.check);assert len(e['requests'])==before
reject('failed_receipt_no_automatic_retry',value.check);assert len(e['requests'])==before
value=reset();renew();owned.note_original_lease_renewal=lambda *args:True
before=len(e['requests']);reject('original_renewal_consumer_instance_shadow',value.check);assert len(e['requests'])==before
del owned.note_original_lease_renewal
for key,bad in [('new_grant',True),('new_lease',True),('allowed',False),('claim_id','WRONG')]:
    value=reset();renew();old=reply[key];reply[key]=bad
    reject('renewal_API_'+key+'_changed',value.check);count=len(e['requests'])
    reject('failed_API_'+key+'_not_retried',value.check);assert len(e['requests'])==count
    reply[key]=old
value=reset();renew();old=reply['engine_limits']['ram_peak_bytes'];reply['engine_limits']['ram_peak_bytes']=old*2
reject('renewal_numeric_RAM_cap_increase_refused',value.check);reply['engine_limits']['ram_peak_bytes']=old
value=reset();renew();old=reply['checked_at'];reply['checked_at']=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat()
reply['engine_limits']['checked_at']=reply['checked_at'];reject('renewal_API_stale',value.check)
reply['checked_at']=old;reply['engine_limits']['checked_at']=old
value=reset();renew();owned.renewed_lease['received_at']=(engine.instant(task['lease_expires_at'])+timedelta(seconds=1)).isoformat()
doc=json.loads(worker._active_task_state_path.read_text());doc['lease_renewal_observation']=copy.deepcopy(owned.renewed_lease)
worker._active_task_state_path.write_text(json.dumps(doc));before=len(e['requests'])
reject('renewal_received_after_old_authority_expired',value.check);assert len(e['requests'])==before
value=reset();renew();reply['lease_expires_at']=(engine.instant(reply['lease_expires_at'])+timedelta(minutes=1)).isoformat()
reply['engine_limits']['expires_at']=reply['lease_expires_at'];reject('API_lease_exceeds_original_received_custody',value.check)
value=reset();renew();old=worker.client.post
worker.client.post=lambda *args:(_ for _ in ()).throw(OSError('SYNTHETIC_TRANSPORT_NO_SECRET'))
try:value.check()
except OSError:cases.append({'name':'first_transport_failure_kept','status':'EXPECTED_REJECTION'})
else:raise AssertionError('transport_accepted')
worker.client.post=old;count=len(e['requests']);reject('transport_failure_no_retry',value.check);assert len(e['requests'])==count
value=reset();renew();doc=json.loads(worker._active_task_state_path.read_text());doc['task']['params']['timeout_seconds']=1
worker._active_task_state_path.write_text(json.dumps(doc));before=len(e['requests']);reject('immutable_original_params_changed_before_API',value.check);assert len(e['requests'])==before
value=reset();renew();value.tick-=2401;reject('renewal_does_not_extend_finite2400_window',value.check)
# The unchanged original owner independently refuses expired old lease and changed token.
value=reset();doc=json.loads(worker._active_task_state_path.read_text());doc['task']['lease_expires_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
worker._active_task_state_path.write_text(json.dumps(doc));reject('actual_original_renewal_cannot_resurrect_expired_lease',renew)
scratch.cleanup()
print(json.dumps(dict(schema='typed_original_renewal_continuity_author_r4',tests=len(cases),cases=cases,
 actual_original_OnDemand_renewal_CodeType=True,active_state_scratch_double=True,API_reply_double=True,
 current_public_qualification_seam=True,native=False,Windows=False,Provider=False,new_grant=False,
 independent_review=False),indent=2))
