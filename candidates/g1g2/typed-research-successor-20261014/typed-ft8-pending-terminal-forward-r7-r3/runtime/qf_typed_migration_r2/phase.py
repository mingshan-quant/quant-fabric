"""Current live IO typed phase; same original CP/day/native/lease checks."""
from copy import deepcopy
import importlib
import types
from qf_typed_engine_r1 import phase as base_phase, binding
from qf_typed_engine_r1.source import need
from . import io as typed_io

class RunningPhase(base_phase.RunningPhase):
    """Recognize exact source-owned Live/typed variants by their actual behavior.

    Unlike R1's legacy LocalStorageOwner assumption this verifies and uses the
    current OnDemandStorageOwner and original MetadataCheckpoint machinery.
    """
    def __init__(self, worker, guard):
        typed_io.sources()
        self.worker = worker; self.engine = binding.engine(guard)
        self.budget = self.engine.engine2_budget(guard)
        self.io_module = importlib.import_module('qf_research_d_io')
        self.day = importlib.import_module('qf_d_day_charge')
        self.resources = importlib.import_module('qf_d_resource_producer')
        self.owner_module = importlib.import_module('qf_research_d_owner')
        self.io = getattr(worker, '_research_d_io', None)
        need(type(self.io) in (typed_io.live.LiveResearchDIO, typed_io.TypedResearchDIO) and
             self.io.worker is worker and type(self.io.owner) is typed_io.live.OnDemandStorageOwner and
             self.io.owner.io is self.io and type(self.io._task) is dict, 'actual_current_live_typed_IO')
        self.task = deepcopy(self.io._task)
        self.last_lease = self.used = self.started_day = None
        self.check()

    def check(self):
        typed_io.sources()
        if type(self.io) is typed_io.TypedResearchDIO:
            from . import loaded
            loaded.instance(self.io,typed_io,'TypedResearchDIO')
            self.io.validate_current()
            need(self.io._typed_window is not None,'typed_running_finite_window_required')
            loaded.instance(self.io._typed_window,__import__(__package__+'.finite_execution',fromlist=['Window']),'Window')
            self.io._typed_window.budget_check()
        namespace=dict(base_phase.RunningPhase.check.__globals__)
        namespace['IO_SHA']=typed_io.IO_SHA
        namespace['OWNER_SHA']='0ca4b873be03ec624c1ed4c4e22e48da0746c81928f2c116a9f0733086e404d9'
        check=types.FunctionType(base_phase.RunningPhase.check.__code__,namespace,'check',
                                 base_phase.RunningPhase.check.__defaults__)
        value = check(self)
        typed_io.sources()
        return value
