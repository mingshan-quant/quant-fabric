"""Source-qualified mediated realm only; absent profile fails before effects.

No caller context, global-P completion or raw receipt is permission here.
Root owns the producer and its deployment. This profile names one fixed Root candidate; actual native qualification
and deployment remain separate, and any mismatch fails before effects.
"""
from copy import deepcopy
from datetime import datetime, timezone
import importlib
import hashlib
import json
import os
import sys

MODULE = 'qf_d_finite_effect_mediated_cut_v2'
MODE = 'original_finite_positive_D_operational_bootstrap_v2'
SOURCE_SHA256 = '9a91de9f6cabe75fd7237a53dadc40beb150623ced4677a6c7b8acdb837eb876'  # Fixed candidate; not native/independent GO.
REALM = 'ORIGINAL_CURRENT_WORKER_MEDIATED_FT_PARENT_CALLBACKS'
SCHEMA = 'original_D_finite_mediated_effect_cut_v2'
CODES = frozenset(('actual_source_Cut_required', 'current_effect_pending_UNKNOWN', 'occupied_capture_retained_no_retry', 'producer_source_changed', 'producer_source_profile_UNFIXED', 'source_cut_claim_scope_CHANGED', 'source_cut_interval_EXPIRED', 'source_cut_realm_CHANGED', 'source_cut_reference_UNKNOWN', 'source_cut_shape_UNKNOWN'))
FIELD = '_d_positive_operational_source_capture_v2'
SEAL = object()

KEYS = frozenset(('schema','scope_sha256','volume_id','project_id','node_id',
 'worker_generation','runtime_source_sha256','task_id','claim_id','started_at',
 'observed_at','window_end','lease_expires_at','pending',
 'registered_component_sha256','source_identity_sha256','authority_realm',
 'full_external_pending_coverage','legacy_storage_obligations',
 'historical_charge_released','execution_eligible','new_grant'))


def need(p, ok, code): p.need(ok, 'mediated_operational:' + code)


def source(p):
    need(p, type(SOURCE_SHA256) is str and len(SOURCE_SHA256)==64,
         'producer_source_profile_UNFIXED')
    m=importlib.import_module(MODULE)
    need(p, m is sys.modules.get(MODULE) and p.pin(m)==SOURCE_SHA256,
         'producer_source_changed')
    m.source()  # Actual compiled loaded Cut bodies/globals; not disk-only.
    return m


def validate(p, view, worker, task, owner, C_window):
    need(p, type(view) is dict and set(view)==KEYS and view['schema']==SCHEMA,
         'source_cut_shape_UNKNOWN')
    need(p, view['scope_sha256']==owner.scope_hash
         and view['volume_id']==C_window.D_volume
         and view['project_id']==owner.scope['project_id']
         and view['node_id']==worker.node_id
         and view['worker_generation']==worker._runtime_instance_id
         and view['runtime_source_sha256']==worker._runtime_source_hash
         and view['task_id']==task['task_id'] and view['claim_id']==task['claim_id'],
         'source_cut_claim_scope_CHANGED')
    pending=view['pending']
    need(p, type(pending) is dict and set(pending)=={'persistent_growth_bytes','peak_bytes'}
         and all(type(pending[k]) is int and pending[k]>=0 for k in pending),
         'current_effect_pending_UNKNOWN')
    need(p, view['authority_realm']==REALM
         and view['full_external_pending_coverage'] is False
         and view['legacy_storage_obligations']=='UNKNOWN_RETAINED'
         and view['historical_charge_released'] is False
         and view['execution_eligible'] is False and view['new_grant'] is False,
         'source_cut_realm_CHANGED')
    for k in ('registered_component_sha256','source_identity_sha256'):
        v=view[k];need(p,type(v) is str and len(v)==64 and all(c in '0123456789abcdef' for c in v),
                       'source_cut_reference_UNKNOWN')
    start,at,end,lease=(p.c.instant(view[k]) for k in
                       ('started_at','observed_at','window_end','lease_expires_at'))
    now=datetime.now(timezone.utc)
    need(p,start<=at<=now<end<=lease,'source_cut_interval_EXPIRED')
    return deepcopy(view)


def check(p, cut, worker, task, owner, claim_window, C_window, host):
    m=source(p)
    need(p, type(cut) is m.Cut and cut.seal is m.SEAL, 'actual_source_Cut_required')
    try:
        view=cut.check(worker,task,owner,claim_window,C_window,host)
        value=validate(p,view,worker,task,owner,C_window)
        need(p,value['source_identity_sha256']==SOURCE_SHA256,'producer_source_changed')
        source(p)  # All source I/O before caller's final pure clock.
        cut.clock()  # Real pure reply-age/actor/claim window, no refreshed timestamp.
        return value

    except BaseException as error:
        if cut.first_error is None:cut.first_error=error
        raise cut.first_error


def open_cut(p, worker, task, owner, claim_window, C_window, host):
    previous = getattr(worker, FIELD, None)
    if hasattr(worker, FIELD):
        if type(previous) is Capture and previous.first_error is not None:
            raise previous.first_error
        need(p, False, 'occupied_capture_retained_no_retry')
    capture = Capture(worker, task, claim_window, C_window, host)
    setattr(worker, FIELD, capture)  # Sticky occupancy before source/native/HTTP.
    try:
        return capture.collect(p, worker, task, owner, claim_window, C_window, host)
    except BaseException as error:
        if capture.first_error is None:capture.first_error=error
        capture.finish_cleanup()
        raise capture.first_error


class Capture:
    def __init__(self, worker, task, claim_window, C_window, host):
        self.seal=SEAL;self.worker=worker;self.task=deepcopy(task)
        self.claim_window,self.C_window,self.host=claim_window,C_window,host
        self.identity=(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
        self.first_error=None;self.window=None;self.cut=None
        self.seal=SEAL;self.cleanup_complete=False;self.result_ack=None;self.retired=False
    def collect(self,p,worker,task,owner,claim_window,C_window,host):
        need(p, self.seal is SEAL and self.worker is worker and self.task==task
             and getattr(worker,FIELD,None) is self and self.window is None,
             'occupied_capture_retained_no_retry')
        m=source(p)
        need(p, self.identity==(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash),
             'source_cut_claim_scope_CHANGED')
        self.window=m.producer.Window(worker,task,owner,claim_window,C_window)
        window=self.window
        # Original occupied promise is durable even if either HTTP step fails.
        window.register();window.readback()
        cut=m.Cut.__new__(m.Cut);self.cut=cut
        m.Cut.__init__(cut,window,host)
        try:
            check(p,cut,worker,task,owner,claim_window,C_window,host)
            return cut
        except BaseException as error:
            if cut.first_error is None:cut.first_error=error
            try:cut.close()
            except BaseException:pass
            raise error


    def finish_cleanup(self):
        # No native close is retried after an uncertain close. The original
        # error stays attached until exact ACK and original task release.
        if self.cut is None:
            self.cleanup_complete=True  # No Cut/actor object was constructed.
            return True
        module=sys.modules.get(MODULE)
        if (module is None or type(self.cut) is not module.Cut
                or getattr(self.cut,'seal',None) is not module.SEAL):
            return False
        try:self.cut.close()
        except BaseException:pass
        self.cleanup_complete=(getattr(self.cut,'closed',None) is True
            and getattr(self.cut,'cleanup_complete',None) is True)
        return self.cleanup_complete


class ResultAck:
    def __init__(self,capture,payload,reply):
        _release_need(type(capture) is Capture and capture.seal is SEAL)
        _release_need(type(payload) is dict and type(reply) is dict
            and reply.get('status')=='received'
            and reply.get('task_id')==capture.task['task_id'])
        task=capture.task
        _release_need(payload.get('node_id')==capture.identity[0]
            and payload.get('worker_generation')==capture.identity[1]
            and all(type(task.get(k)) is str and bool(task[k])
                and payload.get(k)==task[k] for k in
                ('task_id','claim_id','worker_generation','lease_token'))
            and payload.get('status') in ('success','failed','partial'))
        self.seal=SEAL;self.capture=capture
        self.identity=(payload['node_id'],payload['task_id'],payload['claim_id'],
            payload['worker_generation'],_digest(payload['lease_token']))
        self.payload_sha256=_digest(payload)


def _release_need(ok):
    if not ok:raise ValueError('mediated_operational:occupied_capture_retained_no_retry')


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),
        ensure_ascii=True,allow_nan=False).encode()).hexdigest()


def note_original_result_ack(worker,payload,reply):
    # Called only by the original common ACK hook after post_result validated
    # the authenticated response, including managed/deferred outbox delivery.
    if not hasattr(worker,FIELD):return True
    capture=getattr(worker,FIELD)
    _release_need(type(capture) is Capture and capture.seal is SEAL
        and capture.worker is worker and not capture.retired
        and capture.identity==(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash))
    if type(payload) is not dict or payload.get('task_id')!=capture.task.get('task_id'):
        return True  # An unrelated result cannot settle or modify this capture.
    proof=ResultAck(capture,payload,reply)
    if capture.result_ack is not None:
        _release_need(type(capture.result_ack) is ResultAck
            and capture.result_ack.seal is SEAL and capture.result_ack.capture is capture
            and capture.result_ack.identity==proof.identity
            and capture.result_ack.payload_sha256==proof.payload_sha256)
    else:capture.result_ack=proof
    return True


def retire_after_original_release(worker,task):
    # No promise/CP/reservation/lease/outbox is changed here. This is the
    # original ACK release tail, after guarded active-state removal succeeded.
    if not hasattr(worker,FIELD):return True
    capture=getattr(worker,FIELD)
    _release_need(type(capture) is Capture and capture.seal is SEAL
        and capture.worker is worker and not capture.retired
        and capture.identity==(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash))
    if type(task) is dict and task.get('task_id')!=capture.task.get('task_id'):
        return True  # Unrelated work cannot release or alter this old capture.
    _release_need(capture.task==task)
    proof=capture.result_ack
    _release_need(type(proof) is ResultAck and proof.seal is SEAL and proof.capture is capture
        and proof.identity==(worker.node_id,task['task_id'],task['claim_id'],
            task['worker_generation'],_digest(task['lease_token'])))
    if (worker._task_outbox_pending(task['task_id'])
            or worker.config.get('current_task') not in ('',None)
            or worker._current_claim_context!={}
            or os.path.lexists(worker._active_task_state_path)):
        return False
    if not capture.finish_cleanup():return False
    if capture.window is not None:
        _release_need(capture.window.claim_window is capture.claim_window
            and capture.window.C_window is capture.C_window)
    if (getattr(capture.claim_window,'closed',None) is not True
            or getattr(capture.C_window,'closed',None) is not True
            or getattr(capture.C_window,'cleanup_complete',None) is not True
            or getattr(capture.C_window,'handles',None)!=[]):
        return False
    origin=sys.modules.get('qf_d_config_origin')
    host=capture.host
    if (origin is None or type(host) is not origin.HostProcessChain
            or type(getattr(host,'held',None)) is not list or host.held!=[]
            or getattr(host,'cleanup_complete',None) is not True):
        return False
    if capture.cut is not None:
        _release_need(capture.cut.host is host)
    capture.retired=True
    delattr(worker,FIELD)
    return True
