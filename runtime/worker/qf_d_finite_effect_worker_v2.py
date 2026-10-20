"""Actual before-D-effect registration inside original claimed/C windows.

No checkpoint/head is needed. The original authenticated Hub client is used
exactly once; the canonical occupied promise survives missing ACK, lease expiry
and terminal task status. This source is an independently deployable participant,
not a generator of global P=0 or an alternative research admission path.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
import time

import qf_d_finite_effect_protocol_v2 as p
import qf_d_controlled_parent_participants_v1 as gate
import qf_d_current_owner_domain as original
import qf_d_claimed_owner_parent_window_actual186_v2 as claimed
import qf_d_ft2026_8_parent_control_window_actual186_v2 as parent_C
import qf_research_d_live as live

SEAL = object()
PINS = {
    'qf_d_controlled_parent_participants_v1':'660a0cb6a0b57c9e8413b348a78a246a6591c47348a1c5b4e0852b57e9705057',
    'qf_d_current_owner_domain':'5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6',
    'qf_d_claimed_owner_parent_window_actual186_v2':'6e6603ab91acf054cd382797ed3d21237b92eba5edaa90a019c1bfb8b6d7873c',
    'qf_d_ft2026_8_parent_control_window_actual186_v2':'6ef4478f07ea88e99220e2832074f2cc50f3cc04ab62cb18b4761cc156bd1dcd',
    'qf_research_d_live':'e82472aae0dcab528a52b1f6934091f45c5ed9f22a6aacd25cc4a91259a264ca',
    'qf_d_maintenance_source_reader_v1':'45001e7c7dc77989181320823b216eec920ac38a86b327c6de2f8a4d1a95bca2',
}


def sources():
    values = {}
    for name, sha in PINS.items():
        module = sys.modules.get(name)
        p.need(module is not None, 'PARTICIPANT_IMPORT')
        raw, _ = original.read(Path(module.__file__).absolute(), 1048576)
        values[name] = hashlib.sha256(raw).hexdigest()
        p.need(values[name] == sha, 'ORIGINAL_PARTICIPANT_SOURCE_CHANGED')
    for module in (p, sys.modules[__name__]):
        path = Path(module.__file__).absolute()
        raw, _ = original.read(path, 131072)
        values[module.__name__] = hashlib.sha256(raw).hexdigest()
    return values


class Window:
    """Consume original windows, never accept caller exclusion/P receipts."""
    def __init__(self, worker, task, owner, claim_window, C_window):
        p.need(type(owner) is live.OnDemandStorageOwner
            and type(claim_window) is claimed.Window and type(C_window) is parent_C.Window
            and owner.worker is worker and claim_window.worker is worker
            and claim_window.owner is owner and C_window.worker is worker,
            'ACTUAL_ORIGINAL_WINDOWS')
        self.seal = SEAL
        self.worker, self.owner = worker, owner
        self.claim_window, self.C_window = claim_window, C_window
        self.task = deepcopy(task)
        p.need(claim_window.task == self.task and claim_window.binding == owner.binding,
               'ACTUAL_TASK_OWNER_SCOPE')
        self.binding = deepcopy(owner.binding)
        self.scope = deepcopy(owner.scope)
        self.volume = C_window.D_volume
        self.source_pins = sources()
        self.owner_pins = original.method_source(owner, 'guard')
        self.client_pins = {}
        for name in ('post','_request','open'):
            self.client_pins.update(original.method_source(worker.client, name))
        self.claim_method_pins = original.method_source(worker, '_claim_context_for_task')
        self.identity = (worker.node_id, worker._runtime_instance_id, worker._runtime_source_hash)
        self.started, self.tick = datetime.now(timezone.utc), time.monotonic()
        self.first_failure = None
        self.reply = self.cut = None
        self.sent = False
        self.lease_end = None
        self.check()

    def clock(self):
        """Last pure observation; no source/native/custody read follows it."""
        now=datetime.now(timezone.utc)
        p.need(self.lease_end is not None and self.started<=now<self.lease_end
            and 0<=time.monotonic()-self.tick<=p.WINDOW_SECONDS, 'FINITE_ORIGINAL_LEASE_WINDOW')

    def check(self):
        p.need(self.seal is SEAL and self.identity == (self.worker.node_id,
            self.worker._runtime_instance_id, self.worker._runtime_source_hash), 'WORKER_IDENTITY_CHANGED')
        if self.first_failure is not None:
            raise self.first_failure
        client_pins = {}
        for name in ('post','_request','open'):
            client_pins.update(original.method_source(self.worker.client, name))
        p.need(self.source_pins == sources()
            and self.owner_pins == original.method_source(self.owner, 'guard')
            and self.client_pins == client_pins
            and self.claim_method_pins == original.method_source(self.worker, '_claim_context_for_task'),
            'LOADED_PARTICIPANT_CHANGED')
        p.need(self.claim_window.task == self.task and self.claim_window.owner is self.owner
            and self.owner.binding == self.binding and self.owner.scope == self.scope
            and self.claim_window.binding == self.binding and self.C_window.D_volume == self.volume,
               'CLAIM_WINDOW_CHANGED')
        claimed_observation = self.claim_window.observation()
        C_observation = self.C_window.observation()
        p.need(claimed_observation['active_managed_callback_count'] == 0
            and gate.actual(self.worker).window is self.claim_window,
            'FINITE_CALLBACK_WINDOW_CHANGED')
        with self.owner.guard(self.task) as boundary:
            p.need(boundary['task_id'] == self.task['task_id']
                and boundary['claim_id'] == self.task['claim_id']
                and boundary['generation'] == self.identity[1]
                and self.started <= datetime.now(timezone.utc) < p.instant(boundary['lease_expires_at'])
                and 0 <= time.monotonic()-self.tick <= p.WINDOW_SECONDS,
                'FINITE_ORIGINAL_LEASE_WINDOW')
            expiry=p.instant(boundary['lease_expires_at'])
        # Context exit may perform real native/source I/O. Its successful
        # return is not proof that the earlier clock is still current.
        self.lease_end=expiry
        self.clock()
        return claimed_observation, C_observation

    def request(self):
        self.check()
        scope = self.owner.scope
        context = self.worker._claim_context_for_task(self.task['task_id'])
        token = context.get('lease_token')
        p.need(token == self.task.get('lease_token') and p.identifier(token, 512), 'ACTUAL_LEASE_CUSTODY')
        result=dict(node_id=self.identity[0], task_id=self.task['task_id'],
            claim_id=self.task['claim_id'], worker_generation=self.identity[1],
            runtime_source_sha256=self.identity[2], lease_token=token,
            scope_sha256=self.owner.scope_hash, volume_id=self.C_window.D_volume,
            project_id=scope['project_id'])
        self.clock()
        return result

    def register(self):
        p.need(not self.sent and self.reply is None, 'NO_AUTOMATIC_REPEAT_REGISTRATION')
        request = self.request()
        self.sent = True
        try:
            # No retry_request wrapper. If original client has a failure,
            # retain first failure and read canonical identity separately.
            reply = self.worker.client.post('/api/task/D-finite-effect-v2-register', request)
            self.check()
            p.need(type(reply) is dict and reply.get('status') == 'REGISTERED_OCCUPIED_NOT_ADMISSION'
                and reply.get('execution_eligible') is False
                and reply.get('full_external_pending_coverage') is False,
                'ORIGINAL_CANONICAL_ACK_REQUIRED')
            record = p.validate_record(reply.get('record'))
            p.need(p.binding(record) == p.binding(request)
                and reply.get('record_sha256') == p.digest(record)
                and record['input_sha256'] == p.digest(self.task['params']), 'ACK_IDENTITY_CHANGED')
            self.reply = deepcopy(reply)
            return self.observation()
        except BaseException as error:
            if self.first_failure is None:
                self.first_failure = error
            raise self.first_failure

    def readback(self):
        p.need(self.sent and self.reply is not None, 'OCCUPIED_ACK_REQUIRED')
        request = self.request()
        try:
            reply = self.worker.client.post('/api/task/D-finite-effect-v2-readback', request)
            self.check()
            p.need(reply.get('record') == self.reply['record']
                and reply.get('record_sha256') == self.reply['record_sha256']
                and reply.get('receiver_source_sha256') == self.reply['receiver_source_sha256'],
                'READBACK_CHANGED')
            component = reply.get('registered_component')
            p.need(type(component) is dict and component.get('registered_records_complete') is True
                and component.get('excluding_effect_id') == self.reply['record']['effect_id']
                and component.get('full_external_pending_coverage') is False,
                'DISJOINT_REGISTERED_COMPONENT_REQUIRED')
            self.cut = deepcopy(component)
            return self.observation()
        except BaseException as error:
            if self.first_failure is None:
                self.first_failure = error
            raise self.first_failure

    def observation(self):
        controlled, C = self.check()
        return dict(schema=p.SCHEMA, worker_generation=self.identity[1],
            runtime_source_sha256=self.identity[2], claim_id=self.task['claim_id'],
            scope_sha256=self.owner.scope_hash, volume_id=self.C_window.D_volume,
            registered_effect=None if self.reply is None else deepcopy(self.reply['record']),
            registered_pending_component=deepcopy(self.cut),
            four_callback_exclusion=controlled, C_controls_on_separate_volume=C,
            window_end=min(p.instant(self.task['lease_expires_at']),
                           self.started+__import__('datetime').timedelta(seconds=p.WINDOW_SECONDS)).isoformat(),
            legacy_and_unregistered_storage='UNKNOWN_RETAINED',
            full_external_pending_coverage=False, all_writer_fence_proven=False,
            execution_eligible=False, new_grant=False, admission_issued=False)


class Cut:
    """Actual source-owned component interface for the typed consumer.

This phase cannot supply old receipt-shaped `all_writer_fence` or complete P.
The consumer must retain refusal until its remaining real source components
are joined. It may consume this component once without issuing its own numbers.
"""
    def __init__(self, window):
        p.need(type(window) is Window and window.reply is not None and window.cut is not None,
               'ACTUAL_RECEIVED_WINDOW_REQUIRED')
        self.seal, self.window = SEAL, window
        self.snapshot = window.observation()
        self.snapshot_sha256 = p.digest(self.snapshot)

    def check(self, worker, task, owner, claim_window, C_window):
        w = self.window
        p.need(self.seal is SEAL and worker is w.worker and task == w.task
            and owner is w.owner and claim_window is w.claim_window and C_window is w.C_window,
            'CUT_ORIGINAL_RECEIVER_CHANGED')
        current = w.observation()
        p.need(p.digest(current) == self.snapshot_sha256, 'CUT_WINDOW_CHANGED')
        return deepcopy(current)
