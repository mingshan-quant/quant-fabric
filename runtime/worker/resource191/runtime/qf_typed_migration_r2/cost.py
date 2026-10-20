"""Versioned current-live phase binding; R1 cost/private Job source untouched."""
from types import FunctionType
from qf_typed_engine_r1 import cost as original
from qf_typed_engine_r1.source import need
from .phase import RunningPhase

def _scoped(name):
    fn = getattr(original, name)
    namespace = dict(fn.__globals__)
    namespace['RunningPhase'] = RunningPhase
    scoped = FunctionType(fn.__code__, namespace, fn.__name__, fn.__defaults__)
    scoped.__kwdefaults__ = dict(fn.__kwdefaults__ or {})
    return scoped

def prepare_producer(worker, task_id, params, *, before_launch):
    return _scoped('prepare_producer')(worker, task_id, params, before_launch=before_launch)

def producer_command(prepared, metadata_prepare, arguments):
    need(type(prepared.phase) is RunningPhase, 'current_live_cost_phase')
    return _scoped('producer_command')(prepared, metadata_prepare, arguments)

def run_producer(worker, prepared, command, environment, *, before_launch):
    return _scoped('run_producer')(worker, prepared, command, environment, before_launch=before_launch)
