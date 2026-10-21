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
        from qf_r19_owned_cli_v2.control import permits_result_directory
        need(permits_result_directory(worker,task_id),'original_D_outbox_consumer_unavailable_no_C_fallback')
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
    from qf_r19_owned_cli_v2.control import check_original_queue_raw
    check_original_queue_raw(worker,task,raw)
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
    if LEGACY_FIELD in previous:
        value = _legacy_prepare(worker, previous, value)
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
    try:
        active = read_state(worker)
    except FileNotFoundError:
        active = {}
    if LEGACY_FIELD in active:
        worker._active_state_recovery_held = True
        return _legacy_deliver(worker, task, ref, active)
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
        _invalidate_legacy_latch(worker)
        raise StateCustodyError('active_result:flusher_custody_held') from None


def require_clearable(worker):
    try:
        state = read_state(worker)
    except FileNotFoundError:
        return
    if LEGACY_FIELD in state:
        _legacy_resume(worker, state)
        need(ACK_FIELD in state, 'legacy_clear_requires_original_canonical_reconciliation')
        _, legacy_store, _, _ = original(worker, state['task'], state[FIELD])
        need(read(legacy_store / 'legacy-ack-consumed.json', MAX_STATE) == lifecycle._encoded(state[ACK_FIELD]),
             'legacy_original_ACK_callbacks_required')
        legacy_pending, _, _, _ = original(worker, state['task'], state[FIELD])
        need(not legacy_pending.exists(), 'pending_result_retained')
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


# Recovery-only legacy envelope. Ordinary read_state/write remain 512KiB.
MAX_LEGACY_INLINE = 4 * 1024 * 1024
LEGACY_FIELD = 'legacy_inline_migration_v1'
LEGACY_SCHEMA = 'worker_legacy_inline_migration_v1'
RESERVATION_FIELD = 'original_finite_positive_D_initialization_reservation_v1'


def _legacy_backup(path, sha):
    return Path(path).with_name('active_task_state.legacy-inline-' + sha + '.json')


def _legacy_shape(worker, raw):
    need(MAX_STATE < len(raw) <= MAX_LEGACY_INLINE, 'legacy_inline_size')
    state = decode(raw)
    try:
        normalized = encoded(state)
    except UnicodeError:
        raise StateCustodyError('active_result:legacy_valid_UTF8_values') from None
    need(len(normalized) <= MAX_LEGACY_INLINE, 'legacy_normalized_size')
    need(state.get('schema_version') == 'worker_active_task_state_v1'
         and state.get('node_id') == worker.node_id == 'local-01'
         and state.get('phase') in {'COMMITTING', 'RESULT_QUEUED'},
         'legacy_inline_schema_node_phase')
    need(FIELD not in state and LEGACY_FIELD not in state, 'legacy_inline_only_no_reference')
    task = state.get('task')
    bound = identity(worker, task)
    need(type(task.get('task_type')) is str and bool(task['task_type'])
         and state.get('task_type') == task['task_type'], 'legacy_original_task_type')
    need(state.get('task_id') == bound['task_id']
         and type(task.get('lease_token')) is str and bool(task['lease_token']),
         'legacy_original_task_claim_generation_lease')
    need(type(state.get('runtime_instance_id')) is str and bool(state['runtime_instance_id']),
         'legacy_original_runtime_identity')
    record = state.get('result_record')
    need(type(record) is dict and type(record.get('details')) is dict
         and type(record.get('status')) is str and bool(record['status']),
         'legacy_complete_inline_result')
    need(not record.get('restart_after_result') and not record.get('supervisor_restart_after_result'),
         'legacy_restart_mode_requires_original_handoff_recovery')
    need('result_status' not in state or state['result_status'] == record['status'],
         'legacy_result_status_consistent')
    if RESERVATION_FIELD in state:
        retained = state[RESERVATION_FIELD]
        need(type(retained) is dict and retained.get('schema') == RESERVATION_FIELD,
             'legacy_unknown_reservation_record_retained')
    return state


def _legacy_record_matches(meta, record):
    expected_record = deepcopy(record)
    details = expected_record.pop('details')
    payload = meta.get('payload') or {}
    need(meta.get('result_record') == expected_record
         and payload.get('status') == record['status']
         and payload.get('summary') == record.get('summary', ''),
         'legacy_original_result_fields_retained')
    # The original queue may add autonomy defaults, but never replace any old
    # detail/evidence/lease/cost value. The raw full preimage is also retained.
    actual = payload.get('details')
    need(type(actual) is dict and all(k in actual and actual[k] == v for k, v in details.items()),
         'legacy_original_details_retained')


def _legacy_state_matches(current, old, ref, marker):
    expected = deepcopy(old)
    expected.pop('result_record')
    expected[FIELD] = ref
    expected[LEGACY_FIELD] = marker
    for key in ('restored_at', 'restored_by_runtime_instance_id'):
        if key in current:
            expected[key] = current[key]
    need(current == expected, 'legacy_metadata_exact_preimage_retained')


def _legacy_resume(worker, state):
    marker = state.get(LEGACY_FIELD)
    need(type(marker) is dict and set(marker) == {
        'schema', 'status', 'preimage_sha256', 'preimage_bytes', 'backup_filename'},
        'legacy_migration_marker_shape')
    need(marker['schema'] == LEGACY_SCHEMA and marker['status'] == 'HELD_UNKNOWN'
         and type(marker['preimage_sha256']) is str
         and re.fullmatch('[0-9a-f]{64}', marker['preimage_sha256']) is not None
         and type(marker['preimage_bytes']) is int
         and MAX_STATE < marker['preimage_bytes'] <= MAX_LEGACY_INLINE,
         'legacy_migration_marker_bounds')
    path = Path(worker._active_task_state_path)
    backup = _legacy_backup(path, marker['preimage_sha256'])
    need(marker['backup_filename'] == backup.name, 'legacy_backup_path_derived_not_supplied')
    raw = read(backup, marker['preimage_bytes'])
    need(len(raw) == marker['preimage_bytes'] and digest(raw) == marker['preimage_sha256'],
         'legacy_backup_preimage_hash')
    old = _legacy_shape(worker, raw)
    need(type(state.get(FIELD)) is dict and state.get('task') == old['task'],
         'legacy_original_task_exact')
    _, store, _, meta = original(worker, old['task'], state[FIELD])
    _legacy_record_matches(meta, old['result_record'])
    if ACK_FIELD in state:
        proof = _legacy_verified_ack(worker, state, old, store, meta)
        _legacy_reconciled_shape(worker, state, old, state[FIELD], marker, proof)
    else:
        _legacy_state_matches(state, old, state[FIELD], marker)
    need((store / 'hold.json').exists(), 'legacy_unknown_hold_must_remain')
    decode(read(store / 'hold.json', MAX_STATE))
    _legacy_hold(worker, marker['preimage_sha256'])
    return state


def _legacy_cas(worker, before, payload):
    # Same cooperative single-instance/state-lock CAS pattern as original D
    # retention; no claim of atomic compare-exchange against foreign writers.
    need(read(worker._active_task_state_path, MAX_LEGACY_INLINE) == before,
         'legacy_state_preimage_CAS')
    raw = encoded(payload)
    need(len(raw) <= MAX_STATE, 'legacy_compacted_metadata_bound')
    lifecycle._atomic(worker._active_task_state_path, raw)
    need(read(worker._active_task_state_path, MAX_STATE) == raw,
         'legacy_state_post_write_readback')


def _migrate_legacy_inline(worker, raw):
    state = _legacy_shape(worker, raw)
    _legacy_hold(worker, digest(raw))
    path = Path(worker._active_task_state_path)
    task = state['task']
    pending, store, bound, route = paths(worker, task)
    before_sha = digest(raw)
    backup = _legacy_backup(path, before_sha)
    marker = dict(schema=LEGACY_SCHEMA, status='HELD_UNKNOWN',
                  preimage_sha256=before_sha, preimage_bytes=len(raw),
                  backup_filename=backup.name)
    payload = deepcopy(state)
    record = payload.pop('result_record')
    # Bound ALL retained metadata before any write. The real ref has fixed
    # hash lengths and a <=16MiB decimal byte count, so this is conservative.
    probe = reference(b'x', bound, route)
    probe['size_bytes'] = lifecycle.MAX_RESULT_BYTES
    payload[FIELD] = probe
    payload[LEGACY_FIELD] = marker
    need(len(encoded(payload)) <= MAX_STATE, 'legacy_compacted_metadata_bound')
    lifecycle._plain(store)
    hold = store / 'hold.json'
    if hold.exists():
        prior = decode(read(hold, MAX_STATE))
        if prior.get('schema') == LEGACY_SCHEMA:
            need(prior == dict(marker, identity=bound), 'legacy_existing_hold_preimage')

    # Preserve exact old UTF8 bytes in the SAME state directory, before even
    # the original result custody directory is created. Never delete this.
    lifecycle._immutable(backup, raw)
    need(read(backup, len(raw)) == raw, 'legacy_backup_exact_readback')
    need(read(path, MAX_LEGACY_INLINE) == raw, 'legacy_state_preimage_CAS')
    lifecycle._plain(store)
    store.mkdir(parents=True, exist_ok=True)
    lifecycle._sync_dir(store.parent)
    if hold.exists():
        prior = decode(read(hold, MAX_STATE))
        if prior.get('schema') == LEGACY_SCHEMA:
            need(prior == dict(marker, identity=bound), 'legacy_existing_hold_preimage')
        # An old fence/UNKNOWN hold is never interpreted as permission to send.
    else:
        lifecycle._immutable(hold, lifecycle._encoded(dict(marker, identity=bound)))
    hold_raw = read(hold, MAX_STATE)

    # Enter the original controlled parent queue, original D route and exact
    # PreparedRecord custody path. No direct result POST/evidence upload here.
    ref = stage(worker, task, record)
    _, actual_store, _, meta = original(worker, task, ref)
    need(actual_store == store, 'legacy_same_original_custody_directory')
    _legacy_record_matches(meta, record)
    payload[FIELD] = ref
    need(read(hold, MAX_STATE) == hold_raw, 'legacy_original_hold_retained')
    need(read(backup, len(raw)) == raw, 'legacy_backup_exact_readback')
    _legacy_cas(worker, raw, payload)
    return _legacy_resume(worker, payload)


def restore_state(worker):
    """Only startup restore selects the bounded old-inline migration branch.

    Original run() owns the instance lock before calling its restore method.
    A migration is byte-preserving local custody preparation, NOT wire/lease
    settlement. All incomplete/uncertain outcomes remain HELD across restart.
    """
    lock = worker._research_d_state_lock
    if not lock.acquire(timeout=1):
        worker._active_state_recovery_held = True
        need(False, 'legacy_original_state_lock_busy')
    try:
        path = Path(worker._active_task_state_path)
        need(path == Path(worker.work_dir) / 'active_task_state.json',
             'legacy_exact_active_state_path')
        lifecycle._plain(path)
        size = path.stat().st_size
        if size <= MAX_STATE:
            state = read_state(worker)
            return _legacy_resume(worker, state) if LEGACY_FIELD in state else state
        handle = getattr(worker, '_instance_lock_handle', None)
        need(handle is not None and not handle.closed, 'legacy_original_instance_lock_required')
        need(size <= MAX_LEGACY_INLINE, 'legacy_inline_size')
        return _migrate_legacy_inline(worker, read(path, MAX_LEGACY_INLINE))
    except FileNotFoundError:
        if path.exists():
            worker._active_state_recovery_held = True
        raise
    except BaseException:
        worker._active_state_recovery_held = True
        raise
    finally:
        lock.release()

# No live receipt is fabricated here. Main may late-bind ONLY a proof produced
# by the fixed read-only canonical extractor, independently checked with its
# original native readback, into this source-owned release data literal.
CANONICAL_ACCEPTANCES = {'observer-organ-v7_asset_data_covera-eth_usdt_usd-20261015-000537': {'API_source_sha256': '9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba', 'authenticated_scope': 'node_bound', 'commit_seq': 7994, 'commit_sha256': 'cc5f158679fb002e8521fd57adc883cb3f83a816d82ac2cf2e0edfe4637f89c9', 'identity': {'claim_id': 'edb6634232154581b9cd1278e0918840', 'input_sha256': 'ca64bdd3040f8ee548c9c2d8cecdde6bd76c94ff4cc9b2312877e6b1b95cf418', 'node_id': 'local-01', 'task_id': 'observer-organ-v7_asset_data_covera-eth_usdt_usd-20261015-000537', 'worker_generation': '622542fff5f34e3ea150884fd069ff6a'}, 'lease_token_sha256': '8bc403c7962d5de3d1449de755d266feaa5e822799695edd5295e98cb91ca9e6', 'producer_attestation_sha256': 'ac0bdadccc6b0dfbee0af679a8756fc8885bf0463b99c35140a32ae012327f93', 'producer_attestation_status': 'VERIFIED', 'result_envelope_sha256': 'cad25149c79cae3954a9cd1f1205b5ea207ee3e8683c2ce7d4d1b624deb94b6d', 'result_fence_status': 'lease_fence_match', 'result_id': 'result:39b735bebe2a2fb087a3f2cd533fb914891128de311fc268454ea571c16e17fc', 'result_projection_sha256': 'b6d9dba33208a863cf2b2cbb8bead497c3a377eb666b9d81d4d65222bdd56f66', 'schema': 'original_canonical_result_acceptance_v1', 'status': 'success', 'task_projection_sha256': '768f6d22c9c29dbebce81a7182ef5d315ab0563bfcc35a8b319cf588b7f45c65'}}
ACK_FIELD = 'legacy_inline_ack_reconciliation_v2'
ACK_SCHEMA = 'worker_legacy_same_original_ACK_v2'


class _LegacyLatch:
    def __init__(self, worker, preimage):
        self.worker = worker
        self.preimage = preimage
        self.generation = worker._runtime_instance_id
        self.preexisting = bool(getattr(worker, '_active_state_recovery_held', False))
        self.later_hold = False


def _invalidate_legacy_latch(worker):
    # Original flusher catches this refusal and continues. Its new custody
    # hold must survive successful release of the selected legacy task.
    latch = getattr(worker, '_legacy_inline_source_latch', None)
    if type(latch) is _LegacyLatch:
        need(latch.worker is worker and latch.generation == worker._runtime_instance_id,
             'legacy_source_latch_changed')
        latch.later_hold = True


def _legacy_hold(worker, preimage):
    latch = getattr(worker, '_legacy_inline_source_latch', None)
    if latch is None:
        need(not getattr(worker, '_running', False)
             and getattr(worker, '_heartbeat_thread', None) is None,
             'legacy_restore_before_threads_required')
        latch = _LegacyLatch(worker, preimage)
        worker._legacy_inline_source_latch = latch
    need(type(latch) is _LegacyLatch and latch.worker is worker
         and latch.preimage == preimage and latch.generation == worker._runtime_instance_id,
         'legacy_source_latch_changed')
    worker._active_state_recovery_held = True


def _envelope_hash(payload):
    # Exact current9861 result_envelope_hash: lease credential excluded.
    value = {k: payload[k] for k in ('node_id', 'task_id', 'status', 'summary',
                                    'details', 'claim_id', 'worker_generation')}
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), allow_nan=False).encode('utf-8'))


def _canonical_binding(worker, state, meta):
    """Only source-literal accepted proof, never caller data or a new endpoint."""
    bound = state[FIELD]['identity']
    proof = CANONICAL_ACCEPTANCES.get(bound['task_id'])
    need(type(proof) is dict and proof.get('schema') == 'original_canonical_result_acceptance_v1',
         'legacy_canonical_source_binding_missing')
    need(proof.get('identity') == bound
         and proof.get('lease_token_sha256') == digest(meta['payload']['lease_token'].encode('utf-8'))
         and proof.get('result_envelope_sha256') == _envelope_hash(meta['payload'])
         and proof.get('status') == meta['payload']['status']
         and proof.get('result_fence_status') == 'lease_fence_match'
         and proof.get('producer_attestation_status') == 'VERIFIED'
         and proof.get('authenticated_scope') == 'node_bound'
         and proof.get('API_source_sha256') == '9861abdc43e0042c0dcbfa2a2923dbef095164f05647ca7153e1dd534cc3beba',
         'legacy_canonical_original_binding')
    for key in ('commit_sha256', 'result_projection_sha256', 'task_projection_sha256',
                'producer_attestation_sha256'):
        need(type(proof.get(key)) is str and re.fullmatch('[0-9a-f]{64}', proof[key]),
             'legacy_canonical_proof_identity')
    need(type(proof.get('commit_seq')) is int and proof['commit_seq'] > 0,
         'legacy_canonical_commit')
    # Compare runtime literal with immutable source member and its qualified
    # installed manifest. A mutable caller dictionary is not a new authority.
    import ast
    module = Path(__file__).absolute()
    module_raw = read(module, 256 * 1024)
    assignments = [n for n in ast.parse(module_raw).body if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'CANONICAL_ACCEPTANCES' for t in n.targets)]
    need(len(assignments) == 1 and ast.literal_eval(assignments[0].value) == CANONICAL_ACCEPTANCES,
         'legacy_canonical_literal_changed')
    installed = decode(read(module.parent / 'worker_release_manifest.json', 256 * 1024))
    rows = [x for x in installed.get('files', []) if x.get('path') == module.name]
    need(len(rows) == 1 and rows[0].get('size_bytes') == len(module_raw)
         and rows[0].get('sha256') == digest(module_raw), 'legacy_installed_proof_source_changed')
    return {'kind': 'original_canonical_source_literal', 'proof_sha256': digest(lifecycle._encoded(proof)),
            'reply': {'status': 'received', 'task_id': bound['task_id'],
                      'idempotent': True, 'canonical_reconciliation': True}}


def _legacy_evidence(worker, state, old, store, meta):
    ref, marker = state[FIELD], state[LEGACY_FIELD]
    payload = meta['payload']
    need(payload.get('lease_token') == old['task']['lease_token'], 'legacy_original_lease_retained')
    # Only our exact legacy hold; a foreign fence/UNKNOWN is never released.
    hold_raw = read(store / 'hold.json', MAX_STATE)
    need(decode(hold_raw) == dict(marker, identity=ref['identity']),
         'legacy_foreign_hold_requires_original_reconciliation')
    try:
        settled_raw = read(store / 'settled.json', MAX_STATE)
    except FileNotFoundError:
        settled_raw = None
    if settled_raw is not None:
        receipt = decode(settled_raw)
        need(set(receipt) == {'status', 'task_id', 'original_sha256', 'reply'}
             and receipt['status'] == 'received'
             and receipt['task_id'] == ref['identity']['task_id']
             and receipt['original_sha256'] == ref['sha256'], 'legacy_original_settled_shape_or_hash')
        lifecycle.require_result_ack(receipt['reply'], payload)
    # Even idempotent:false carries no remote fence/claim/body hash. A local
    # old lease_fencing_required flag cannot certify the Hub CURRENT flag.
    # Require original canonical proof for this legacy qualified transition.
    accepted = _canonical_binding(worker, state, meta)
    result = {'schema': ACK_SCHEMA, 'identity': deepcopy(ref['identity']),
              'reference_sha256': ref['sha256'], 'legacy_preimage_sha256': marker['preimage_sha256'],
              'legacy_preimage_bytes': marker['preimage_bytes'], 'hold_sha256': digest(hold_raw),
              'result_envelope_sha256': _envelope_hash(payload), **accepted}
    need(len(encoded(result)) <= MAX_STATE, 'legacy_ACK_metadata_bound')
    return result


def _legacy_verified_ack(worker, state, old, store, meta):
    proof = _legacy_evidence(worker, state, old, store, meta)
    need(state.get(ACK_FIELD) == proof
         and read(store / 'legacy-ack-adopted.json', MAX_STATE) == lifecycle._encoded(proof),
         'legacy_ACK_adoption_CAS_required')
    return proof


def _legacy_reconciled_shape(worker, current, old, ref, marker, proof):
    expected = deepcopy(old); expected.pop('result_record')
    expected.update({FIELD: ref, LEGACY_FIELD: marker, ACK_FIELD: proof})
    phase = current.get('phase')
    need(phase in {'COMMITTING', 'RESULT_QUEUED', 'ACKED', 'WAITING_HANDOFF', 'WAITING_SUPERVISOR_RESTART'},
         'legacy_reconciled_phase')
    record = old['result_record']
    if phase == 'WAITING_HANDOFF':
        need(record.get('restart_after_result') is True, 'legacy_handoff_not_original')
    if phase == 'WAITING_SUPERVISOR_RESTART':
        need(record.get('supervisor_restart_after_result') is True, 'legacy_supervisor_not_original')
    for key in ('restored_at', 'restored_by_runtime_instance_id', 'updated_at', 'acknowledged_at'):
        if key in current:
            need(type(current[key]) is str and 0 < len(current[key]) <= 256, 'legacy_phase_metadata_bound')
            expected[key] = current[key]
    expected['phase'] = phase
    if current.get('runtime_instance_id') != old.get('runtime_instance_id'):
        need(current.get('runtime_instance_id') == worker._runtime_instance_id, 'legacy_runtime_changed')
        expected['runtime_instance_id'] = current['runtime_instance_id']
    if 'result_response' in current and current.get('result_response') != old.get('result_response'):
        need(current['result_response'] == proof['reply'], 'legacy_result_response_not_qualified')
        expected['result_response'] = current['result_response']
    if 'activation_pending' in current:
        need(current['activation_pending'] is bool(record.get('activation_pending')),
             'legacy_activation_not_original')
        expected['activation_pending'] = current['activation_pending']
    need(current == expected, 'legacy_reconciled_preimage_metadata_changed')


def reconcile_recorded_ack_if_available(worker, state):
    """Reachable once at startup for both COMMITTING and RESULT_QUEUED.

    No new POST. Missing evidence leaves the exact migrated HOLD. Existing
    evidence is consumed by the original submit/release callbacks after restore.
    """
    if LEGACY_FIELD not in state:
        return state
    with worker._research_d_state_lock:
        _legacy_resume(worker, state)
        raw_before = read(worker._active_task_state_path, MAX_STATE)
        need(decode(raw_before) == state, 'legacy_reconcile_state_CAS')
        old_raw = read(_legacy_backup(worker._active_task_state_path,
                        state[LEGACY_FIELD]['preimage_sha256']), state[LEGACY_FIELD]['preimage_bytes'])
        old = _legacy_shape(worker, old_raw)
        _, store, _, meta = original(worker, old['task'], state[FIELD])
        try:
            proof = _legacy_evidence(worker, state, old, store, meta)
        except StateCustodyError as error:
            if str(error) == 'active_result:legacy_canonical_source_binding_missing':
                return state
            raise
        lifecycle._immutable(store / 'legacy-ack-adopted.json', lifecycle._encoded(proof))
        value = deepcopy(state); value[ACK_FIELD] = proof
        # Original resume consumes COMMITTING. This is a receipt-only change,
        # backed by a durable exact proof, never permission to rerun the engine.
        if value['phase'] == 'RESULT_QUEUED': value['phase'] = 'COMMITTING'
        _legacy_cas(worker, raw_before, value)
        return _legacy_resume(worker, value)


def _legacy_prepare(worker, previous, value):
    _legacy_resume(worker, previous)
    if ACK_FIELD not in previous:
        need(FIELD not in value or value[FIELD] == previous[FIELD], 'reference_overwrite')
        need(LEGACY_FIELD not in value or value[LEGACY_FIELD] == previous[LEGACY_FIELD], 'legacy_marker_overwrite')
        value[LEGACY_FIELD] = deepcopy(previous[LEGACY_FIELD]); value[FIELD] = deepcopy(previous[FIELD])
        old = _legacy_shape(worker, read(_legacy_backup(worker._active_task_state_path,
                previous[LEGACY_FIELD]['preimage_sha256']), previous[LEGACY_FIELD]['preimage_bytes']))
        _legacy_state_matches(value, old, value[FIELD], value[LEGACY_FIELD])
        return value
    # Preserve every old financial/lease/reservation/evidence field. Only the
    # original same-task phase metadata may evolve after qualified acceptance.
    merged = deepcopy(previous); merged.update(value)
    need(merged.get(FIELD) == previous[FIELD] and merged.get(LEGACY_FIELD) == previous[LEGACY_FIELD]
         and merged.get(ACK_FIELD) == previous[ACK_FIELD], 'legacy_proof_or_reference_overwrite')
    _legacy_resume(worker, merged)
    return merged


def _legacy_deliver(worker, task, ref, state):
    with worker._research_d_state_lock:
        state = reconcile_recorded_ack_if_available(worker, state)
        need(ACK_FIELD in state, 'legacy_delivery_requires_original_canonical_reconciliation')
        pending, store, raw, meta = original(worker, task, ref)
        need(task == state['task'] and ref == state[FIELD], 'legacy_delivery_exact_task_reference')
        old = _legacy_shape(worker, read(_legacy_backup(worker._active_task_state_path,
            state[LEGACY_FIELD]['preimage_sha256']), state[LEGACY_FIELD]['preimage_bytes']))
        proof = _legacy_verified_ack(worker, state, old, store, meta)
        from qf_host_handoff import note_ack
        note_ack(worker, meta['payload'], proof['reply'])
        worker._research_note_ack(meta['payload'], proof['reply'])
        if pending.exists(): lifecycle.remove_acked_result(pending, raw)
        lifecycle._immutable(store / 'legacy-ack-consumed.json', lifecycle._encoded(proof))
        return deepcopy(proof['reply'])


def finish_legacy_release(worker, task):
    """Clear only this startup's latch AFTER original release/clear succeeded."""
    latch = getattr(worker, '_legacy_inline_source_latch', None)
    if type(latch) is not _LegacyLatch: return
    with worker._research_d_state_lock:
        need(latch.worker is worker and latch.generation == worker._runtime_instance_id,
             'legacy_source_latch_changed')
        if Path(worker._active_task_state_path).exists(): return
        need(not worker.config.get('current_task') and not worker._current_claim_context
             and not getattr(worker, '_running', False)
             and getattr(worker, '_heartbeat_thread', None) is None,
             'legacy_original_release_not_complete')
        pending, store, _, _ = paths(worker, task)
        proof = decode(read(store / 'legacy-ack-consumed.json', MAX_STATE))
        need(proof['identity'] == identity(worker, task) and proof['legacy_preimage_sha256'] == latch.preimage
             and not pending.exists(), 'legacy_consumed_proof_required')
        # A pre-existing unrelated latch is not ours. D/financial UNKNOWN was
        # never cleared: original guard_clear must already have permitted clear.
        if not latch.preexisting and not latch.later_hold:
            worker._active_state_recovery_held = False
        del worker._legacy_inline_source_latch
