"""Worker-owned short barrier and unexportable contexts. Not an OS fence.

Known control methods are actually intercepted. Current FT/DSH child allocation
and complete project-writer closure are unproved, so this producer cannot issue
coherent whole-scope admission. No task declaration can remove these blockers.
"""
from contextlib import contextmanager
from functools import wraps
import hashlib
import json
import threading
import time

SOURCE_BLOCKERS=('MANAGED_PROJECT_WRITER_CLOSURE_UNPROVEN',
                 'FT_CHILD_ALLOCATED_OUTPUT_BOUND_UNPROVEN')
CONTROL_METHODS=('_safe_write_json','_queue_evidence_outbox','_queue_pending_result',
                 '_flush_evidence_outbox','_flush_result_outbox','_finalize_light_evidence',
                 '_research_d_atomic_active_state')
CHECKPOINT_METHODS=('immutable','commit','reconcile_committed_marker')


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),
        ensure_ascii=True,allow_nan=False).encode()).hexdigest()


class _LiveContext:
    __slots__=('_gate','_window','_sample','_epoch','_scope','_blockers')
    def __init__(self,gate,window,sample,blockers):
        self._gate,self._window,self._sample=gate,window,digest(sample)
        self._epoch,self._scope=gate.epoch,gate.scope_sha256
        self._blockers=tuple(dict.fromkeys((*SOURCE_BLOCKERS,*blockers)))
    def __repr__(self):return '<ManagedSampleContext private-not-a-grant>'


def context_valid(context,sample,scope_sha256):
    if type(context) is not _LiveContext:return False
    try:
        gate=context._gate
        with gate.condition:
            return (gate.issued is context and gate.window is context._window
                and gate.sample_thread==threading.get_ident()
                and time.monotonic()<gate.deadline and gate.writers==0
                and gate.epoch==context._epoch and context._scope==scope_sha256
                and context._sample==digest(sample) and gate.hooks_intact())
    except (AttributeError,TypeError,ValueError):return False


def coherent_context(context,sample,scope_sha256):
    return (context_valid(context,sample,scope_sha256)
            and sample.get('status')=='COMPLETE' and not SOURCE_BLOCKERS
            and not context._blockers)


def context_report(context,sample,scope_sha256):
    valid=context_valid(context,sample,scope_sha256)
    return dict(schema='managed_worker_sampling_context_v1',authentic_live_context=valid,
        registered_paths_quiescent=valid,scope_sha256=scope_sha256,
        original_sample_sha256=digest(sample),whole_scope_coherent=False,
        validity='OBSERVED_DURING_WINDOW_NOT_A_REUSABLE_CAPABILITY',live_context_exported=False,
        blockers=list(context._blockers) if valid else ['LIVE_CONTEXT_INVALID_OR_EXPIRED'],
        admission_issued=False,all_writer_fence_created=False)


class ManagedSampling:
    def __init__(self,scope_sha256):
        self.scope_sha256=scope_sha256
        self.condition=threading.Condition(threading.RLock())
        self.writers=0;self.waiting_writers=0;self.epoch=0;self.window=None;self.issued=None
        self.sample_thread=None;self.deadline=0.;self.hooks=[]
        self.control_names=()

    def hooks_intact(self):
        return bool(self.hooks) and all(getattr(obj,name,None) is wrapper for obj,name,wrapper in self.hooks)

    @contextmanager
    def write(self):
        with self.condition:
            # A queued control writer keeps its first deadline across wakeups.
            queued_deadline=min(self.deadline,time.monotonic()+8)
            self.waiting_writers+=1
            try:
                while self.window is not None and time.monotonic()<queued_deadline:
                    if self.sample_thread==threading.get_ident():
                        raise ValueError('MANAGED_MUTATION_INSIDE_SAMPLE')
                    self.condition.wait(max(0,queued_deadline-time.monotonic()))
                # Overrun revokes evidence; no new window may renew this wait.
                self.issued=None;self.writers+=1;self.epoch+=1
            finally:
                self.waiting_writers-=1;self.condition.notify_all()
        try:yield
        finally:
            with self.condition:
                self.writers-=1;self.epoch+=1;self.condition.notify_all()

    @contextmanager
    def sample(self,seconds=8):
        if type(seconds) not in (int,float) or not 0<seconds<=8:
            raise ValueError('MANAGED_SAMPLE_TIME_BOUND')
        end=time.monotonic()+seconds
        with self.condition:
            if self.window is not None:raise ValueError('MANAGED_SAMPLE_ALREADY_ACTIVE')
            if self.waiting_writers:raise ValueError('MANAGED_CONTROL_WRITER_PENDING')
            while self.writers:
                left=end-time.monotonic()
                if left<=0:raise ValueError('MANAGED_WRITER_NOT_QUIESCENT')
                self.condition.wait(left)
            if self.window is not None:raise ValueError('MANAGED_SAMPLE_ALREADY_ACTIVE')
            if self.waiting_writers:raise ValueError('MANAGED_CONTROL_WRITER_PENDING')
            if time.monotonic()>=end:raise ValueError('MANAGED_SAMPLE_EXPIRED')
            if not self.hooks_intact():raise ValueError('MANAGED_CONTROL_HOOKS_CHANGED')
            token=object();self.window=token;self.sample_thread=threading.get_ident();self.deadline=end
        try:yield self
        finally:
            with self.condition:
                self.issued=None;self.window=None;self.sample_thread=None;self.condition.notify_all()

    def remaining(self):
        with self.condition:
            if self.sample_thread!=threading.get_ident() or self.window is None:
                raise ValueError('MANAGED_SAMPLE_WINDOW_REQUIRED')
            left=self.deadline-time.monotonic()
            if left<=0:raise ValueError('MANAGED_SAMPLE_EXPIRED')
            return min(8,left)

    def seal(self,sample,blockers=()):
        self.remaining()
        if sample.get('scope_sha256')!=self.scope_sha256:raise ValueError('MANAGED_SCOPE_CHANGED')
        with self.condition:
            self.issued=_LiveContext(self,self.window,sample,blockers)
            return self.issued

    def restore_hooks(self):
        for obj,name,wrapper in reversed(self.hooks):
            if getattr(obj,name,None) is wrapper:setattr(obj,name,wrapper.__wrapped__)
        self.hooks.clear()

    def wrap(self,obj,name):
        original=getattr(obj,name)
        if not callable(original):raise ValueError('MANAGED_CONTROL_METHOD_REQUIRED')
        @wraps(original)
        def guarded(*args,**kwargs):
            with self.write():return original(*args,**kwargs)
        setattr(obj,name,guarded);self.hooks.append((obj,name,guarded))


def install_controls(worker,gate):
    # Resolve the real bound methods before mutating any hook, not task callbacks.
    for name in CONTROL_METHODS:
        if not callable(getattr(worker,name,None)):raise ValueError('MANAGED_CONTROL_METHOD_REQUIRED')
    for name in CONTROL_METHODS:gate.wrap(worker,name)
    logger=getattr(worker,'logger',None)
    seen=set()
    while logger is not None:
        for handler in getattr(logger,'handlers',()):
            if id(handler) not in seen and getattr(handler,'baseFilename',None):
                gate.wrap(handler,'emit');seen.add(id(handler))
        if not getattr(logger,'propagate',False):break
        logger=getattr(logger,'parent',None)
    gate.control_names=CONTROL_METHODS


def install_owner_controls(worker,checkpoint,scope_sha256):
    """Invoked by the real DIO factory; no task-provided callables or enable bit."""
    gate=ManagedSampling(scope_sha256)
    try:
        install_controls(worker,gate)
        for name in CHECKPOINT_METHODS:gate.wrap(checkpoint,name)
        return gate
    except Exception:
        gate.restore_hooks()
        raise


def branch_hold(task_type):
    code=('DSH_WRITER_CONTRACT_UNAVAILABLE' if task_type.startswith('deepseek_harness_')
          else 'FT_CHILD_ALLOCATED_OUTPUT_BOUND_UNPROVEN')
    return dict(status='failed',summary='managed_D_writer_branch_held',evidence_count=0,
        details=dict(failure_reason=code,engine_started=False,new_execution_permission=False,
                     automatic_retry=False,admission_issued=False))
