"""Actual preserved FT8 execution -> finite cached parent -> private child.

This function is called by a method-preserving actual Worker composition. It
does not construct arbitrary argv or a grant. The original consumer verifies
the exact Worker-generated command/metadata destinations and immutable inputs.
"""
from copy import deepcopy
from contextlib import contextmanager
import importlib
from qf_typed_engine_r1 import binding
from . import ft8_continuation as continuation
from qf_typed_engine_r1.source import need, read_source, checked_function
from . import io as typed_io
from .phase import RunningPhase
from . import ft8_private
from . import loaded

PARENT_SHA='0e620f669a86ad587784588911d748f8a678bada8add34f36967feabe6874a30'

@contextmanager
def execution_boundary(io,task):
    if io.active is None:
        with io.execution(task) as admission:yield admission
        return
    need(io._task==task and io.active.get('task_id')==task['task_id'] and
         io.active.get('decision',{}).get('admission_allowed') is True,
         'ft8_existing_active_original_task_required')
    with io._guard() as boundary:
        state,_=io.checkpoint.load();record=state.get('reservations',{}).get(task['task_id'])
        need(type(record) is dict and record.get('status')=='STARTED' and
             record.get('claim_id')==boundary['claim_id']==task['claim_id'] and
             record.get('generation')==boundary['generation']==task['worker_generation'] and
             record.get('request',{}).get('input_sha256')==typed_io.original_io.input_identity(task),
             'ft8_existing_actual_STARTED_required')
        yield deepcopy(io.active['decision'])

def run_process(worker,task,argv,*,layout,metadata_prepare,cwd,env,timeout):
    typed_io.sources()
    io=getattr(worker,'_research_d_io',None)
    need(type(io) in (typed_io.live.LiveResearchDIO,typed_io.TypedResearchDIO) and io.worker is worker,
         'ft8_actual_live_IO_required')
    need(task['params'].get('freqtrade_version','2026.8')=='2026.8','ft8_only_entry')
    saved=deepcopy(task);params=saved['params']
    need(params.get('D_ft_child_export')=='original_ft2026_8_child_parent_restricted_export_v3',
         'ft8_source_selected_child')
    loaded.module(ft8_private)
    parent=ft8_private.load('qf_d_ft2026_8_parent_preparation_cached')
    read_source(parent.__file__,PARENT_SHA)
    checked_function(parent,PARENT_SHA,'prepare_parent_inputs')
    checked_function(parent,PARENT_SHA,'context')
    # This preserves the real IO decision/reserve/STARTED/write-before-data
    # order. It cannot become a diagnostic-selector or first-adopt bypass.
    with execution_boundary(io,saved) as admission:
        need(admission.get('admission_allowed') is True,'ft8_original_D_admission_required')
        # Cached data uses the exact READY-bound retained artifact path. The
        # original consumer-generated command must use that same layout; an
        # old blank per-task datadir cannot silently replace it.
        _,expected_layout,_,_,_=parent.context(worker,io,saved['task_id'],params)
        need(dict(layout)==expected_layout,'ft8_exact_cached_layout_required')
        receipt=parent.prepare_parent_inputs(worker,saved['task_id'],params)
        need(receipt['refund'] is False and receipt['automatic_retry'] is False and
             type(receipt['native_file_data_allocated_bytes']) is int,
             'ft8_actual_parent_allocation_receipt')
        engine=importlib.import_module('qf_deterministic_preengine')
        checked_function(engine,binding.ENGINE_SHA,'prepare_launch_guard')
        # Original authenticated API readback follows parent prep, so its
        # five-second launch TTL is not consumed by large cached input hashes.
        guard=engine.prepare_launch_guard(worker,saved['task_id'],params)
        phase=RunningPhase(worker,guard);phase.check()
        result=continuation.run_process(worker,argv,layout=layout,metadata_prepare=metadata_prepare,
            cwd=cwd,env=env,timeout=timeout,before_launch=guard)
        phase.check()
        ft8_private.recheck_all()
        read_source(parent.__file__,PARENT_SHA)
        result['D_ft8_parent_preparation']=receipt
        return result

def heartbeat_projection(worker):
    """Source-owned existing heartbeat field projection, not another publisher.

    Call the bounded acquisition from the original safe Worker stage; consumers
    must treat partial output as incomplete. Main owns actual scheduling/source
    composition, so no concurrent publisher/daemon is created here.
    """
    from .resources import produce
    return produce(worker)
