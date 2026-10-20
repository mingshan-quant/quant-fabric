"""Finite original ACK/terminal metadata effects, no new execution or lease.

This forward route uses the already held typed reservation. It does not settle
legacy rows, release old charges, create a new ledger or accept caller samples.
Every CP writer remains the original function behind per-instance counters.
"""
from copy import deepcopy
from datetime import datetime,timezone
import importlib,json,sys,time,types
from pathlib import Path
from qf_typed_engine_r1.source import need,checked_function,checked_method,read_source,nested
from . import resources,finite_execution,day_usage,loaded,current

LIFECYCLE_SHA='2175dad24c8d4f2995e9ce844618459f9d09e3baa861d186a56356b3fe34bdbe'
SCHEMA='typed_original_ACK_metadata_effects_r6'
MAX_EFFECTS=20
MAX_RECORD=512*1024
RESERVATION=12*1024**2
MAX_SECONDS=120
RAM_MARGIN=64*1024**2

class MetadataWindow:
    def __init__(self,io,task_id):
        self.io,self.worker,self.task_id=io,io.worker,task_id
        self.count=0;self.bytes=0;self.closed=False;self.failed=None;self.hooks={};self.original={}
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic()
        self.identity=(self.worker.node_id,self.worker._runtime_instance_id,self.worker._runtime_source_hash)
        self.lock=self.worker._research_d_state_lock
        need(self.lock.acquire(blocking=False),'typed_metadata_state_lock_busy')
        self.locked=True;self.C=None
        try:
            self.qualify()
            state,head=io.checkpoint.load();record=state['reservations'][task_id]
            need(record['status']=='STARTED' and head is not None,'typed_metadata_started_original_reservation')
            decision=json.loads(io.checkpoint.read(record['decision']['path']))
            need(current.original_io.c.digest(decision)==record['decision']['sha256'] and
                 decision.get('typed_metadata_effects')==dict(schema=SCHEMA,max_effects=MAX_EFFECTS,
                 max_record_bytes=MAX_RECORD,reservation_bytes=RESERVATION),
                 'typed_metadata_existing_forward_decision_required')
            before=json.loads(io.checkpoint.read('sample-'+decision['original_sample_sha256']+'.json'))
            need(current.original_io.c.digest(before)==decision['original_sample_sha256'] and
                 before['schema']==('r19_finite_namespace_pre_effect_sample_v1' if __import__('qf_typed_migration_r2.namespace',fromlist=['selected']).selected(io) else 'typed_finite_project_pre_effect_sample_v3') and
                 before['scope_sha256']==io.scope_hash,'typed_metadata_original_pre_sample_changed')
            self.before=before['day_usage'];self.record=deepcopy(record)
            # Original success ACK + custody already consumed ten fixed effects.
            # A new window cannot reset the original twenty-effect obligation.
            self.count=10 if record.get('ack') is not None and record.get('settlement_custody') is not None else 0
            self.request=record['request'];self.reserved=self.request['persistent_growth_bound_bytes']
            need(type(self.reserved) is int and RESERVATION<self.reserved<=128*1024**2,
                 'typed_metadata_original_numeric_reservation_required')
            # The unchanged source C custody/window, still no D namespace creation.
            module=importlib.import_module('qf_d_ft2026_8_parent_control_window_actual186_v2')
            from .native_source import klass
            from qf_typed_engine_r1.source import read_source
            code=compile(read_source(module.__file__,finite_execution.C_WINDOW_SHA),module.__file__,'exec',dont_inherit=True)
            klass(module,code,'Native',(object,));klass(module,code,'Window',(object,))
            for name in ('paths','handlers','source','native_binding'):
                checked_function(module,finite_execution.C_WINDOW_SHA,name)
            self.C_module=module;self.C=module.Window(self.worker)
            acquired=resources.acquire(self.worker,metadata_task_id=task_id)
            need(acquired.get('stage')=='COMPLETE','typed_metadata_actual_resource_acquisition_required')
            wire=resources.project(self.worker,io,acquired['native'],acquired['usage'],acquired['day'],
                acquired['canonical'],acquired['owned'],acquired['queues'],at=acquired['at'])
            from . import namespace
            if namespace.selected(io): namespace.budget_check(io,wire,RESERVATION)
            need((namespace.selected(io) or wire['d_project_net_growth_bytes']+wire['d_retained_growth_reservation_bytes']+RESERVATION<=2_000_000_000) and
                 wire['ram_available_bytes']-RAM_MARGIN>=(wire['ram_total_bytes']+3)//4 and
                 wire['d_free_bytes']>=max(20*1024**3,2*(wire['temporary_peak_bytes']+RESERVATION)),
                 'typed_metadata_current_pending_headroom_or_day_unknown')
            self.pre=acquired['usage']
            finite_execution.post_effect(self.before,self.pre,io.scope_hash,self.before['business_day'],self.reserved)
            need(max(0,self.pre['current_stock_upper_bytes']-self.before['current_stock_lower_bytes'])+
                 RESERVATION<=self.reserved and (self.pre['current_stock_upper_bytes']+RESERVATION<=namespace.PERSISTENT if namespace.selected(io) else self.pre['daily_net_growth_upper_bytes']+RESERVATION<=2_000_000_000),
                 'typed_metadata_retained_numeric_room_unknown')
            self.check();self.bind()
        except BaseException as error:
            self.failed=error
            try:self.close()
            except BaseException:pass
            raise
    def qualify(self):
        return qualify_metadata(self.io)
    def check(self):
        loaded.instance(self,sys.modules[__name__],'MetadataWindow')
        need(not self.closed and self.failed is None and self.worker._research_d_io is self.io and
             self.io.active is None and self.io._task is None and
             self.identity==(self.worker.node_id,self.worker._runtime_instance_id,self.worker._runtime_source_hash) and
             0<=time.monotonic()-self.tick<=MAX_SECONDS and self.started<=datetime.now(timezone.utc),
             'typed_metadata_window_binding_or_clock_changed')
        state,_=self.io.checkpoint.load();record=state['reservations'][self.task_id]
        need(record['status'] in ('STARTED','TERMINAL','TYPED_TERMINAL_HELD_R7') and record['request']==self.request and
             record['claim_id']==self.record['claim_id'] and record['generation']==self.record['generation'] and
             record['decision']==self.record['decision'],'typed_metadata_original_lineage_changed')
        from . import metadata_custody
        loaded.module(metadata_custody)
        with metadata_custody.guard(self.io,self.task_id) as boundary:
            need(boundary['metadata_only'] is True and boundary['new_execution_permission'] is False and
                 boundary['live_lease_issued'] is False,'typed_metadata_not_execution_permission')
        need(type(self.C.check) is types.MethodType and self.C.check.__self__ is self.C and
             self.C.check.__func__ is self.C_module.Window.check,'typed_metadata_C_method_changed')
        if self.hooks:self.check_hooks()
        self.C.check();return True
    def occupy(self,size):
        self.check()
        need(type(size) is int and 0<=size<=MAX_RECORD and self.count<MAX_EFFECTS and
             self.bytes+size<=RESERVATION,'typed_metadata_fixed_capacity_exhausted')
        self.count+=1;self.bytes+=size
    def dependencies(self):
        cp=self.io.checkpoint;module=importlib.import_module('qf_d_storage.checkpoint')
        for name in ('read','load','sync_directory','recovery'):
            expected=checked_method(module,resources.CHECKPOINT_SHA,'Checkpoint',name)
            bound=getattr(cp,name)
            need(type(bound) is types.MethodType and bound.__self__ is cp and bound.__func__ is expected,
                 'typed_metadata_original_CP_dependency_changed')
        code=compile(read_source(module.__file__,resources.CHECKPOINT_SHA),module.__file__,'exec',dont_inherit=True)
        need(type(cp.fault) is types.FunctionType and cp.fault.__globals__ is vars(module) and
             cp.fault.__code__==nested(code,'Checkpoint','<lambda>') and not cp.fault.__closure__,
             'typed_metadata_original_fault_callback_changed')
        return module

    def bind(self):
        cp=self.io.checkpoint;module=self.dependencies()
        for name in ('immutable','commit'):
            expected=checked_method(module,resources.CHECKPOINT_SHA,'Checkpoint',name)
            bound=getattr(cp,name)
            need(type(bound) is types.MethodType and bound.__self__ is cp and bound.__func__ is expected,
                 'typed_metadata_original_writer_changed')
            self.original[name]=bound
        window=self;immutable=self.original['immutable'];commit=self.original['commit']
        def counted_immutable(actual,kind,value):
            need(actual is cp,'typed_metadata_CP_instance_changed')
            window.occupy(len(current.original_io.c.encoded(value)))
            return immutable(kind,value)
        def counted_commit(actual,state,head,boundary,operation):
            need(actual is cp and boundary['task_id']==window.task_id and
                 boundary['metadata_only'] is True and boundary['new_execution_permission'] is False,
                 'typed_metadata_commit_boundary_changed')
            # Immutable intent/state are separately counted through original
            # commit. The durable pending and prepared head are two more effects.
            window.occupy(MAX_RECORD);window.occupy(MAX_RECORD)
            return commit(state,head,boundary,operation)
        cp.immutable=types.MethodType(counted_immutable,cp);cp.commit=types.MethodType(counted_commit,cp)
        self.hooks={'immutable':cp.immutable,'commit':cp.commit}
    def check_hooks(self):
        cp=self.io.checkpoint;module=self.dependencies()
        for key in ('immutable','commit'):
            original=self.original[key];hook=self.hooks[key];bound=getattr(cp,key)
            expected=checked_method(module,resources.CHECKPOINT_SHA,'Checkpoint',key)
            need(type(original) is types.MethodType and original.__self__ is cp and original.__func__ is expected and
                 bound is hook and type(hook) is types.MethodType and hook.__self__ is cp and
                 hook.__func__.__globals__ is globals(),'typed_metadata_writer_hook_changed')
            fn=hook.__func__
            from qf_typed_engine_r1.source import nested
            need(fn.__code__==nested(MetadataWindow.bind.__code__,'counted_'+key) and
                 fn.__defaults__ is None and fn.__kwdefaults__ is None and
                 len(fn.__closure__ or ())==len(fn.__code__.co_freevars),
                 'typed_metadata_writer_hook_body_changed')
            cells=dict(zip(fn.__code__.co_freevars,(cell.cell_contents for cell in fn.__closure__)))
            need(cells=={key:original,'cp':cp,'window':self},'typed_metadata_writer_hook_closure_changed')

    def post(self):
        from . import namespace
        self.check();post=namespace.capture(self.worker,self.io) if namespace.selected(self.io) else day_usage.capture(self.worker,self.io)
        result=finite_execution.post_effect(self.before,post,self.io.scope_hash,
                                           self.before['business_day'],self.reserved)
        self.check();return post,result
    def close(self):
        if self.closed:return
        error=None;cp=self.io.checkpoint
        for name in self.hooks:
            if vars(cp).get(name) is self.hooks[name]:delattr(cp,name)
            elif error is None:error=ValueError('typed_metadata_writer_changed_before_close')
        self.closed=True
        try:
            if self.C is not None:self.C.close()
        finally:
            if self.locked:self.lock.release();self.locked=False
        if error is not None:raise error


def observe_ack(io,payload,reply):
    loaded.module(sys.modules[__name__]);qualify_metadata(io)
    state,_=io.checkpoint.load();record=state['reservations'].get(payload['task_id'])
    if record is None or payload.get('status')!='success':return None
    # Replays are verified without any new physical effect window or samples.
    lifecycle=importlib.import_module('qf_worker_lifecycle')
    checked_function(lifecycle,LIFECYCLE_SHA,'_need')
    checked_function(lifecycle,LIFECYCLE_SHA,'require_result_ack')
    lifecycle.require_result_ack(reply,payload)
    need(payload.get('claim_id')==record['claim_id'] and payload.get('worker_generation')==record['generation'] and
         payload.get('node_id')==io.worker.node_id,'typed_metadata_actual_ACK_identity_changed')
    if record.get('ack') is not None:
        prior=io.checkpoint.ack(record)
        need(prior['result_sha256']==current.original_io.c.digest(payload),'typed_metadata_actual_ACK_replay_conflict')
        return prior
    window=None
    try:
        window=MetadataWindow(io,payload['task_id'])
        # Original source constructs and verifies the receipt, then calls the
        # same original immutable/commit methods behind finite counters.
        value=current.live.LiveResearchDIO.observe_ack(io,payload,reply)
        post,interval=window.post()
        io._typed_last_metadata_physical_receipt=deepcopy(interval)
        return value
    except BaseException as error:
        if window is not None:window.failed=error
        if getattr(io,'_typed_first_failure',None) is None:
            from . import typed_failure
            io._typed_first_failure=typed_failure.project(error,'ACK_METADATA',payload['task_id'],window is not None and window.count>0)
        raise
    finally:
        if window is not None:
            try:window.close()
            except BaseException:
                if window.failed is None:raise


def settle(io,task_id):
    try:return _settle(io,task_id)
    except BaseException as error:
        if getattr(io,'_typed_first_failure',None) is None:
            from . import typed_failure
            io._typed_first_failure=typed_failure.project(error,'TERMINAL_METADATA',task_id,None)
        raise


def _settle(io,task_id):
    """Metadata completion retains the complete original numeric G/P hold.

    A final head write is provisional until the actual after-write all11 read.
    Failure leaves its held state occupied, with no old charge release, no
    automatic second native attempt and no replay of the failed computation.
    """
    from . import pending_checkpoint as pending
    loaded.module(sys.modules[__name__]);loaded.module(pending);qualify_metadata(io)
    need(getattr(io,'_typed_first_failure',None) is None,
         'typed_metadata_first_failure_no_automatic_retry')
    state,_=io.checkpoint.load();record=state['reservations'].get(task_id)
    if record is None or record.get('ack') is None:
        return dict(storage_settled=False,reason='NO_PROVEN_SUCCESS_ACK')
    if record['status']=='TERMINAL':
        # An old terminal remains the original source's old terminal, not a
        # forward sample/protocol or permission to release old other charges.
        return dict(storage_settled=True,replay=True,new_execution_permission=False)
    if record['status']==pending.STATUS:
        pending.terminal_identity(io,task_id,record)
        cached=getattr(io,'_typed_terminal_observations',{}).get(task_id)
        if cached is None:
            value=resources.acquire(io.worker,metadata_task_id=task_id)
            need(value.get('stage')=='COMPLETE','typed_metadata_terminal_recovery_actual_sources_required')
            pending.terminal_observed(io,task_id,record,value['usage'])
        else:pending.terminal_observed(io,task_id,record,None)
        return dict(storage_settled=True,replay=True,reservation_retained=True,
                    old_charge_released=False,new_execution_permission=False)
    window=None
    try:
        window=MetadataWindow(io,task_id)
        receipt=io.checkpoint.ack(record)
        custody=pending.read_value(io.checkpoint,record.get('settlement_custody'))
        c=current.original_io.c
        need(receipt['task_id']==task_id and custody.get('ack')==record['ack'] and
             custody.get('request_sha256')==c.digest(record['request']) and
             custody.get('metadata_only') is True and custody.get('new_execution_permission') is False,
             'typed_metadata_terminal_original_ACK_custody_required')
        marker=dict(schema=pending.SCHEMA,scope_sha256=io.scope_hash,task_id=task_id,
            claim_id=record['claim_id'],generation=record['generation'],request_sha256=c.digest(record['request']),
            decision=record['decision'],ack=record['ack'],settlement_custody=record['settlement_custody'],
            original_numeric_reservation_retained=True,new_execution_permission=False,refund=False)
        from . import metadata_custody
        loaded.module(metadata_custody)
        with metadata_custody.guard(io,task_id) as boundary:
            loaded.module(pending)
            state,head=io.checkpoint.load();actual=state['reservations'][task_id]
            need(actual==record and actual['status']=='STARTED','typed_metadata_terminal_CAS_record_changed')
            actual['typed_terminal']=io.checkpoint.immutable('typed-terminal-held',marker)
            actual['status']=pending.STATUS
            # Unlike original TERMINAL, this status remains occupied even in
            # the unchanged checkpoint_inventory. Final qualification is here.
            io.checkpoint.commit(state,head,boundary,'typed_terminal_held_r7:'+task_id)
        post,interval=window.post()
        loaded.module(pending)
        after,_=io.checkpoint.load()
        pending.terminal_observed(io,task_id,after['reservations'][task_id],post)
        return dict(storage_settled=True,reservation_retained=True,old_charge_released=False,
                    physical_interval=interval,new_execution_permission=False)
    except BaseException as error:
        if window is not None:window.failed=error
        if getattr(io,'_typed_first_failure',None) is None:
            from . import typed_failure
            io._typed_first_failure=typed_failure.project(error,'TERMINAL_METADATA',task_id,
                window is not None and window.count>10)
        raise
    finally:
        if window is not None:
            try:window.close()
            except BaseException:
                if window.failed is None:raise


def qualify_metadata(io):
    current.sources();io.validate_current()
    resources.original_reads(io,importlib.import_module('qf_d_resource_producer'),
                             importlib.import_module('qf_d_day_charge'))
    cp=io.checkpoint;metadata=importlib.import_module('qf_d_terminal_metadata')
    for name,fn in vars(metadata.MetadataCheckpoint).items():
        if type(fn) is types.FunctionType:
            bound=getattr(cp,name)
            need(type(bound) is types.MethodType and bound.__self__ is cp and bound.__func__ is fn,
                 'typed_metadata_original_CP_instance_method_changed')
    owner=io.owner;owned=owner._instance_owned
    need(type(owned) is types.MethodType and owned.__self__ is owner and
         owned.__func__ is current.owner.LocalStorageOwner._instance_owned,
         'typed_metadata_instance_owner_method_changed')
    method=owner.metadata_guard
    need(current.qualified_owner(io) is True and type(method) is types.MethodType and
         method.__self__ is owner and method.__func__ is current.live.OnDemandStorageOwner.metadata_guard,
         'typed_metadata_original_owner_guard_changed')
