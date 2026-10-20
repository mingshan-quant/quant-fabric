"""Finite positive-growth FT8 transaction over the original CP/day consumer.

This is an explicit forward route. The legacy IO sampler/evaluate/fence and
maintenance routes are unchanged. Actual claim/API/resource acquisition and
physical C-control custody precede writes. All failures keep original charge.
"""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone
import importlib
from pathlib import Path
import time
import types
import ast
import sys
from qf_typed_engine_r1.source import need,read_source,checked_function,checked_method,nested
from . import contract,resources,decision,storage_authorization,parent_effects,typed_failure

C_WINDOW_SHA='6ef4478f07ea88e99220e2832074f2cc50f3cc04ab62cb18b4761cc156bd1dcd'
DAY_SHA=resources.DAY_SHA
CP_SHA=resources.CHECKPOINT_SHA
CONTROL_SHA='994779c9ccba748f5c41a47f02ca4a6d348a2b141bdd3e59c8f1fa16415282d8'

class Window:
    def __init__(self,io,task,plan,authorization,acquired):
        self.io,self.worker=io,io.worker;self.task=deepcopy(task);self.plan=deepcopy(plan)
        self.auth=authorization;self.before=deepcopy(acquired);self.failed=None;self.closed=False
        self.effects=parent_effects.ParentEffects(self.worker,io,self.task,plan)
        module=importlib.import_module('qf_d_ft2026_8_parent_control_window_actual186_v2')
        code=compile(read_source(module.__file__,C_WINDOW_SHA),module.__file__,'exec',dont_inherit=True)
        from .native_source import klass
        klass(module,code,'Native',(object,));klass(module,code,'Window',(object,))
        for name in ('paths','handlers','source','native_binding'):checked_function(module,C_WINDOW_SHA,name)
        self.C_module=module
        self.C=module.Window(self.worker)
        self.started=datetime.now(timezone.utc);self.tick=time.monotonic();self.last=self.tick
        self.original_writers={};self.writer_hooks={};self.post=None
        self.check()
    def budget_check(self):
        """Retain the initial complete external cut and every new day charge.

        This is called only at complete-CP boundaries, never between pending
        intent and head promotion. Additional original preparation/export day
        charges cannot silently consume space outside the initial projection.
        """
        from . import namespace
        if namespace.selected(self.io): return namespace.execution_budget(self)
        self.check()
        day=importlib.import_module('qf_d_day_charge')
        checked_function(day,DAY_SHA,'recovery_observation')
        actual=day.recovery_observation(self.io.checkpoint)
        used=actual.get('owned_day_reserved_bytes');prior=self.before['day']['owned_day_reserved_bytes']
        need(actual.get('pending_charge_unknown') is False and type(used) is int and used>=prior and
             actual['business_day']==self.before['usage']['business_day'],
             'finite_parent_current_day_charge_UNKNOWN_or_decreased')
        base=resources.project(self.worker,self.io,self.before['native'],self.before['usage'],
            self.before['day'],self.before['canonical'],self.before['owned'],self.before['queues'],
            at=self.before['at'])
        requested=self.io.owner.request(self.task)['persistent_growth_bound_bytes']
        need(base['d_project_net_growth_bytes']+base['d_retained_growth_reservation_bytes']+
             requested+(used-prior)<=2_000_000_000,'finite_parent_additional_day_charges_exceed_budget')
        self.check()
        return True
    def check(self):
        from . import loaded
        loaded.instance(self,sys.modules[__name__],'Window')
        need(not self.closed and self.failed is None and self.worker._research_d_io is self.io and
             self.io._task==self.task,'finite_parent_window_original_task_changed')
        self.io.validate_current()
        loaded.instance(self.auth,storage_authorization,'StorageAuthorization')
        loaded.instance(self.effects,parent_effects,'ParentEffects')
        self.auth.check()
        need(type(self.C) is self.C_module.Window and type(self.C.check) is types.MethodType and
             self.C.check.__self__ is self.C and self.C.check.__func__ is self.C_module.Window.check,
             'finite_parent_actual_C_window_method_required')
        self.C.check()
        now=datetime.now(timezone.utc);tick=time.monotonic()
        need(self.started<=now and self.last<=tick and tick-self.tick<=2400,
             'finite_parent_window_clock_bound')
        need(resources.typed_io.original_io.c.instant(self.before['at'])<=now and
             resources.typed_io.original_io.c.v2.business_window(now.isoformat())['start']==
             resources.typed_io.original_io.c.v2.business_window(self.before['at'])['start'],
             'finite_parent_window_business_day_changed')
        self.last=tick
        return True
    def occupy(self,kind,path,size=0):
        self.check();self.effects.occupy(kind,path,size);self.check()
    def metadata(self,path,count):
        need(type(count) is int and 1<=count<=16,'finite_parent_metadata_call_bound')
        for _ in range(count):self.occupy('metadata',path,512*1024)
    def mkdir(self,path):
        path=Path(path);cp=importlib.import_module('qf_d_storage.checkpoint')
        checked_function(cp,CP_SHA,'plain');cp.plain(path)
        if path.is_dir():return
        # Count every newly created ancestor, rather than silently assigning
        # one effect to recursive mkdir. Parent checks remain plain/no-alias.
        missing=[];cursor=path
        while not cursor.is_dir():
            cp.plain(cursor);contract.within(str(cursor),self.io.scope['persistent_roots'])
            missing.append(cursor);need(len(missing)<=32,'finite_parent_directory_depth_bound')
            cursor=cursor.parent
        for target in reversed(missing):
            self.occupy('directory',target)
            target.mkdir(parents=False,exist_ok=False);cp.plain(target)
            self.check()
    def bind_CP_writers(self):
        cp=self.io.checkpoint;module=importlib.import_module('qf_d_storage.checkpoint')
        resources.original_reads(self.io,importlib.import_module('qf_d_resource_producer'),
                                 importlib.import_module('qf_d_day_charge'))
        for name in ('read','load','sync_directory'):
            expected=checked_method(module,CP_SHA,'Checkpoint',name)
            actual=getattr(cp,name,None)
            need(type(actual) is types.MethodType and actual.__self__ is cp and actual.__func__ is expected,
                 'finite_parent_original_CP_dependency_method_required')
        checked_method(module,CP_SHA,'Checkpoint','owned',decorated=True)
        owned=cp.owned
        need(type(owned) is types.MethodType and owned.__self__ is cp and
             owned.__func__ is module.Checkpoint.owned,'finite_parent_original_CP_owned_required')
        from . import loaded
        raw=read_source(module.__file__,CP_SHA)
        code=compile(raw,module.__file__,'exec',dont_inherit=True)
        node=next(n for n in ast.parse(raw).body if isinstance(n,ast.ClassDef) and n.name=='Checkpoint')
        declaration=next(n for n in node.body if isinstance(n,ast.FunctionDef) and n.name=='owned')
        loaded.function(owned.__func__,nested(code,'Checkpoint','owned'),declaration,module,code,
                        klass=module.Checkpoint)
        declared=nested(compile(read_source(module.__file__,CP_SHA),module.__file__,'exec',dont_inherit=True),
                        'Checkpoint','<lambda>')
        need(type(cp.fault) is types.FunctionType and cp.fault.__globals__ is vars(module) and
             cp.fault.__code__==declared and not cp.fault.__closure__,
             'finite_parent_original_CP_fault_callback_required')
        # Exact original functions execute. Only these instance-local entry
        # wrappers account source-owned writes; class/public modules unchanged.
        for name in ('immutable','commit'):
            checked_method(module,CP_SHA,'Checkpoint',name)
            original=getattr(cp,name)
            need(type(original) is types.MethodType and original.__self__ is cp and
                 original.__func__ is getattr(module.Checkpoint,name),
                 'finite_parent_original_CP_writer_required')
            self.original_writers[name]=original
        window=self
        immutable=self.original_writers['immutable'];commit=self.original_writers['commit']
        def counted_immutable(actual,kind,value):
            need(actual is cp,'finite_parent_CP_instance_changed')
            raw=resources.typed_io.original_io.c.encoded(value)
            window.occupy('metadata',cp.path,len(raw))
            return immutable(kind,value)
        def counted_commit(actual,state,old_head,boundary,operation):
            need(actual is cp,'finite_parent_CP_instance_changed')
            # Intent and replaceable head are additional to immutable records.
            window.metadata(cp.path,2)
            return commit(state,old_head,boundary,operation)
        cp.immutable=types.MethodType(counted_immutable,cp)
        cp.commit=types.MethodType(counted_commit,cp)
        self.writer_hooks={'immutable':cp.immutable,'commit':cp.commit}
    def failure(self,error):
        if self.failed is None:self.failed=error
        return self.effects.close_failure(self.failed)
    def close(self):
        if self.closed:return
        cp=self.io.checkpoint
        changed=None
        for name in self.original_writers:
            # A foreign replacement is retained as a failure, never removed
            # under the pretense of restoring this window's own hook.
            if vars(cp).get(name) is self.writer_hooks.get(name):delattr(cp,name)
            elif changed is None:changed=ValueError('finite_parent_CP_hook_changed_before_close')
        self.auth.close();self.closed=True
        try:self.C.close()
        except BaseException as error:
            if changed is None:changed=error
        if changed is not None:raise changed

def post_effect(before,post,scope_sha256,business_day,reserved_growth):
    """Conservative project interval growth, with no deletion/alias credit.

    This uses an actual pre-effect lower and post-effect upper allocation
    observation. A shared concurrent increase can therefore hold this task;
    it is never attributed away or disguised as a zero task contribution.
    """
    from . import namespace
    if before.get('schema')=='r19_finite_namespace_usage_v1':
        return namespace.interval(before,post,scope_sha256,business_day,reserved_growth)
    need(type(reserved_growth) is int and reserved_growth>0,
         'finite_parent_actual_reserved_growth_required')
    need(post['scope_sha256']==before['scope_sha256']==scope_sha256 and
         post['business_day']==before['business_day']==business_day and
         post['volume_id']==before['volume_id'],'finite_parent_terminal_scope_day_or_volume_changed')
    low=before.get('current_stock_lower_bytes');high=post.get('current_stock_upper_bytes')
    need(type(low) is int and type(high) is int and 0<=low and 0<=high,
         'finite_parent_actual_interval_allocation_UNKNOWN')
    need(resources.typed_io.original_io.c.instant(before['observed_at'])<=
         resources.typed_io.original_io.c.instant(post['observed_at']),
         'finite_parent_terminal_physical_clock_changed')
    need(type(post.get('daily_net_growth_upper_bytes')) is int and
         0<=post['daily_net_growth_upper_bytes']<=2_000_000_000,
         'finite_parent_actual_daily_overshoot_reconciliation_required')
    growth=max(0,high-low)
    need(growth<=reserved_growth,'finite_parent_actual_interval_overshoot_reconciliation_required')
    return dict(schema='typed_finite_physical_interval_receipt_r2',scope_sha256=scope_sha256,
        business_day=business_day,volume_id=post['volume_id'],
        before_sample_sha256=before['source_sample_sha256'],
        after_sample_sha256=post['source_sample_sha256'],interval_growth_upper_bytes=growth,
        reserved_growth_bytes=reserved_growth,daily_net_growth_upper_bytes=post['daily_net_growth_upper_bytes'],
        old_charge_released=False,refund=False,automatic_retry=False,execution_eligible=False)


def numeric_decision(worker,io,task,request,acquired,sample):
    from . import namespace
    result=namespace.numeric_decision(worker,io,task,request,acquired) if namespace.selected(io) else decision.project(worker,io,task,request,acquired)
    from . import metadata_window
    result['typed_metadata_effects']=dict(schema=metadata_window.SCHEMA,max_effects=metadata_window.MAX_EFFECTS,
        max_record_bytes=metadata_window.MAX_RECORD,reservation_bytes=metadata_window.RESERVATION)
    result.update(admission_allowed=True,execution_eligible=False,
        original_sample_sha256=resources.typed_io.original_io.c.digest(sample),
        authority='EXISTING_API_BOUND_TASK_AND_ORIGINAL_D_CLAIM_ONLY',
        global_writer_absence=False,all_writer_witness_created=False)
    return result


def allocation_unit():
    module=importlib.import_module('qf_d_finite_control')
    need(type(CONTROL_SHA) is str,'finite_parent_control_source_not_frozen')
    checked_function(module,CONTROL_SHA,'native_allocation_unit')
    unit=module.native_allocation_unit()
    need(type(unit) is int and 512<=unit<=2*1024**2 and unit&(unit-1)==0,
         'finite_parent_actual_allocation_unit_required')
    return unit


@contextmanager
def execution(io,task):
    from . import loaded,io as typed_module
    loaded.instance(io,typed_module,'TypedResearchDIO')
    io.validate_current()
    need(io.active is None and io._task is None,'finite_parent_nonreentrant_execution')
    io._validate_task(task)
    saved=deepcopy(task);io._task=saved;window=None;authorization=None;primary=None
    stage='TASK';attempted=False
    try:
        with io._guard():
            request=deepcopy(io.owner.request(saved))
            need(type(request.get('persistent_growth_bound_bytes')) is int and
                 0<request['persistent_growth_bound_bytes']<=contract.MAX_REQUEST_GROWTH,
                 'finite_parent_original128MiB_growth_ceiling')
            need(io.owner.bounds_cover(saved,request,io.binding) is True,
                 'finite_parent_original_request_coverage_required')
            # The real producer must acquire every fact. No dict/complete flag
            # is accepted as an entry argument to execution.
            stage='RESOURCE';acquired=resources.acquire(io.worker)
            need(acquired.get('stage')=='COMPLETE','finite_parent_actual_resource_acquisition_required')
            state,head=io.checkpoint.load()
            need((state,head)==(acquired['state'],acquired['head']) and head is not None,
                 'finite_parent_CP_snapshot_changed')
            stage='STORAGE_AUTHORIZATION';loaded.module(storage_authorization)
            authorization=storage_authorization.prepare(io.worker,io,saved,request)
            stage='PLAN';plan=contract.parent_plan(saved,io.scope_hash,'freqtrade-2026.9-staged-v1' if saved['params'].get('freqtrade_version')=='2026.9' else 'FT2026.8_ORIGINAL_RESTRICTED_GRAPH')
            unit=allocation_unit();metadata=12*((512*1024+8192+unit-1)//unit)*unit+16*unit
            need(request['persistent_growth_bound_bytes']>=plan['reservation_bytes']+metadata,
                 'finite_parent_request_does_not_cover_metadata_and_plan')
            # Pre-read accepted typed shape is stored as an explicit new sample,
            # never relabelled a legacy all-writer/boundary sample.
            sample=dict(schema='r19_finite_namespace_pre_effect_sample_v1' if __import__('qf_typed_migration_r2.namespace',fromlist=['selected']).selected(io) else 'typed_finite_project_pre_effect_sample_v3',scope_sha256=io.scope_hash,
                observed_at=acquired['at'],business_day=acquired['usage']['business_day'],
                volume=deepcopy(acquired['usage']['volume']),
                day_usage=deepcopy(acquired['usage']),resource_wire=resources.project(io.worker,io,
                acquired['native'],acquired['usage'],acquired['day'],acquired['canonical'],
                acquired['owned'],acquired['queues'],at=acquired['at']),
                original_head_sha256=head,all_writer_witness=False,authority=False)
            preliminary=numeric_decision(io.worker,io,saved,request,acquired,sample)
            stage='CONTROL_WINDOW';loaded.module(sys.modules[__name__])
            window=Window(io,saved,plan,authorization,acquired)
            io._typed_window=window
            window.bind_CP_writers()
            day=importlib.import_module('qf_d_day_charge')
            checked_function(day,DAY_SHA,'reserve')
            operation=('typed-ft9-memory-r7:' if saved['params'].get('freqtrade_version')=='2026.9' else 'typed-ft8-v3:')+resources.typed_io.original_io.c.digest({'task_id':saved['task_id'],
                'input_sha256':request['input_sha256'],'plan':plan})
            # Reserve the full finite plan before any task data/directory effect.
            # Pending is the original first write and retains crash/UNKNOWN.
            window.metadata(io.checkpoint.path,3)
            stage='DAY_RESERVE';attempted=True
            charge=day.reserve(io.checkpoint,operation,request['input_sha256'],
                               plan['reservation_bytes'],unit)
            window.check()
            window.budget_check()
            stage='CP_RESERVE';io.checkpoint.save_sample(sample)
            def decide(actual):
                # The precharge increased only the source's known day charge.
                # Reserve must still re-evaluate inside original CP guard and
                # may not reuse a changed/foreign state or reset prior charge.
                expected,_=io.checkpoint.load()
                need(actual==expected and actual['scope_sha256']==state['scope_sha256'],
                     'finite_parent_reserve_CP_CAS_changed')
                need(all(actual['reservations'].get(k)==v for k,v in state['reservations'].items()),
                     'finite_parent_prior_reservations_changed')
                window.check();return deepcopy(preliminary)
            reserved=io.checkpoint.reserve(request,decide)
            need(reserved['replay'] is False,'finite_parent_old_task_no_reexecution')
            stage='STARTED';io.checkpoint.mark_started(saved['task_id'])
            paths=io.paths(saved['task_id'],request['input_sha256'])
            io.active={'task_id':saved['task_id'],'paths':paths,'decision':preliminary}
            io.active['typed_day_charge']=charge
            window.budget_check()
            for path in paths.values():window.mkdir(path)
            layout=io.layout(saved['params'])
            for key in ('user_data_path','strategies_path','data_path','backtest_results_path','logs_path','reports_path'):
                window.mkdir(layout[key])
            window.check()
        stage='PARENT_CHILD';yield preliminary
        # Actual post-effect all11/day measurement, with the same original
        # claim and the retained numeric charge. Overshoot is a real failure.
        stage='POST_PHYSICAL'
        with io._guard():
            window.check()
            from .day_usage import capture
            from . import namespace
            post=namespace.capture(io.worker,io) if namespace.selected(io) else capture(io.worker,io);window.post=post
            receipt=post_effect(acquired['usage'],post,io.scope_hash,sample['business_day'],
                                request['persistent_growth_bound_bytes'])
            window.check()
        io._typed_last_physical_receipt=deepcopy(receipt)
    except BaseException as error:
        primary=error
        io._typed_first_failure=typed_failure.project(error,stage,saved['task_id'],attempted)
        if window is not None:window.failure(error)
        raise
    finally:
        io.active=None;io._task=None
        if window is not None:
            try:window.close()
            except BaseException as error:
                if primary is None:
                    io._typed_first_failure=typed_failure.project(error,'CLOSE',saved['task_id'],attempted)
                    raise
        elif authorization is not None:authorization.close()
        io._typed_window=None
