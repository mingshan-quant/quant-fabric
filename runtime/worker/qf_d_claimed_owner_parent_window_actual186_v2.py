"""Four-callback exclusion using the original owner before D first adoption.

No admitted IO is manufactured. The original first-adopt checks, Host/config
custody, physical writer fence, current P and budget remain caller obligations.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
import time

import qf_d_controlled_parent_participants_v1 as gate
import qf_d_current_owner_domain as source

GATE_SHA = '660a0cb6a0b57c9e8413b348a78a246a6591c47348a1c5b4e0852b57e9705057'
LIVE_SHA = '48d0b572411592ab80ce77052892401c4e15cfc2a16401343f04cf5dcfac7a0d'
OWNER_SHA = 'd79c32b9541e49692b2ef9962f0451b2ebca859d542764ec006eca6a0754ccfa'


def pins(owner):
    values = {}
    for name in ('__init__', 'guard', 'verify_runtime'):
        values.update(source.method_source(owner, name))
    gate.need(len(values) == 2 and set(values.values()) == {LIVE_SHA, OWNER_SHA},
        'exact_original_first_adopt_owner_sources_required')
    function = owner.__init__.__func__
    module = sys.modules.get(function.__module__)
    gate.need(module is not None and vars(module) is function.__globals__
        and type(owner) is vars(module).get('OnDemandStorageOwner'),
        'exact_original_OnDemandStorageOwner_required')
    raw, _ = source.read(Path(gate.__file__).absolute(), 1024*1024)
    gate.need(hashlib.sha256(raw).hexdigest() == GATE_SHA,
        'reviewed_parent_gate_source_changed')
    return values


class Window(gate.Window):
    def __init__(self, worker, task, binding, owner):
        self.worker = worker
        self.task = deepcopy(task)
        self.binding = deepcopy(binding)
        self.scope = deepcopy(binding['scope'])
        self.owner = owner
        self.epoch = gate.actual(worker)
        self.closed = False
        self.started = datetime.now(timezone.utc)
        self.tick = time.monotonic()
        self.owner_pins = pins(owner)
        self.current_owner()
        gate.need(gate.methods(worker) == self.epoch.pins,
            'installed_participant_source_changed')
        with owner.guard(self.task) as boundary:
            self.boundary = deepcopy(boundary)
            gate.need(boundary['scope_sha256'] == binding['scope_sha256']
                and boundary['task_id'] == self.task['task_id']
                and boundary['claim_id'] == self.task['claim_id']
                and boundary['generation'] == self.epoch.identity[1],
                'original_first_adopt_claim_scope_required')
        gate.need(pins(owner) == self.owner_pins
            and gate.methods(worker) == self.epoch.pins,
            'after_original_guard_source_changed')
        self.current_owner()
        with gate.locked(self.epoch):
            gate.actual(worker)
            gate.need(self.epoch.window is None and not self.epoch.inflight,
                'inflight_managed_writer_or_window_refuses_no_force')
            now = datetime.now(timezone.utc)
            expiry = datetime.fromisoformat(boundary['lease_expires_at'].replace('Z', '+00:00'))
            gate.need(expiry.utcoffset() is not None and self.started <= now < expiry
                and 0 <= time.monotonic()-self.tick <= 5, 'terminal_custody_clock')
            self.epoch.window = self

    def current_owner(self):
        gate.need(self.owner.worker is self.worker and self.owner.binding == self.binding
            and self.owner.scope == self.scope
            and self.owner.scope_hash == self.binding['scope_sha256'],
            'actual_first_adopt_owner_binding_changed')

    def observation(self):
        gate.need(not self.closed, 'window_closed')
        self.current_owner()
        with gate.locked(self.epoch):
            gate.actual(self.worker)
            gate.need(self.epoch.window is self and not self.epoch.inflight,
                'managed_exclusion_changed')
            return dict(schema='original_claimed_owner_four_callbacks_finite_exclusion_v1',
                covered_callbacks=list(gate.KINDS), worker_generation=self.epoch.identity[1],
                runtime_source_sha256=self.epoch.identity[2], source_pins=dict(self.epoch.pins),
                active_managed_callback_count=0, scope=deepcopy(self.scope),
                project_all_writers_fenced=False, full_external_pending_complete=False,
                old_queue_and_charge_released=False, physical_all11_growth_qualified=False,
                D_admission_created=False, first_adoption_performed=False)

    def close(self):
        if self.closed:
            return
        try:
            self.current_owner()
            gate.need(pins(self.owner) == self.owner_pins
                and gate.methods(self.worker) == self.epoch.pins,
                'terminal_original_owner_or_participant_source_changed')
            with self.owner.guard(self.task) as terminal:
                expected = dict(terminal, lease_expires_at=self.boundary['lease_expires_at'],
                    source=self.boundary.get('source'))
                initial = dict(self.boundary, source=self.boundary.get('source'))
                gate.need(type(terminal.get('source')) is str and bool(terminal['source'])
                    and expected == initial and datetime.fromisoformat(
                    terminal['lease_expires_at'].replace('Z', '+00:00')) >= datetime.fromisoformat(
                    self.boundary['lease_expires_at'].replace('Z', '+00:00')),
                    'terminal_claim_changed_or_lease_regressed')
            self.current_owner()
            gate.need(pins(self.owner) == self.owner_pins
                and gate.methods(self.worker) == self.epoch.pins,
                'terminal_after_guard_source_changed')
            with gate.locked(self.epoch):
                gate.actual(self.worker)
                gate.need(self.epoch.window is self and not self.epoch.inflight,
                    'terminal_managed_exclusion_changed')
                now = datetime.now(timezone.utc)
                expiry = datetime.fromisoformat(terminal['lease_expires_at'].replace('Z', '+00:00'))
                gate.need(expiry.utcoffset() is not None and self.started <= now < expiry
                    and time.monotonic() >= self.tick, 'terminal_close_clock_or_lease')
                self.epoch.window = None
                self.closed = True
        except BaseException as error:
            if self.epoch.closed_error is None:
                self.epoch.closed_error = error
            raise self.epoch.closed_error
