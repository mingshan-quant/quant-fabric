"""Single optional call inside ORIGINAL receiver poll/lock; no new scheduler."""
import runtime_visibility as v
import reader_process
import state_feedback
from readonly_sources import utc_now

def service_observation(receiver,budget,clock=utc_now):
    states={}
    for unit in v.SERVICES:
        try:
            code,raw=budget.run(receiver.bounded_process,['/usr/bin/systemctl','is-active',unit],
                {'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},2,128)
            label=raw.decode().strip()
            states[unit]=label if label in ('active','inactive','failed','activating','deactivating') else 'UNKNOWN'
        except Exception:states[unit]='UNKNOWN'
    now=clock()
    return v.observation(states,source_version='original_is_active_adapter_r3',source_hash=v.digest(states),
        source_hash_kind='OBSERVATION',observed_at=now,collected_at=now,event_at=now)

def handle(receiver,git,cfg,queue,control_commit,clock=utc_now):
    if 'state_request' not in queue:return {'status':'NOT_REQUESTED'}
    binding=cfg.get('readonly_state')
    if binding is None:return {'status':'HELD','reason':'READONLY_STATE_BINDING_NOT_INSTALLED'}
    try:
        parent_guard=getattr(receiver,'_bound_parent_guard',None)
        release=getattr(receiver,'_state_release',None)
        v.require(parent_guard is not None and type(release) is dict,'ACTUAL_BOUND_PARENT_REQUIRED')
        parent_guard.assert_intact()
        v.require(cfg.get('readonly_launch')==release['launch_contract'],'FIXED_RELEASE_LAUNCH_BINDING')
        budget=SharedBudget(git)
        budget.before_publication()
        # Validate target/operation first; malformed requests cannot cause probes.
        state_feedback.consumer.validate_query(queue['state_request'],clock())
        reader_process.source_binding(binding)
        def read(doc):
            parent_guard.assert_intact()
            pre={'services':service_observation(receiver,budget,clock)}
            return reader_process.run(binding,doc,bounded_runner=receiver.bounded_process,preobservations=pre,clock=clock,
                launch=release['launch_contract'],budget=budget,parent_guard=parent_guard)
        return state_feedback.on_control_snapshot(receiver,git,cfg,queue,control_commit,readonly_runner=read,clock=clock)
    except Exception as exc:
        # No retry/resnapshot here. UNKNOWN includes push/transport outcome, never
        # claim, engine execution, acceptance or automatically successful delivery.
        return {'status':'FAILED_CLOSED_OR_UNKNOWN','reason':v.code(str(exc)) if isinstance(exc,ValueError) else 'STATE_IO_OR_TRANSPORT_UNKNOWN',
                'error_class':type(exc).__name__,'production_source_writes':0,'model_or_provider_or_worker_calls':0}


import math
import time

def budget_require(ok,reason):
    if not ok:raise ValueError('state_budget:'+reason)

class SharedBudget:
    def __init__(self,git,*,clock=time.monotonic,publication_reserve=5.0):
        budget_require(type(git.deadline) in (int,float) and math.isfinite(git.deadline),'ORIGINAL_FINITE_GIT_DEADLINE')
        budget_require(type(publication_reserve) in (int,float) and 0<publication_reserve<=10,'FIXED_FEEDBACK_RESERVE')
        self.git=git;self.deadline=git.deadline;self.clock=clock;self.reserve=publication_reserve
    def remaining(self):
        budget_require(self.git.deadline==self.deadline,'ORIGINAL_DEADLINE_CHANGED')
        return self.deadline-self.clock()
    def allowance(self,maximum,*,cleanup=2.0):
        budget_require(type(maximum) in (int,float) and 0<maximum<=15,'FIXED_PHASE_CAP')
        value=min(maximum,self.remaining()-self.reserve-cleanup)
        budget_require(value>=0.1,'HELD_INSUFFICIENT_ORIGINAL_BUDGET')
        return value
    def run(self,runner,command,env,maximum,limit,*,data=None):
        timeout=self.allowance(maximum)
        # Private sessions could outlive the existing 50s outer group supervisor.
        result=runner(command,env,timeout,limit,data=data,private_group=False)
        budget_require(self.remaining()>self.reserve,'HELD_FEEDBACK_RESERVE_EXHAUSTED')
        return result
    def before_publication(self):
        budget_require(self.remaining()>0,'HELD_ORIGINAL_GIT_DEADLINE_EXPIRED')
        return self.git
