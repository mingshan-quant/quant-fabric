"""Bounded original evidence endpoint; no new transport or credential scheme."""
from copy import deepcopy
import hashlib
import json
from pathlib import PureWindowsPath
import sys
import types
from urllib.request import Request
from . import contract, qualified

MAX_ACK = 16384
CAPSULE_TYPE = 'freqtrade_typed_ft9_source_capsule_v2'


def result_once(worker, payload):
    """The original result protocol over a held original client generation."""
    import qf_resource_observer_custody_r6 as custody
    import qf_worker_lifecycle as lifecycle
    from .control import selected_state,check_result_payload
    state_value = selected_state(worker,payload.get('task_id'))
    contract.need(state_value is not None and check_result_payload(worker,payload),
                  'ORIGINAL_OWNED_RESULT_ONLY')
    task = state_value['task']
    contract.need(all(payload.get(k) == task[k] for k in
        ('task_id','claim_id','worker_generation','lease_token')), 'RESULT_SAME_CANONICAL_CLAIM')
    module = sys.modules[type(worker).__module__]
    for dependency in (sys.modules[__name__],module,custody,lifecycle):
        qualified.module(dependency)
    original = worker.client
    klass = vars(module).get('ApiClient')
    contract.need(type(original) is klass and set(vars(original)) == set(custody.FIELDS),
                  'ORIGINAL_RESULT_CLIENT')
    methods = tuple(vars(klass)[name] for name in custody.METHODS)
    with custody.LOCK:
        state = custody.state(worker)
        contract.need(not state.retiring and state.publishers == 0 and worker._running
            and worker._instance_lock_handle is not None and
            worker._instance_lock_handle.closed is False, 'ORIGINAL_RESULT_CUSTODY')
        generation = state.epoch
        fields = tuple(vars(original)[k] for k in custody.FIELDS)
        frozen = custody.FrozenClient(fields,methods)
        state.readers += 1
    try:
        contract.need(frozen.base_url.startswith('https://') and frozen.ssl_context is not None
            and frozen.ca_file, 'ORIGINAL_RESULT_PINNED_TLS')
        reply = lifecycle.post_result(frozen,payload)
        contract.need(custody.generation_current(worker,generation) and
            worker.client is original and tuple(vars(original)[k] for k in custody.FIELDS) == fields,
            'ORIGINAL_RESULT_GENERATION_CHANGED')
        return reply
    finally:
        with custody.LOCK:
            contract.need(state.readers > 0,'ORIGINAL_RESULT_READER_ACCOUNTING')
            state.readers -= 1


def readback(worker, payload):
    """Same original authenticated API, finite immutable transport generation."""
    import qf_resource_observer_custody_r6 as custody
    module = sys.modules[type(worker).__module__]
    for actual in (sys.modules[__name__],module,custody):
        qualified.module(actual)
    contract.need(type(worker) is vars(module).get('LocalWorker'), 'ACTUAL_WORKER_CLASS')
    original = worker.client
    klass = vars(module).get('ApiClient')
    contract.need(type(original) is klass and set(vars(original)) == set(custody.FIELDS),
                  'ORIGINAL_READBACK_CLIENT')
    methods = tuple(vars(klass)[name] for name in custody.METHODS)
    with custody.LOCK:
        state = custody.state(worker)
        contract.need(not state.retiring and state.publishers == 0 and worker._running
            and worker._instance_lock_handle is not None and
            worker._instance_lock_handle.closed is False, 'ORIGINAL_READBACK_CUSTODY')
        generation = state.epoch
        fields = tuple(vars(original)[k] for k in custody.FIELDS)
        client = custody.FrozenClient(fields,methods)
        state.readers += 1
    try:
        contract.need(client.base_url.startswith('https://') and client.ssl_context is not None
            and client.ca_file, 'ORIGINAL_READBACK_PINNED_TLS')
        raw = contract.encoded(payload)
        contract.need(0 < len(raw) <= 32768, 'READBACK_REQUEST_BOUND')
        url = client.base_url+'/api/task/deterministic-preengine'
        request = Request(url,data=raw,headers={'Authorization':'Bearer '+client.token,
            'Content-Type':'application/json'},method='POST')
        with client.open(request,timeout=15) as response:
            contract.need(response.status == 200 and response.geturl() == url,
                          'READBACK_STATUS_OR_REDIRECT')
            reply = response.read(65537)
        contract.need(0 < len(reply) <= 65536 and
            custody.generation_current(worker,generation) and worker.client is original and
            tuple(vars(original)[k] for k in custody.FIELDS) == fields,
            'READBACK_BOUND_OR_GENERATION_CHANGED')
        return json.loads(reply)
    finally:
        with custody.LOCK:
            contract.need(state.readers > 0, 'ORIGINAL_READBACK_READER_ACCOUNTING')
            state.readers -= 1


def upload(host, path, raw, evidence_type):
    """One wire attempt; immutable D source remains on loss/unknown ACK."""
    import qf_resource_observer_custody_r6 as custody
    worker, task = host.worker, host.task
    qualified.module(sys.modules[__name__])
    qualified.module(sys.modules[type(worker).__module__])
    qualified.module(custody)
    contract.need(host.check() and evidence_type in (CAPSULE_TYPE,'freqtrade_min_backtest')
        and type(raw) is bytes and 0 < len(raw) <= (6*1024**2 if
            evidence_type == CAPSULE_TYPE else 256*1024), 'FIXED_EVIDENCE_BOUND')
    filename = PureWindowsPath(path).name
    contract.need(filename in ('capsule.evidence','result.evidence'), 'FIXED_EVIDENCE_FILENAME')
    module = sys.modules[type(worker).__module__]
    actual = worker.client
    klass = vars(module).get('ApiClient')
    contract.need(type(klass) is type and type(actual) is klass and
        set(vars(actual)) == set(custody.FIELDS), 'ORIGINAL_API_CLIENT_IDENTITY')
    methods = tuple(vars(klass)[name] for name in custody.METHODS)
    contract.need(all(type(fn) is types.FunctionType and fn.__globals__ is vars(module)
        for fn in methods), 'ACTUAL_LOADED_CLIENT_METHODS')
    with custody.LOCK:
        state = custody.state(worker)
        contract.need(not state.retiring and state.publishers == 0 and worker._running
            and worker._instance_lock_handle is not None and
            worker._instance_lock_handle.closed is False, 'ORIGINAL_TRANSPORT_GENERATION')
        generation = state.epoch
        fields = tuple(vars(actual)[k] for k in custody.FIELDS)
        frozen = custody.FrozenClient(fields,methods)
        state.readers += 1
    try:
        contract.need(frozen.base_url.startswith('https://') and frozen.ssl_context is not None
                      and frozen.ca_file, 'ORIGINAL_PINNED_TLS')
        current = worker._claim_context_for_task(task['task_id'])
        contract.need(all(current.get(k) == task[k] for k in
            ('task_id','claim_id','worker_generation','lease_token')), 'SAME_ORIGINAL_CLAIM_ONLY')
        boundary = '----FT9OriginalEvidence'+hashlib.sha256(raw).hexdigest()[:32]
        parts = []
        for k,v in {'node_id':'local-01','task_id':task['task_id'],
                    'evidence_type':evidence_type}.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),
            raw+b'\r\n',f'--{boundary}--\r\n'.encode()]
        body = b''.join(parts)
        contract.need(len(body) <= len(raw)+2048, 'ORIGINAL_MULTIPART_BOUND')
        url = frozen.base_url+'/api/evidence/upload'
        request = Request(url,data=body,headers={'Authorization':'Bearer '+frozen.token,
            'Content-Type':'multipart/form-data; boundary='+boundary,'node-id':'local-01',
            'task-id':task['task_id'],'evidence-type':evidence_type,
            'claim-id':task['claim_id'],'lease-token':task['lease_token'],
            'worker-generation':task['worker_generation']},method='POST')
        host.check()
        with frozen.open(request,timeout=30) as response:
            contract.need(response.status == 200 and response.geturl() == url,
                          'ORIGINAL_EVIDENCE_STATUS_OR_REDIRECT')
            reply = response.read(MAX_ACK+1)
        contract.need(0 < len(reply) <= MAX_ACK, 'ORIGINAL_ACK_BYTE_BOUND')
        value = json.loads(reply)
        contract.need(type(value) is dict and value.get('status') == 'stored' and
            type(value.get('file_id')) is str and value['file_id'] != 'duplicate_local'
            and type(value.get('size_bytes')) is int and value['size_bytes'] == len(raw)
            and value.get('content_sha256') == hashlib.sha256(raw).hexdigest(),
            'ORIGINAL_STORED_ACK_NOT_BUSINESS_COMMIT')
        host.check()
        contract.need(custody.generation_current(worker,generation) and worker.client is actual
            and tuple(vars(actual)[k] for k in custody.FIELDS) == fields,
            'ORIGINAL_TRANSPORT_CHANGED')
        return {k:value[k] for k in ('status','file_id','size_bytes','content_sha256')}
    finally:
        with custody.LOCK:
            contract.need(state.readers > 0, 'ORIGINAL_TRANSPORT_READER_ACCOUNTING')
            state.readers -= 1
