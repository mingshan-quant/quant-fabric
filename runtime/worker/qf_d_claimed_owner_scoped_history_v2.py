"""Finite maintenance replay query before first D adoption, no admitted IO.

Completeness covers the evaluated task/input query union in the original task
ledgers. It does not assert a whole-volume index or any pending quantity. The
original consumer only looks up those two identities; a later research task
must obtain its own fresh source-bound query, never reuse this receipt.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import qf_d_scoped_input_history_consumer_v1 as original
import qf_d_claimed_owner_parent_window_v1 as claimed

SCHEMA = 'original_claimed_owner_evaluated_history_v2'
FIELD = '_d_claimed_owner_evaluated_history_v1'
SEAL = object()
HISTORY_SHA = '37792c5ef0e740d6b7a959c23311b193d78672a80fa3fe3f5e8bbac38b959409'
CLAIMED_SHA = '1e0c5ec943279d63c5ff001164c806289390dd1e44d78dcdbf7acfb8d2e67f75'
API_SHA = '9dbbea7a865723ce82c6ebf05f05696b33190c9eb557b458d429e50f9569fcd8'
SELECTOR = 'original_ft2026_8_first_stock_managed_C_evaluated_history_adoption_v4'
MAX_CAPTURES = 3


def need(ok, reason):
    original.need(ok, 'claimed_owner:' + reason)


def sources():
    from qf_d_ft2026_8_base_check_consumer import module_source
    module_source(original, HISTORY_SHA)
    module_source(claimed, CLAIMED_SHA)


def selected(task):
    params = task.get('params') if type(task) is dict else None
    need(type(params) is dict and params.get('D_first_adopt') == SELECTOR
        and params.get('action') in ('adopt', 'advance', 'recover', 'rollback')
        and params.get('no_model_call') is True and params.get('live_forbidden') is True
        and params.get('deploy_forbidden') is True and params.get('read_only') is False,
        'exact_original_maintenance_selection_required')


def custody(worker, task, window):
    sources()
    selected(task)
    need(type(window) is claimed.Window and window.worker is worker
        and window.task == dict(task, lease_expires_at=window.task.get('lease_expires_at'))
        and original.instant(task['lease_expires_at']) >= original.instant(window.task['lease_expires_at']),
        'actual_original_claimed_window_required')
    window.observation()
    owner = window.owner
    need(claimed.pins(owner) == window.owner_pins, 'actual_original_owner_source_CHANGED')
    handle = worker._instance_lock_handle
    need(handle is not None and not handle.closed, 'actual_original_instance_required')
    raw, _ = original.source.read(Path(worker._active_task_state_path).absolute(), 512 * 1024)
    state = json.loads(raw)
    saved = state.get('task')
    need(type(saved) is dict and state.get('phase') in ('CLAIMED', 'RUNNING', 'RUNNING_CHECKPOINT')
        and saved == dict(task, lease_expires_at=saved.get('lease_expires_at'))
        and original.instant(saved['lease_expires_at']) >= original.instant(task['lease_expires_at'])
        and worker.config.get('current_task') == saved['task_id'], 'actual_original_active_record_required')
    context = worker._claim_context_for_task(saved['task_id'])
    need(type(context) is dict and saved.get('claim_id') == context.get('claim_id')
        and bool(saved.get('claim_id'))
        and saved.get('worker_generation') == worker._runtime_instance_id == context.get('worker_generation')
        and saved.get('lease_token') == context.get('lease_token') and bool(saved.get('lease_token')),
        'actual_original_claim_context_CHANGED')
    with owner.guard(saved) as boundary:
        need(boundary['task_id'] == saved['task_id'] and boundary['claim_id'] == saved['claim_id']
            and boundary['generation'] == worker._runtime_instance_id
            and boundary['scope_sha256'] == window.binding['scope_sha256']
            and original.instant(boundary['lease_expires_at']) == original.instant(saved['lease_expires_at']),
            'actual_original_authenticated_lease_required')
    need(claimed.pins(owner) == window.owner_pins
        and original.source.read(Path(worker._active_task_state_path).absolute(), 512 * 1024)[0] == raw,
        'terminal_original_owner_or_record_CHANGED')
    window.observation()
    return raw, deepcopy(context)


class Receipt:
    def __init__(self, worker, window, task, request, reply, pins, raw, context, started, tick, own_sha, evaluated_task):
        self.seal = SEAL
        self.worker, self.window = worker, window
        self.task, self.request = deepcopy(task), deepcopy(request)
        # Retain the exact caller body and the source-authenticated active body.
        # The original owner may have renewed expiry before this capture.
        # Neither body can be replaced by an arbitrary caller lease value.
        self.evaluated_task = deepcopy(evaluated_task)
        self.reply = original.encoded(reply)
        self.pins, self.raw, self.context = dict(pins), raw, deepcopy(context)
        self.started, self.tick, self.own_sha = started, tick, own_sha
        self.identity = (worker.node_id, worker._runtime_instance_id, worker._runtime_source_hash)
        self.key = (task['task_id'], context['claim_id'], worker._runtime_instance_id)
        self.first_error = None

    def check(self):
        if self.first_error is not None:
            raise self.first_error
        try:
            value = self._check()
        except BaseException as error:
            self.first_error = error
            raise
        return value

    def _check(self):
        captures = getattr(self.worker, FIELD, None)
        need(self.seal is SEAL and type(captures) is dict and captures.get(self.key) is self,
            'actual_single_capture_required')
        raw, context = custody(self.worker, self.task, self.window)
        need(raw == self.raw and context == self.context and original.pins(self.worker) == self.pins
            and self.identity == (self.worker.node_id, self.worker._runtime_instance_id,
                self.worker._runtime_source_hash), 'terminal_capture_identity_CHANGED')
        reply = json.loads(self.reply)
        original.validate(reply, self.request, API_SHA, self.task)
        own, _ = original.source.read(Path(__file__).absolute(), 1024 * 1024)
        need(hashlib.sha256(own).hexdigest() == self.own_sha, 'terminal_producer_source_CHANGED')
        # Final owner/window/source reads occur before the pure clock decision.
        need(claimed.pins(self.window.owner) == self.window.owner_pins,
            'terminal_owner_source_CHANGED')
        self.window.observation()
        sources()
        now = datetime.now(timezone.utc)
        need(self.started <= now and 0 <= time.monotonic() - self.tick <= 10
            and 0 <= (now - original.instant(reply['checked_at'])).total_seconds() <= 5
            and now < original.instant(self.task['lease_expires_at']), 'terminal_clock_age_or_lease')
        return dict(schema=SCHEMA, evaluated_task_id=self.task['task_id'],
            evaluated_input_sha256=self.request['input_sha256s'][0],
            scope_sha256=self.window.binding['scope_sha256'], generation=self.identity[1],
            original_reply_sha256=hashlib.sha256(self.reply).hexdigest(),
            canonical_snapshot_sha256=reply['canonical_snapshot_sha256'],
            API_loaded_source_sha256=reply['API_loaded_source_sha256'],
            query=deepcopy(self.request), entries=deepcopy(reply['entries']),
            checked_at=reply['checked_at'], coverage=original.COVERAGE,
            evaluated_query_complete=True, global_index_complete=False,
            full_external_pending_complete=False, historical_usage_zero=False,
            old_charge_or_replay_released=False, admission_issued=False,
            first_adoption_performed=False, new_execution_permission=False)

    def index_for(self, task):
        """Original four fields, complete only for this exact evaluated input."""
        need(type(task) is dict and (task == self.evaluated_task or task == self.task),
            'different_evaluated_task_cannot_reuse_receipt')
        view = self.check()
        return dict(source='original-evaluated-query:' + view['original_reply_sha256'],
            observed_at=view['checked_at'], complete=True,
            entries=[dict(task_id=row['task_id'], input_sha256=row['input_sha256'])
                for row in view['entries']])


def collect(worker, task, actual_claimed_window):
    """One original node-authenticated read; occupy before any fallible POST."""
    selected(task)
    evaluated_task = deepcopy(task)
    need(getattr(worker, '_research_d_io', None) is None, 'unadopted_original_owner_required')
    started = datetime.now(timezone.utc)
    tick = time.monotonic()
    pins = original.pins(worker)
    raw, context = custody(worker, task, actual_claimed_window)
    task = deepcopy(json.loads(raw)['task'])
    own, _ = original.source.read(Path(__file__).absolute(), 1024 * 1024)
    own_sha = hashlib.sha256(own).hexdigest()
    key = (task['task_id'], context['claim_id'], worker._runtime_instance_id)
    captures = getattr(worker, FIELD, None)
    if captures is None:
        captures = {}
        setattr(worker, FIELD, captures)
    need(type(captures) is dict and key not in captures and len(captures) < MAX_CAPTURES,
        'finite_capture_occupied_or_exhausted_no_retry')
    request = dict(node_id=worker.node_id, worker_generation=worker._runtime_instance_id,
        runtime_source_hash=worker._runtime_source_hash, task_ids=[task['task_id']],
        input_sha256s=[original.digest(dict(task_type=task['task_type'].lower().replace('-', '_'),
            params=task['params']))])
    captures[key] = dict(status='STARTED', query=deepcopy(request), retry_allowed=False)
    reply = worker.client.post('/api/task/D-scoped-input-history', request, timeout=10)
    original.validate(reply, request, API_SHA, task)
    value = Receipt(worker, actual_claimed_window, task, request, reply, pins,
        raw, context, started, tick, own_sha, evaluated_task)
    captures[key] = value
    value.check()
    return value
