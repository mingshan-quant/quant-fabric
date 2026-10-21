"""Versioned compatibility with original small control/result custody only.

No D business payload is copied here, and no old reservation is completed,
refunded or cleared. Real original lifecycle ACK remains the only new-task ACK.
"""
from copy import deepcopy
import hashlib
import os
from pathlib import Path, PureWindowsPath
import stat
import sys
from . import contract, qualified

CONTROL_LAYOUT = {
    'config_path':r'C:\quant-fabric\workers\local-01\worker_config.local-01.json',
    'config_bytes':1664,
    'config_sha256':'2160f8e4c11f6df7d9f081a06adae51f789a10ec9be494eeb2d6dd07119732ec',
    'work_dir':r'C:\quant-fabric\workers\local-01\work',
    'outbox_policy':'ABSENT_ORIGINAL_DOT_OUTBOX_DERIVED_IN_ACTUAL_PROCESS',
    'scope_source_ref':{
        'path':'MAIN_SMALL_C_CONTROL_SOURCE_SCOPE_DECISION_R2.json','bytes':4685,
        'sha256':'c1deda656b14de4e6255f811457965fae0461f7aa70d9d87d5012be13b73c510'}}
_LAYOUT_CAPTURE = None
MAX_CONTROL = 8192
MARKER = 'owned_leaf_execution_v2'
RETAINED = 'owned_leaf_retained_legacy_obligation_v2'
POSITIVE = 'original_finite_positive_D_initialization_reservation_v1'


def selected(params):
    from . import probe
    return contract.selected(params) or probe.selected_params(params)


def validate_task_data(task):
    from . import probe
    return probe.validate_task_data(task) if probe.selected_params(task.get('params')) else contract.validate_task_data(task)


def layout(worker):
    global _LAYOUT_CAPTURE
    contract.need(os.name == 'nt' and type(CONTROL_LAYOUT) is dict and set(CONTROL_LAYOUT) ==
        {'config_path','config_bytes','config_sha256','work_dir','outbox_policy','scope_source_ref'},
        'ACTUAL_ORIGINAL_C_CONTROL_LAYOUT_MISSING')
    contract.source_ref(CONTROL_LAYOUT['scope_source_ref'])
    module = sys.modules[type(worker).__module__]
    qualified.module(module)
    contract.need(type(worker) is vars(module).get('LocalWorker') and
        worker.node_id == 'local-01' and worker._instance_lock_handle is not None
        and not worker._instance_lock_handle.closed, 'ACTUAL_ORIGINAL_WORKER_CONTROL_OWNER')
    contract.need(str(worker.config_path) == CONTROL_LAYOUT['config_path'] and
        worker.config.get('work_dir') == CONTROL_LAYOUT['work_dir'] and
        str(worker.work_dir) == CONTROL_LAYOUT['work_dir'] and
        worker._active_task_state_path == worker.work_dir/'active_task_state.json',
        'ORIGINAL_FIXED_C_CONFIG_AND_ACTIVE_PATH')
    # Inspect no secret values. The existing private config is read only for
    # its immutable whole identity; no bytes or parsed token leave this call.
    qualified._read(Path(worker.config_path).absolute(),CONTROL_LAYOUT['config_bytes'],
                    CONTROL_LAYOUT['config_sha256'])
    contract.need('outbox_dir' not in worker.config and
        CONTROL_LAYOUT['outbox_policy'] == 'ABSENT_ORIGINAL_DOT_OUTBOX_DERIVED_IN_ACTUAL_PROCESS'
        and worker.outbox_dir == Path('./outbox') and
        worker.result_outbox_dir == worker.outbox_dir/'results',
        'ORIGINAL_ABSENT_OUTBOX_KEY_AND_SOURCE_DEFAULT')
    cwd = Path.cwd().absolute()
    result = Path(worker.result_outbox_dir).absolute()
    captures = []
    for path in (cwd,Path(worker.work_dir).absolute(),result):
        contract.need(PureWindowsPath(str(path)).drive.upper() == 'C:' and
            path.resolve(strict=True) == path, 'ORIGINAL_EXISTING_C_CONTROL_DIRECTORY')
        for part in (path,*path.parents):
            value = part.lstat()
            contract.need(not stat.S_ISLNK(value.st_mode) and
                not getattr(value,'st_file_attributes',0) & 0x400,
                'ORIGINAL_CONTROL_NO_ALIAS')
        value = path.lstat()
        contract.need(stat.S_ISDIR(value.st_mode),'EXISTING_CONTROL_DIRECTORY_ONLY')
        captures.append((str(path),value.st_dev,value.st_ino))
    observed = (worker,worker._runtime_instance_id,tuple(captures))
    if _LAYOUT_CAPTURE is None:
        _LAYOUT_CAPTURE = observed
    contract.need(_LAYOUT_CAPTURE == observed,'ACTUAL_C_CONTROL_CWD_OR_OBJECT_CHANGED')
    qualified.module(sys.modules[__name__])
    return dict(CONTROL_LAYOUT,active_task_state_path=str(worker._active_task_state_path),
                result_outbox_dir=str(result),runtime_cwd=str(cwd))


def selected_state(worker, task_id=None):
    from qf_active_state_results import read_state
    try:
        state = read_state(worker)
    except FileNotFoundError:
        return None
    task = state.get('task')
    if type(task) is not dict or not selected(task.get('params')):
        return None
    if task_id is not None:
        contract.need(task['task_id'] == task_id, 'SAME_ORIGINAL_CONTROL_TASK')
    validate_task_data(task)
    layout(worker)
    return state


def permits_result_directory(worker, task_id):
    return selected_state(worker,task_id) is not None


def check_result_payload(worker, payload):
    state = selected_state(worker,payload.get('task_id'))
    if state is None:
        return False
    import qf_worker_lifecycle as lifecycle
    check_original_queue_raw(worker,state['task'],lifecycle._encoded(payload))
    contract.need(len(lifecycle._encoded(payload)) <= 7168,
                  'SMALL_PAYLOAD_LEAVES_ORIGINAL_QUEUE_ENVELOPE_ROOM')
    return True


def pending_original_result(worker, task_id):
    state = selected_state(worker,task_id)
    if state is None:
        return None
    import qf_worker_lifecycle as lifecycle
    matches = list(Path(worker.result_outbox_dir).glob('pending_result_'+task_id+'_*.json'))
    contract.need(len(matches) <= 1024,'ORIGINAL_TASK_QUEUE_NAME_BOUND')
    for path in matches:
        raw, meta = lifecycle.read_result(path)
        check_original_queue_raw(worker,state['task'],raw)
        contract.need(meta['payload'].get('task_id') == task_id,
                      'ORIGINAL_TASK_QUEUE_IDENTITY')
    return bool(matches)


def _ack_name(task):
    return 'owned-v2-ack-'+contract.digest({k:task[k] for k in
        ('task_id','claim_id','worker_generation')})+'.json'


def note_original_ack(worker, payload, reply):
    """Called by the ORIGINAL real-ACK callback, never by a task or selector."""
    from qf_active_state_results import read_state
    import qf_worker_lifecycle as lifecycle
    state = read_state(worker)
    task = state.get('task') or {}
    if not selected(task.get('params')):
        return False
    validate_task_data(task); layout(worker)
    module = sys.modules[type(worker).__module__]
    qualified.module(module)
    frame = sys._getframe(1)
    method = vars(type(worker)).get('_research_note_ack')
    contract.need(method is not None and frame.f_code is method.__code__ and
        frame.f_globals is vars(module) and frame.f_locals.get('self') is worker,
        'ORIGINAL_REAL_ACK_CALLBACK_REQUIRED')
    lifecycle.require_result_ack(reply,payload)
    contract.need(all(payload.get(k) == task[k] for k in
        ('task_id','claim_id','worker_generation')), 'ORIGINAL_NEW_TASK_ACK_IDENTITY')
    record = dict(schema='owned_leaf_original_wire_ack_v2',
        identity={k:task[k] for k in ('task_id','claim_id','worker_generation')},
        params_sha256=contract.digest(task['params']),
        payload_sha256=contract.digest(payload),reply=deepcopy(reply))
    raw = lifecycle._encoded(record)
    contract.need(len(raw) <= MAX_CONTROL,'SMALL_ORIGINAL_ACK_ONLY')
    path = Path(worker.work_dir)/_ack_name(task)
    if path.exists():
        contract.need(__import__('qf_active_state_results').read(path,MAX_CONTROL) == raw,
                      'ORIGINAL_ACK_IMMUTABLE_CONFLICT')
    else:
        lifecycle._immutable(path,raw)
    return True


def queue_original_result(worker, payload, error):
    """The original queue algorithm and directory, explicit small v2 branch."""
    from qf_active_state_results import PreparedRecord,stage_in_original_queue
    import qf_worker_lifecycle as lifecycle
    state = selected_state(worker,payload.get('task_id'))
    if state is None:
        return None
    qualified.module(lifecycle)
    if type(error) is PreparedRecord:
        return stage_in_original_queue(worker,payload,error)
    task = state['task']
    contract.need(all(payload.get(k) == task[k] for k in
        ('task_id','claim_id','worker_generation','lease_token')),
        'SMALL_RESULT_ORIGINAL_CLAIM')
    from datetime import datetime,timezone
    stamp = datetime.now(timezone.utc).isoformat()
    raw = lifecycle._encoded(dict(kind='result',payload=payload,
        error=type(error).__name__,queued_at=stamp,attempts=0))
    check_original_queue_raw(worker,task,raw)
    return lifecycle.queue_result(Path(worker.result_outbox_dir),payload,error,stamp)


def flush_original_results(worker, directory):
    """Original lifecycle replay, no new queue or automatic computation retry."""
    import qf_worker_lifecycle as lifecycle
    from qf_active_state_results import flush_managed
    state = selected_state(worker)
    if state is None:
        return False
    layout(worker); qualified.module(lifecycle)
    contract.need(directory is None or Path(directory) == Path(worker.result_outbox_dir),
                  'ORIGINAL_SMALL_QUEUE_ONLY')
    from .transport import result_once
    from datetime import datetime,timezone
    for path in sorted(Path(worker.result_outbox_dir).glob('*.json')):
        if lifecycle.result_is_held(path):
            continue
        raw, meta = lifecycle.read_result(path)
        payload = meta['payload']
        if payload.get('task_id') != state['task']['task_id']:
            continue
        check_original_queue_raw(worker,state['task'],raw)
        if flush_managed(worker,path):
            continue
        try:
            reply = result_once(worker,payload)
            worker._research_note_ack(payload,reply)
            lifecycle.remove_acked_result(path,raw)
        except lifecycle.ResultConflict as error:
            lifecycle.hold_result(path,raw,error.reason,
                datetime.now(timezone.utc).isoformat())
        except Exception as error:
            lifecycle.record_retry(path,raw,meta,error,
                datetime.now(timezone.utc).isoformat())
    return True


def release_original_result(worker, task):
    """Only release this new task after actual wire ACK, never old D charge."""
    if not selected(task.get('params')):
        return None
    state = selected_state(worker,task['task_id'])
    contract.need(state is not None and state['task'] == task,
                  'RELEASE_SAME_ORIGINAL_NEW_TASK')
    if pending_original_result(worker,task['task_id']):
        return False
    import json
    import qf_worker_lifecycle as lifecycle
    from qf_active_state_results import read
    ack = json.loads(read(Path(worker.work_dir)/_ack_name(task),MAX_CONTROL))
    contract.need(ack.get('identity') == {k:task[k] for k in
        ('task_id','claim_id','worker_generation')} and
        ack.get('params_sha256') == contract.digest(task['params']),
        'RELEASE_ACTUAL_SAME_TASK_WIRE_ACK')
    lifecycle.require_result_ack(ack['reply'],{'task_id':task['task_id']})
    worker._write_active_task_state(task,'ACKED')
    worker._clear_active_task_state()
    worker.config['current_task'] = ''
    worker._current_claim_context = {}
    worker._write_runtime_identity('running')
    return True


def check_original_queue_raw(worker, task, raw):
    if not selected(task.get('params')):
        return
    layout(worker)
    validate_task_data(task)
    contract.need(type(raw) is bytes and 0 < len(raw) <= MAX_CONTROL,
                  'ONLY_BOUNDED_ORIGINAL_CONTROL_REFERENCES')
    # No copied result/trade array or byte archive, even when under the cap.
    import json
    value = json.loads(raw)
    forbidden = {'capsule_b64','trades','trade_cashflow_evidence','structured_backtest_result'}
    stack = [value]
    while stack:
        current = stack.pop()
        if type(current) is dict:
            contract.need(not forbidden.intersection(current), 'NO_BUSINESS_BODY_IN_C_CONTROL')
            stack.extend(current.values())
        elif type(current) is list:
            contract.need(len(current) <= 64, 'SMALL_CONTROL_LIST_BOUND')
            stack.extend(current)


def preserve(worker, payload):
    """Original state ABI; retain exact old obligation and attempt marker."""
    from qf_active_state_results import read_state
    try:
        before = read_state(worker)
    except FileNotFoundError:
        return payload
    value = deepcopy(payload)
    task = value.get('task') or {}
    old_task = before.get('task') or {}
    if selected(task.get('params')):
        layout(worker)
        for field in (POSITIVE,RETAINED):
            if field in before:
                contract.need(field not in value or value[field] == before[field],
                              'LEGACY_OBLIGATION_NEVER_REWRITTEN')
                value[field] = deepcopy(before[field])
        for marker in (MARKER,'owned_interpreter_probe_execution_v1'):
            if marker in before and task.get('task_id') == old_task.get('task_id'):
                if marker not in value:
                    value[marker] = deepcopy(before[marker])
    return value


def clear_after_original_ack(worker):
    """Return False for legacy; new mode retains an immutable legacy preimage."""
    from qf_active_state_results import read_state,require_clearable,read,MAX_STATE
    import qf_worker_lifecycle as lifecycle
    try:
        state = read_state(worker)
    except FileNotFoundError:
        return False
    if state.get('phase') == 'IDLE_WITH_RETAINED_LEGACY_OBLIGATION_V2':
        layout(worker)
        ref = state.get(RETAINED)
        contract.need(type(ref) is dict and POSITIVE in state and
            ref['reservation_sha256'] == contract.digest(state[POSITIVE]),
            'RETAINED_IDLE_LEGACY_OBLIGATION_CHANGED')
        raw = read(Path(worker.work_dir)/ref['preimage_filename'],MAX_STATE)
        contract.need(len(raw) == ref['preimage_bytes'] and hashlib.sha256(raw).hexdigest() ==
            ref['preimage_sha256'], 'RETAINED_LEGACY_PREIMAGE_CHANGED')
        return True
    if not selected((state.get('task') or {}).get('params')):
        return False
    layout(worker)
    contract.need(state.get('phase') == 'ACKED', 'ACTUAL_NEW_TASK_ACK_REQUIRED')
    require_clearable(worker)  # ORIGINAL settled.json + real wire ACK checks.
    ack = __import__('json').loads(read(Path(worker.work_dir)/_ack_name(state['task']),MAX_CONTROL))
    contract.need(ack.get('schema') == 'owned_leaf_original_wire_ack_v2' and
        ack.get('identity') == {k:state['task'][k] for k in
            ('task_id','claim_id','worker_generation')} and
        ack.get('params_sha256') == contract.digest(state['task']['params']),
        'ACTUAL_ORIGINAL_ACK_FILE_REQUIRED')
    lifecycle.require_result_ack(ack['reply'],{'task_id':state['task']['task_id']})
    if POSITIVE not in state:
        return False
    raw = read(worker._active_task_state_path,MAX_STATE)
    ref = state.get(RETAINED)
    if ref is None:
        filename = 'active_task_state.owned-v2-retained-'+hashlib.sha256(raw).hexdigest()+'.json'
        path = Path(worker.work_dir)/filename
        if path.exists():
            contract.need(read(path,MAX_STATE) == raw,'ORIGINAL_RECOVERY_PREIMAGE_CONFLICT')
        else:
            lifecycle._immutable(path,raw)
        ref = dict(preimage_filename=filename,preimage_bytes=len(raw),
            preimage_sha256=hashlib.sha256(raw).hexdigest(),
            reservation_sha256=contract.digest(state[POSITIVE]),
            disposition='UNKNOWN_RETAINED_NO_RELEASE_OR_REFUND')
    else:
        original = read(Path(worker.work_dir)/ref['preimage_filename'],MAX_STATE)
        contract.need(len(original) == ref['preimage_bytes'] and
            hashlib.sha256(original).hexdigest() == ref['preimage_sha256'] and
            ref['reservation_sha256'] == contract.digest(state[POSITIVE]),
            'PRIOR_ORIGINAL_LEGACY_PREIMAGE_AND_RESERVATION')
    idle = dict(schema_version='worker_active_task_state_v1',node_id='local-01',
        runtime_instance_id=worker._runtime_instance_id,
        phase='IDLE_WITH_RETAINED_LEGACY_OBLIGATION_V2',task={},task_id='',task_type='',
        **{POSITIVE:deepcopy(state[POSITIVE]),RETAINED:deepcopy(ref)})
    contract.need(len(contract.encoded(idle)) <= MAX_STATE,'WHOLE_RETAINED_LEGACY_STATE_BOUND')
    lifecycle._atomic(worker._active_task_state_path,
        __import__('qf_active_state_results').encoded(idle))
    return True
