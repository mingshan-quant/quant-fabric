"""Keep public180 helpers installed; private Engine2 Job is independently pinned."""
import importlib
from .source import need, checked_function, checked_class, read_source

PROCESS_SHA = '1eabb6414d3765dd8672d39c7af9a21131d24f5ecc65cc35bc68b4b38de7bbc5'
ENGINE_SHA = '5cd3b517e87d36e9d2fc7b6d5b7f2a9b44b26062bb38defbe057a363079a3429'
PUBLIC_HEALTH_SHA = '3d3d188505cb798fd65e8e4a8da1e15f6c23bd40dca0ad20293ee71a503ea07f'
PUBLIC_PROCESS_SHA = '25827740b11bd9bf08c5fec0059569a714e4f84501f4ee7cc8bf03d0efd1c326'
PUBLIC_COST_SHA = '1f0d19d841fcc7f22732d1ddd5623a69824f288099f7403c91deb3a43d99da4d'

def engine(guard):
    module = importlib.import_module('qf_deterministic_preengine')
    for name in ('is_engine2_launch_guard', 'engine2_budget', 'compose_launch_guard'):
        checked_function(module, ENGINE_SHA, name)
    need(module.is_engine2_launch_guard(guard), 'sealed_guard_required')
    return module

def jobs(guard):
    engine(guard)
    from . import process_scope
    read_source(process_scope.__file__, PROCESS_SHA)
    # Registry/source-read methods and all ProcessScope methods are qualified
    # by the existing restricted factory before native root creation.
    checked_function(process_scope, PROCESS_SHA, 'read_live_job_snapshot')
    checked_class(process_scope, PROCESS_SHA, 'ProcessScope')
    return process_scope

def public_cost():
    module = importlib.import_module('qf_freqtrade_cost_consumer')
    for name in ('prepare_producer', 'producer_command', 'run_producer', 'live_context', 'persist_original', 'canonical'):
        checked_function(module, PUBLIC_COST_SHA, name)
    for name, pin in (('qf_process_scope', PUBLIC_PROCESS_SHA),
                      ('qf_freqtrade_candidate_health', PUBLIC_HEALTH_SHA)):
        public = importlib.import_module(name)
        read_source(public.__file__, pin)
    return module
