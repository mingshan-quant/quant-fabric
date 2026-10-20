"""Source-qualified mediated realm only; absent profile fails before effects.

No caller context, global-P completion or raw receipt is permission here.
Root owns the producer and its deployment. This profile names one fixed Root candidate; actual native qualification
and deployment remain separate, and any mismatch fails before effects.
"""
from copy import deepcopy
from datetime import datetime, timezone
import importlib
import sys

MODULE = 'qf_d_finite_effect_mediated_cut_v2'
MODE = 'original_finite_positive_D_operational_bootstrap_v2'
SOURCE_SHA256 = 'ae965a62678399c937ceb28a196f52ff9eb349120b34d14b4953e7ce6dda4b5b'  # Fixed candidate; not native/independent GO.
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
    capture = Capture(worker, task)
    setattr(worker, FIELD, capture)  # Sticky occupancy before source/native/HTTP.
    try:
        return capture.collect(p, worker, task, owner, claim_window, C_window, host)
    except BaseException as error:
        if capture.first_error is None:capture.first_error=error
        raise capture.first_error


class Capture:
    def __init__(self, worker, task):
        self.seal=SEAL;self.worker=worker;self.task=deepcopy(task)
        self.identity=(worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)
        self.first_error=None;self.window=None;self.cut=None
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
        cut=m.Cut(window,host);self.cut=cut
        try:
            check(p,cut,worker,task,owner,claim_window,C_window,host)
            return cut
        except BaseException as error:
            if cut.first_error is None:cut.first_error=error
            try:cut.close()
            except BaseException:pass
            raise error
