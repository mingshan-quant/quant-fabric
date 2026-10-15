"""Bounded active metadata backed by the EXISTING durable result custody area.

Not a result authority: only original lifecycle.post_result ACK creates settled
custody. An interrupted wire attempt is HELD, never automatically posted again.
All callers run under the original Worker instance and state lock.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import time

import qf_d_readonly_bootstrap as source
import qf_worker_lifecycle as lifecycle

MAX_STATE = 512 * 1024
FIELD = 'result_record_ref'
SCHEMA = 'worker_active_result_original_v1'
_PREPARED_SEAL = object()


class PreparedRecord:
    def __init__(self,task,record):
        self.seal=_PREPARED_SEAL
        self.task=deepcopy(task)
        self.record=deepcopy(record)


class StateCustodyError(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise StateCustodyError('active_result:' + code)


def encoded(value):
    try:
        return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8')
    except (ValueError, TypeError, RecursionError):
        raise StateCustodyError('active_result:json_contract') from None


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path, limit):
    try:
        return source.read(path, limit, time.monotonic()+5)
    except FileNotFoundError:
        raise
    except (ValueError, OSError):
        raise StateCustodyError('active_result:plain_stable_bounded_read') from None


def decode(raw):
    try:
        value = source.strict_json(raw)
        need(type(value) is dict, 'object_required')
        return value
    except (ValueError, UnicodeError, RecursionError):
        raise StateCustodyError('active_result:strict_json') from None


def read_state(worker):
    return decode(read(worker._active_task_state_path, MAX_STATE))


def identity(worker, task):
    need(type(task) is dict, 'task_required')
    value = {k:task.get(k) for k in ('task_id','claim_id','worker_generation')}
    value['node_id'] = worker.node_id
    need(all(type(v) is str and v for v in value.values()), 'original_identity_required')
    need(re.fullmatch('[A-Za-z0-9_.-]+',value['task_id']) is not None, 'task_leaf')
    value['input_sha256'] = digest(lifecycle._encoded({
        'task_type':str(task.get('task_type','')).lower().replace('-','_'),
        'params':task.get('params',{})}))
    return value


def filename(bound):
    stamp = int(digest(lifecycle._encoded(bound))[:16],16) % 1000000000000
    return 'pending_result_'+bound['task_id']+'_'+str(stamp)+'.json'


def directory(worker, task_id, route=None):
    io = getattr(worker,'_research_d_io',None)
    if (worker.config.get('research_d_io_binding_ref') or worker.config.get('research_d_io_required')) and io is None:
        need(False,'original_D_outbox_consumer_unavailable_no_C_fallback')
    default = Path(worker.result_outbox_dir)
    selected = Path(worker._research_outbox_for(task_id,'result',default))
    actual = 'default' if selected == default else 'original_bound_D'
    need(route is None or route == actual, 'original_outbox_route_changed')
    lifecycle._plain(selected)
    need(selected.is_dir(),'original_outbox_missing')
    return selected,actual


def paths(worker, task, ref=None):
    bound = identity(worker,task)
    root,route = directory(worker,bound['task_id'],None if ref is None else ref.get('route'))
    leaf = filename(bound)
    if ref is not None:
        need(type(ref) is dict and set(ref)=={'schema','identity','route','filename','size_bytes','sha256'},'reference_shape')
        need(ref['schema']==SCHEMA and ref['identity']==bound and ref['filename']==leaf,'reference_identity_or_path')
        need(type(ref['size_bytes']) is int and 0<ref['size_bytes']<=lifecycle.MAX_RESULT_BYTES
             and type(ref['sha256']) is str and re.fullmatch('[0-9a-f]{64}',ref['sha256']) is not None,'reference_bounds')
    pending = root/leaf
    lifecycle._result_name(pending)
    return pending,lifecycle._hold_dir(pending),bound,route


def reference(raw,bound,route):
    return dict(schema=SCHEMA,identity=bound,route=route,filename=filename(bound),
                size_bytes=len(raw),sha256=digest(raw))


def original(worker,task,ref):
    pending,store,bound,route = paths(worker,task,ref)
    try:
        raw = read(store/'original.json',ref['size_bytes'])
    except FileNotFoundError:
        raise StateCustodyError('active_result:referenced_original_missing') from None
    need(len(raw)==ref['size_bytes'] and digest(raw)==ref['sha256'],'original_size_or_hash')
    meta = decode(raw)
    need(meta.get('active_state_schema')==SCHEMA and meta.get('identity')==bound,'original_binding')
    payload = meta.get('payload')
    need(type(payload) is dict and all(payload.get(k)==bound[k] for k in ('task_id','claim_id','worker_generation','node_id')),'payload_binding')
    need(type(meta.get('result_record')) is dict and 'details' not in meta['result_record'],'result_record_shape')
    return pending,store,raw,meta


def _stage_in_original_queue(worker,task,record):
    pending,store,bound,route = paths(worker,task)
    record = deepcopy(record)
    need(type(record) is dict,'result_record_required')
    details = worker._ensure_autonomy_result_fields(bound['task_id'],record.get('status','failed'),
                                                   record.get('summary',''),record.get('details') or {})
    payload = {k:task[k] for k in ('claim_id','worker_generation','lease_token')}
    payload.update(node_id=worker.node_id,task_id=bound['task_id'],status=record.get('status','failed'),
                   summary=record.get('summary',''),details=details)
    record.pop('details',None)
    meta = dict(kind='result',payload=payload,result_record=record,identity=bound,active_state_schema=SCHEMA)
    raw = lifecycle._encoded(meta)
    need(len(raw)<=lifecycle.MAX_RESULT_BYTES,'original_result_16MiB_contract')
    lifecycle._plain(store)
    store.mkdir(parents=True,exist_ok=True)
    lifecycle._plain(store)
    lifecycle._immutable(store/'original.json',raw)
    # The existing flusher sees this store as held until this candidate consumes
    # its exact schema. A crash before the state pointer never loses the result.
    if not (store/'settled.json').exists():
        lifecycle._immutable(pending,raw)
    return reference(raw,bound,route)


def stage_in_original_queue(worker,payload,prepared):
    need(type(prepared) is PreparedRecord and prepared.seal is _PREPARED_SEAL,'source_owned_prepared_record')
    bound=identity(worker,prepared.task)
    need(all(payload.get(k)==bound[k] for k in ('node_id','task_id','claim_id','worker_generation')),'original_queue_binding')
    return dict(status='staged_active_result',reference=_stage_in_original_queue(worker,prepared.task,prepared.record))


def stage(worker,task,record):
    bound=identity(worker,task)
    payload={k:bound[k] for k in ('node_id','task_id','claim_id','worker_generation')}
    staged=worker._queue_pending_result(payload,PreparedRecord(task,record))
    need(type(staged) is dict and staged.get('status')=='staged_active_result','original_queue_gate_held_or_stage_unproven')
    return staged['reference']


def _prepare(worker,payload,preserve):
    value = deepcopy(payload)
    try:
        previous = read_state(worker)
    except FileNotFoundError:
        previous = {}
    if FIELD in previous:
        need(identity(worker,value.get('task'))==previous[FIELD].get('identity'),'prior_result_identity_retained')
        need(FIELD not in value or value[FIELD]==previous[FIELD],'reference_overwrite')
        value[FIELD] = deepcopy(previous[FIELD])
    if len(encoded(value))>MAX_STATE and type(value.get('result_record')) is dict:
        need(FIELD not in value,'duplicate_result_reference')
        record = value.pop('result_record')
        # Original retention must qualify BEFORE creating any result custody
        # object; a null/unknown original reservation cannot be stepped around.
        value = preserve(worker,value)
        value[FIELD] = stage(worker,value['task'],record)
    else:
        value = preserve(worker,value)
    need(len(encoded(value))<=MAX_STATE,'state_metadata_bound_original_retained')
    return value


def prepare(worker,payload,preserve):
    try:
        return _prepare(worker,payload,preserve)
    except (ValueError,OSError,KeyError,TypeError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:prepare_custody_held') from None


def write(worker,payload):
    raw = encoded(payload)
    need(len(raw)<=MAX_STATE,'state_metadata_bound')
    # Binary write makes checked UTF8/LF bytes identical on Windows and POSIX.
    try:
        lifecycle._atomic(worker._active_task_state_path,raw)
    except (ValueError,OSError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:atomic_state_write_held') from None


def _recover_prepared(worker,state):
    if FIELD in state:
        original(worker,state.get('task'),state[FIELD])
        return state
    task = state.get('task')
    if state.get('phase') not in {'RUNNING','COMMITTING','RESULT_QUEUED'}:
        return state
    pending,store,bound,route = paths(worker,task)
    try:
        raw = read(store/'original.json',lifecycle.MAX_RESULT_BYTES)
    except FileNotFoundError:
        return state
    ref = reference(raw,bound,route)
    original(worker,task,ref)
    value = deepcopy(state)
    value.pop('result_record',None)
    value.update(phase='COMMITTING',result_record_ref=ref)
    worker._research_d_atomic_active_state(value)
    return value


def recover_prepared(worker,state):
    try:
        return _recover_prepared(worker,state)
    except (ValueError,OSError,KeyError,TypeError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:recovery_custody_held') from None


def result_record(worker,state):
    if FIELD not in state:
        return state.get('result_record')
    _,_,_,meta = original(worker,state.get('task'),state[FIELD])
    return dict(meta['result_record'],details=deepcopy(meta['payload']['details']))


def deliver(worker,task,ref):
    pending,store,raw,meta = original(worker,task,ref)
    need(not (store/'hold.json').exists(),'original_result_conflict_requires_reconciliation')
    settled = store/'settled.json'
    try:
        receipt = decode(read(settled,MAX_STATE))
        need(receipt.get('original_sha256')==ref['sha256'],'ACK_original_hash')
        reply = receipt.get('reply')
        lifecycle.require_result_ack(reply,meta['payload'])
    except FileNotFoundError:
        need(not (store/'attempt.json').exists(),'wire_outcome_UNKNOWN_requires_original_canonical_reconciliation')
        lifecycle._immutable(store/'attempt.json',lifecycle._encoded({
            'original_sha256':ref['sha256'],'identity':ref['identity']}))
        try:
            reply = lifecycle.post_result(worker.client,meta['payload'])
        except Exception:
            worker._active_state_recovery_held = True
            raise StateCustodyError('active_result:wire_outcome_UNKNOWN_original_retained') from None
        lifecycle.require_result_ack(reply,meta['payload'])
        receipt = dict(status='received',task_id=task['task_id'],original_sha256=ref['sha256'],reply=reply)
        receipt_raw = lifecycle._encoded(receipt)
        need(len(receipt_raw)<=MAX_STATE,'ACK_metadata_bound')
        lifecycle._immutable(settled,receipt_raw)
    from qf_host_handoff import note_ack
    note_ack(worker,meta['payload'],reply)
    worker._research_note_ack(meta['payload'],reply)
    if pending.exists():
        lifecycle.remove_acked_result(pending,raw)
    return reply


def _submit_active(worker,task_id,status,summary,details,task):
    try:
        state = read_state(worker)
    except FileNotFoundError:
        return None
    if FIELD not in state:
        return None
    ref = state[FIELD]
    need(task_id==ref.get('identity',{}).get('task_id'),'submit_task_changed')
    _,_,_,meta = original(worker,task,ref)
    expected = worker._ensure_autonomy_result_fields(task_id,status,summary,details or {})
    need((status,summary,expected)==(meta['payload']['status'],meta['payload']['summary'],meta['payload']['details']),
         'submit_result_body_changed')
    return deliver(worker,task,ref)


def submit_active(worker,task_id,status,summary,details,task):
    try:
        return _submit_active(worker,task_id,status,summary,details,task)
    except (ValueError,OSError,KeyError,TypeError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:submit_custody_held') from None


def _flush_managed(worker,path):
    # No foreign path or unmarked legacy result is promoted into this protocol.
    try:
        raw,meta = lifecycle.read_result(path)
    except (FileNotFoundError,ValueError):
        return False
    if meta.get('active_state_schema')!=SCHEMA:
        return False
    state = read_state(worker)
    bound = meta.get('identity',{})
    need(identity(worker,state.get('task'))==bound,'orphan_result_requires_original_task')
    root,route = directory(worker,bound['task_id'])
    need(Path(path)==root/filename(bound),'flusher_original_route')
    ref = reference(raw,bound,route)
    if FIELD in state:
        need(state[FIELD]==ref,'flusher_state_reference')
    deliver(worker,state['task'],ref)
    return True


def flush_managed(worker,path):
    try:
        return _flush_managed(worker,path)
    except (ValueError,OSError,KeyError,TypeError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:flusher_custody_held') from None


def require_clearable(worker):
    try:
        state = read_state(worker)
    except FileNotFoundError:
        return
    if FIELD not in state:
        return
    pending,store,raw,meta = original(worker,state.get('task'),state[FIELD])
    receipt = decode(read(store/'settled.json',MAX_STATE))
    need(receipt.get('original_sha256')==digest(raw),'clear_original_ACK_required')
    lifecycle.require_result_ack(receipt.get('reply'),meta['payload'])
    need(not pending.exists(),'pending_result_retained')


def guard_clear(worker,original_guard):
    try:
        original_guard(worker)
        require_clearable(worker)
    except (ValueError,OSError):
        worker._active_state_recovery_held = True
        raise StateCustodyError('active_result:original_clear_custody_held') from None
