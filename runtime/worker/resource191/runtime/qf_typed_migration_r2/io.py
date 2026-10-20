"""Typed FT9 consumer over the exact current live IO/ACK/lease machinery.

FT8 delegates to the old source. FT9 adds an explicit task/READY/parent-effects
branch; original decision/reserve/STARTED/day/UNKNOWN mechanisms are inherited.
This module does not publish, initialize a CP, manufacture an Owner grant or
replace any public module. Actual Worker source must call this versioned entry.
"""
from copy import deepcopy
from pathlib import Path
import importlib
import types
import ast
import contextlib
import sys
from qf_typed_engine_r1.source import need, read_source, nested, checked_function, checked_method
from qf_typed_engine_r1 import binding as engine_binding
from . import contract, runtime_binding, validation
import qf_research_d_live as live
import qf_research_d_io as original_io

LIVE_SHA = 'e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca'
IO_SHA='fc7156529ccd32cd8519ccdb4e1474b4245f8d6184f1a6da4af34c5258856337'

def sources():
    from . import loaded
    base_raw=read_source(original_io.__file__,IO_SHA)
    base_compiled=compile(base_raw,original_io.__file__,'exec',dont_inherit=True)
    base_class=next(n for n in ast.parse(base_raw).body if isinstance(n,ast.ClassDef) and n.name=='ResearchDIO')
    for declaration in (n for n in base_class.body if isinstance(n,ast.FunctionDef)):
        loaded.function(vars(original_io.ResearchDIO)[declaration.name],
                        nested(base_compiled,'ResearchDIO',declaration.name),declaration,
                        original_io,base_compiled,klass=original_io.ResearchDIO)
    raw=read_source(live.__file__,LIVE_SHA)
    compiled=compile(raw,live.__file__,'exec',dont_inherit=True)
    tree=ast.parse(raw)
    need(live.LiveResearchDIO.__bases__==(original_io.ResearchDIO,),'actual_live_IO_base')
    need(live.OnDemandStorageOwner.__bases__==(live.LocalStorageOwner,),'actual_live_owner_base')
    for name in ('LiveResearchDIO','OnDemandStorageOwner'):
        klass=getattr(live,name)
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==name)
        for declaration in (n for n in node.body if isinstance(n,ast.FunctionDef)):
            loaded.function(vars(klass)[declaration.name],nested(compiled,name,declaration.name),
                            declaration,live,compiled,klass=klass)

    return live


def first_native_source(existing):
    from . import current
    kind=current.qualified_io(existing.worker,existing)
    need(kind=='FirstResearchDIO' and existing.binding['runtime']['version']=='2026.9'
         and existing.active is None and existing._task is None,
         'exact_idle_FT9_First_source_required')
    state,head=existing.checkpoint.load()
    current.lineage(existing.worker,existing,state,head)
    first=current.compatible_source().source_module('qf_d_first_adopt')[0]
    charge=state[first.CONTROL_FIELD]
    need(charge['used_bytes']>=256*1024*1024 and charge['charged_bytes']>=256*1024*1024
         and charge['refund'] is False,'first_original_nonzero_charge_retained')
    need(existing.owner.verify_runtime(existing.binding['runtime']) is True,
         'first_actual_FT9_runtime_changed')
    return state,head

def completed_first_phase(worker,existing,phase):
    from . import current
    compat=current.compatible_source()
    module,code,tree=compat.source_module('qf_d_finite_positive_operational_config_v6')
    klass=compat.qualify_class(module,code,tree,'ConfigPhase',(object,))
    compat.bound_instance(phase,klass)
    need(type(phase) is klass and phase.worker is worker and phase.control.worker is worker
         and phase.replaced and phase.memory_synced and phase.first_error is None
         and phase.attached_ft9_first_io is existing and worker._research_d_io is existing
         and phase.control.binding==existing.binding
         and phase.control.task['task_id']==worker.config.get('current_task')
         and phase.control.task['params'].get('D_first_adopt')==
             'original_finite_positive_D_operational_bootstrap_v2',
         'actual_completed_first_native_configuration_phase_required')
    phase.check();phase.clock()
    return True

class TypedResearchDIO(live.LiveResearchDIO):
    """Source-owned typed variant; never changes old CP or runtime in-place."""
    def __init__(self, existing, *, _first_phase=None):
        sources()
        if type(existing) is live.LiveResearchDIO:
            need(type(existing) is live.LiveResearchDIO and existing.active is None and existing._task is None and
                 existing.worker._research_d_io is existing and
                 type(existing.owner) is live.OnDemandStorageOwner and existing.owner.io is existing,
                 'actual_idle_live_IO_required')
        else:
            first_native_source(existing)
            if _first_phase is None:
                need(not existing.worker.config.get('current_task'),'typed_attach_worker_not_idle')
            else:
                completed_first_phase(existing.worker,existing,_first_phase)
        state, head = existing.checkpoint.load()
        need(head is not None, 'actual_existing_CP_head_required')
        # No original constructor mkdir occurs during adapter preparation.
        # Retain the exact physical CP object state and inherited methods; only
        # its guard is rebound to this typed claim state in a new memory object.
        self.__dict__.update(vars(existing))
        self.binding=deepcopy(existing.binding);self.scope=deepcopy(existing.scope)
        checkpoint=type(existing.checkpoint).__new__(type(existing.checkpoint))
        checkpoint.__dict__.update(vars(existing.checkpoint));checkpoint.guard=self._guard
        self.checkpoint=checkpoint
        need(self.checkpoint.load()==(state,head) and existing.checkpoint.load()==(state,head),
             'typed_readonly_clone_preserves_CP_head_and_old_charges')
        self._original_io = existing
        self._typed_route = None
        self._typed_route_task = None
        self._typed_parent_plan = None
        self._typed_window=None
        self._typed_last_physical_receipt=None
        self._typed_first_failure=None

    def execution(self,task):
        if task['params'].get('freqtrade_version','2026.8')=='2026.9':
            from qf_r19_native_cli_r1.dispatch import validate_request
            validate_request(self.worker,self,task)
        elif task['params'].get('freqtrade_version','2026.8')!='2026.8':
            raise ValueError('typed_migration_r2:FT9_ORIGINAL_CLI_EFFECTS_NOT_FINITE_PARENT_ROUTED')
        from .finite_execution import execution
        return execution(self,task)

    def ensure_dirs(self,layout):
        need(self._typed_window is not None and self.active is not None,'typed_finite_parent_window_required')
        for key in original_io.WRITE_KEYS:
            path=layout[key] if key!='config_path' else layout[key].parent
            self._typed_window.mkdir(path)

    def validate_current(self):
        from . import loaded
        loaded.instance(self,sys.modules[__name__],'TypedResearchDIO')
        sources()
        need(TypedResearchDIO.__bases__==(live.LiveResearchDIO,), 'typed_private_IO_base_changed')
        need(self.worker._research_d_io is self and self.owner.io is self and
             self.scope == self._original_io.scope and self.scope_hash == self._original_io.scope_hash and
             self.binding == self._original_io.binding and self.checkpoint.path == self._original_io.checkpoint.path,
             'typed_original_consumer_binding_changed')
        from . import current
        current.qualified_io(self.worker,self)
        state,head=self.checkpoint.load()
        current.lineage(self.worker,self,state,head)
        if self._task is not None and self._task['params'].get('freqtrade_version', '2026.8') == '2026.9':
            need(self._typed_route_task == original_io.input_identity(self._task), 'typed_route_task_changed')
            route = runtime_binding.resolve(self.worker, self, self._task)
            need(route == self._typed_route, 'typed_runtime_READY_changed')
        return True

    def observe_ack(self,payload,reply):
        from .metadata_window import observe_ack
        return observe_ack(self,payload,reply)

    def _settle_metadata(self,task_id,context=None):
        from .metadata_window import settle
        return settle(self,task_id)

    def _validate_task(self, task):
        if task['params'].get('freqtrade_version', '2026.8') == '2026.8':
            return validation.ft8(self, task)
        sources()
        from qf_r19_native_cli_r1.dispatch import validate_request
        validate_request(self.worker,self,task)
        route = runtime_binding.resolve(self.worker, self, task)
        plan = contract.parent_plan(task, self.scope_hash, 'freqtrade-2026.9-staged-v1')
        request = self.owner.request(task)
        need(request['input_sha256'] == original_io.input_identity(task) and
             all(type(request.get(k)) is int and request[k] >= plan['reservation_bytes']
                 for k in ('persistent_growth_bound_bytes','peak_bound_bytes')) and
             self.owner.bounds_cover(task, request, self.binding) is True,
             'typed_original_parent_effect_reservation_required')
        # Source-enforced parent-effects qualification is deliberately distinct
        # from a request's claimed coverage string. Missing source implementation
        # refuses before original execution can mkdir any task/cost paths.
        from .parent_effects import qualify
        qualify(self.worker, self, task, plan)
        self._typed_route = deepcopy(route)
        self._typed_route_task = original_io.input_identity(task)
        self._typed_parent_plan = deepcopy(plan)

    def layout(self, params):
        if params.get('freqtrade_version', '2026.8') == '2026.8':
            return original_io.ResearchDIO.layout(self, params)
        need(self.active is not None and self._task is not None and params == self._task['params'],
             'typed_STARTED_layout_required')
        self.validate_current()
        out = {key: Path(value) for key, value in self._typed_route['layout'].items()}
        user=self.active['paths']['userdir']
        out.update(user_data_path=user,strategies_path=user/'strategies',data_path=user/'data',backtest_results_path=user/'backtest_results',config_path=user/'config_quant_fabric_public.json',logs_path=self.active['paths']['logs'],reports_path=self.active['paths']['reports'])
        # Original staged runtime's deterministic D workspace remains explicit.
        # It is never substituted with C or hidden outside the parent inventory.
        for value in out.values(): contract.within(str(value), self.scope['persistent_roots'])
        return out

def prepare_existing(worker):
    from . import loaded
    loaded.module(sys.modules[__name__])
    existing = getattr(worker, '_research_d_io', None)
    need(not worker.config.get('current_task'), 'typed_attach_worker_not_idle')
    return TypedResearchDIO(existing)

def attach_prepared(worker, candidate):
    """Memory consumer selection by the source-owned Worker callsite only.

    Persistence/config CAS and source publication belong to Main's original
    adopted route. This helper does not write config or a migration receipt.
    """
    from . import loaded
    loaded.instance(candidate,sys.modules[__name__],'TypedResearchDIO')
    need(type(candidate) is TypedResearchDIO and candidate.worker is worker and
         worker._research_d_io is candidate._original_io and not worker.config.get('current_task') and
         candidate.active is None and candidate._task is None, 'typed_idle_CAS')
    prior = candidate._original_io
    need(candidate.checkpoint.load() == prior.checkpoint.load(), 'typed_attach_CP_changed')
    worker._research_d_io = candidate
    candidate.owner.io = candidate
    try: candidate.validate_current()
    except BaseException:
        worker._research_d_io = prior; candidate.owner.io = prior
        raise
    return candidate

def attach_completed_first(worker,existing,phase):
    """One Source-qualified first-init capability, not caller task flags.

    Original configuration phase retains real claim/Host/C windows here. No CP
    constructor/write, grant, zero baseline or class cast is performed.
    """
    from . import loaded
    loaded.module(sys.modules[__name__])
    completed_first_phase(worker,existing,phase)
    candidate=TypedResearchDIO(existing,_first_phase=phase)
    with worker._research_d_state_lock:
        completed_first_phase(worker,existing,phase)
        need(candidate.checkpoint.load()==existing.checkpoint.load(),
             'typed_completed_first_CP_changed')
        phase.clock()
        worker._research_d_io=candidate;candidate.owner.io=candidate
        try:
            candidate.validate_current()
        except BaseException:
            worker._research_d_io=existing;candidate.owner.io=existing
            raise
    return candidate
