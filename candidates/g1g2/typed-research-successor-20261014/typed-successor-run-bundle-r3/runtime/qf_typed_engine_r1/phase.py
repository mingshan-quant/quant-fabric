"""Actual admitted CP/day/lease phase; UNKNOWN refuses, never creates a grant."""
from copy import deepcopy
from datetime import datetime, timezone
import importlib
from .source import need, read_source, checked_function, checked_method
from . import binding

IO_SHA = '4626f1da89c31ddb860510a3901e4a0d9c2d809659f177d7d31065ba380c8ea2'
OWNER_SHA = '2e2444d3fa7ef73da567f5b79694e0b2d37b0fac4f489450d1e06e9b31d24a1a'
DAY_SHA = 'fa6b04a2cd8942a34e0cd860bd324a189165431cb645b98e01ec519000bc42b8'
RESOURCE_SHA = 'a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c'
CAP = 2_000_000_000
HEADROOM = 20 * 1024**3

class RunningPhase:
    """One original STARTED claim; legal renewal extends only its own lease.

    This is a run-time recheck, not the complete first-adopt or resource producer.
    Missing day attribution, CP record, native facts or original IO source refuses.
    """
    def __init__(self, worker, guard):
        self.worker = worker
        self.engine = binding.engine(guard)
        self.budget = self.engine.engine2_budget(guard)
        self.io_module = importlib.import_module('qf_research_d_io')
        self.day = importlib.import_module('qf_d_day_charge')
        self.resources = importlib.import_module('qf_d_resource_producer')
        self.owner_module = importlib.import_module('qf_research_d_owner')
        self.io = getattr(worker, '_research_d_io', None)
        need(type(self.io) is self.io_module.ResearchDIO and self.io.worker is worker,
             'actual_admitted_IO_required')
        need(type(self.io.owner) is self.owner_module.LocalStorageOwner and self.io.owner.worker is worker,
             'actual_original_owner_required')
        need(type(self.io._task) is dict, 'actual_claimed_task_required')
        self.task = deepcopy(self.io._task)
        self.last_lease = None
        self.used = None
        self.started_day = None
        self.check()

    def __call__(self):
        return self.check()

    def check(self):
        read_source(self.io_module.__file__, IO_SHA)
        read_source(self.owner_module.__file__, OWNER_SHA)
        checked_method(self.owner_module, OWNER_SHA, 'LocalStorageOwner', 'guard', decorated=True)
        checked_method(self.io_module, IO_SHA, 'ResearchDIO', '_guard', decorated=True)
        checked_function(self.day, DAY_SHA, 'recovery_observation')
        checked_function(self.resources, RESOURCE_SHA, 'native_memory_and_D')
        need(getattr(self.worker, '_research_d_io', None) is self.io and self.io._task == self.task and
             type(self.io.active) is dict and self.io.active.get('task_id') == self.task['task_id'] and
             self.io.active.get('decision', {}).get('admission_allowed') is True,
             'original_admission_changed')
        budget = self.budget
        need(budget['task_id'] == self.task['task_id'] and budget['claim_id'] == self.task['claim_id'] and
             budget['worker_generation'] == self.task['worker_generation'] == self.worker._runtime_instance_id and
             budget['runtime_source_hash'] == self.worker._runtime_source_hash and
             budget['params_sha256'] == self.io_module.c.digest(self.task['params']),
             'original_task_runtime_changed')
        with self.io._guard() as boundary:
            need(boundary['claim_id'] == self.task['claim_id'] and
                 boundary['generation'] == self.task['worker_generation'], 'original_lease_identity_changed')
            lease = self.io_module.c.instant(boundary['lease_expires_at'])
            need(self.last_lease is None or lease >= self.last_lease, 'lease_regressed')
            state, head = self.io.checkpoint.load()
            record = state.get('reservations', {}).get(self.task['task_id'])
            need(type(record) is dict and record.get('status') == 'STARTED' and
                 record.get('claim_id') == boundary['claim_id'] and
                 record.get('generation') == boundary['generation'] and
                 record.get('request', {}).get('input_sha256') == self.io_module.input_identity(self.task),
                 'original_STARTED_record_required')
            peak = record['request'].get('peak_bound_bytes')
            need(type(peak) is int and peak > 0, 'original_peak_UNKNOWN')
            day = self.day.recovery_observation(self.io.checkpoint)
            need(day.get('pending_charge_unknown') is False and type(day.get('owned_day_reserved_bytes')) is int and
                 0 <= day['owned_day_reserved_bytes'] <= CAP and day['checkpoint_head_sha256'] == head,
                 'day_charge_UNKNOWN_or_changed')
            resources = self.resources.native_memory_and_D()
            need(all(type(resources.get(k)) is int for k in ('ram_total_bytes', 'ram_available_bytes', 'd_free_bytes')) and
                 resources['ram_total_bytes'] > 0 and resources['ram_available_bytes'] >=
                 (resources['ram_total_bytes'] + 3) // 4 and resources['d_free_bytes'] >= max(HEADROOM, 2 * peak),
                 'native_RAM_or_D_headroom')
            now = datetime.now(timezone.utc)
            current_day = self.day.day(now)
            need(now < lease and current_day == day['business_day'] and
                 (self.started_day is None or current_day == self.started_day), 'day_or_lease_changed')
            need(self.used is None or day['owned_day_reserved_bytes'] >= self.used, 'old_charge_decreased')
        self.last_lease = lease
        self.used = day['owned_day_reserved_bytes']
        self.started_day = current_day
        return {'schema': 'typed_running_phase_r1', 'lease_rechecked': True,
                'day_charge_retained': True, 'new_admission': False}
