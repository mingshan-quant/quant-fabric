"""Finite source-owned exclusion of four original parent queue callbacks.

A fresh constructor installs the epoch before writer threads start. Existing
queues, charges and retries remain intact. This gates four managed callbacks,
not external writers, all11 physical growth, or a whole-machine fence.
"""
import ast
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys
import threading
import time
from types import MethodType

import qf_d_current_owner_domain as original

FIELD = '_d_controlled_parent_participants_v1'
KINDS = ('_queue_pending_result', '_queue_evidence_outbox',
         '_flush_result_outbox', '_flush_evidence_outbox')
SOURCE_SEAL = object()
MAX_INFLIGHT = 64
MAX_LOCK_SECONDS = 1
DOMAIN_SHA = '5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6'


def need(ok, reason):
    if not ok:
        raise ValueError('D_parent_participants:' + reason)


def identity(worker):
    value = (worker.node_id, worker._runtime_instance_id, worker._runtime_source_hash)
    need(all(type(v) is str and v for v in value), 'actual_generation_identity')
    return value


def original_callback_body(kind, body):
    """Keep the original four-statement gate after only the fixed owned shim.

    These two source-owned branches select the independently bounded owned-v2
    C-control path. They do not change the original callback's enter/leave
    contract. Other prefixes, aliases, extra statements and return shapes fail.
    """
    if len(body) == 4:
        return body
    prefixes = {
        '_queue_pending_result': (
            'from qf_r19_owned_cli_v2.control import queue_original_result as _owned_queue',
            '_owned_queued = _owned_queue(self, payload, error)',
            'if _owned_queued is not None:\n    return _owned_queued',
        ),
        '_flush_result_outbox': (
            'from qf_r19_owned_cli_v2.control import flush_original_results as _owned_flush',
            'if _owned_flush(self, directory):\n    return',
        ),
    }
    prefix = prefixes.get(kind)
    need(prefix is not None and len(body) == len(prefix) + 4 and
         tuple(ast.unparse(node) for node in body[:len(prefix)]) == prefix,
         'fixed_owned_callback_prefix:' + kind)
    return body[len(prefix):]


def methods(worker):
    """Actual bound receiver/code/globals and exact installed gate shapes."""
    raw, _ = original.read(Path(original.__file__).absolute(), 1024*1024)
    need(hashlib.sha256(raw).hexdigest() == DOMAIN_SHA, 'original_source_reader_changed')
    pins = {}
    for name in ('__init__', *KINDS):
        pins.update(original.method_source(worker, name))
    need(len(pins) == 1 and next(iter(pins.values())) == worker._runtime_source_hash,
        'actual_semantic_Worker_source_required')
    path = Path(next(iter(pins)))
    raw, _ = original.read(path, 1024*1024)
    tree = ast.parse(raw)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
    members = {n.name:n for n in cls.body if isinstance(n, ast.FunctionDef)}
    init = members['__init__']
    need(len(init.body) >= 2 and ast.unparse(init.body[-2]) ==
        'import qf_d_controlled_parent_participants_v1 as _d_parent_participants'
        and ast.unparse(init.body[-1]) ==
        '_d_parent_participants.install_from_constructor(self)', 'fresh_constructor_hook_required')
    for kind in KINDS:
        body = original_callback_body(kind, members[kind].body)
        need(len(body) == 4 and ast.unparse(body[0]) ==
            'import qf_d_controlled_parent_participants_v1 as _d_parent_participants'
            and ast.unparse(body[1]) ==
            f"_d_parent_permit = _d_parent_participants.enter(self, {kind!r})",
            'original_callback_enter_shape:' + kind)
        expected = (f"if _d_parent_permit is None:\n    return _d_parent_participants.held_result({kind!r})"
            if kind.startswith('_queue_') else 'if _d_parent_permit is None:\n    return None')
        need(ast.unparse(body[2]) == expected and isinstance(body[3], ast.Try)
            and not body[3].handlers and not body[3].orelse
            and len(body[3].finalbody) == 1 and ast.unparse(body[3].finalbody[0]) ==
            '_d_parent_participants.leave(self, _d_parent_permit)', 'original_callback_finally_shape:' + kind)
    return pins


class Epoch:
    def __init__(self, worker, pins):
        self.seal = SOURCE_SEAL
        self.worker = worker
        self.identity = identity(worker)
        self.lock = worker._research_d_state_lock
        self.pins = dict(pins)
        self.inflight = {}
        self.window = None
        self.closed_error = None


@contextmanager
def locked(epoch):
    tick = time.monotonic()
    need(epoch.lock.acquire(timeout=MAX_LOCK_SECONDS), 'original_state_lock_busy')
    try:
        need(0 <= time.monotonic()-tick <= MAX_LOCK_SECONDS, 'original_state_lock_deadline')
        yield
    finally:
        epoch.lock.release()


def actual(worker):
    epoch = getattr(worker, FIELD, None)
    need(type(epoch) is Epoch and epoch.seal is SOURCE_SEAL and epoch.worker is worker
        and epoch.lock is worker._research_d_state_lock and epoch.identity == identity(worker),
        'fresh_source_owned_epoch_required_no_late_install')
    if epoch.closed_error is not None:
        raise epoch.closed_error
    return epoch


def install_from_constructor(worker):
    """Only the actual installed constructor may initialize fresh inflight0."""
    frame = sys._getframe(1)
    method = getattr(worker, '__init__')
    need(type(method) is MethodType and method.__self__ is worker
        and frame.f_code is method.__func__.__code__ and frame.f_globals is method.__func__.__globals__
        and frame.f_locals.get('self') is worker
        and frame.f_locals.get('_d_parent_participants') is sys.modules[__name__],
        'original_constructor_invocation_required')
    need(not hasattr(worker, FIELD) and worker._running is False
        and worker._heartbeat_thread is None
        and type(worker._research_d_state_lock) is type(threading.RLock()),
        'fresh_constructor_before_threads_required')
    pins = methods(worker)
    epoch = Epoch(worker, pins)
    with locked(epoch):
        need(not hasattr(worker, FIELD) and worker._running is False
            and worker._heartbeat_thread is None and identity(worker) == epoch.identity,
            'terminal_fresh_constructor_changed')
        setattr(worker, FIELD, epoch)


class Permit:
    def __init__(self, epoch, kind):
        self.seal = SOURCE_SEAL
        self.epoch = epoch
        self.kind = kind


def enter(worker, kind):
    need(kind in KINDS, 'finite_callback_kind_required')
    epoch = actual(worker)
    frame = sys._getframe(1)
    method = getattr(worker, kind)
    need(type(method) is MethodType and method.__self__ is worker
        and frame.f_code is method.__func__.__code__ and frame.f_globals is method.__func__.__globals__
        and frame.f_locals.get('self') is worker
        and frame.f_locals.get('_d_parent_participants') is sys.modules[__name__],
        'actual_installed_callback_required')
    with locked(epoch):
        actual(worker)
        if epoch.window is not None:
            return None
        need(len(epoch.inflight) < MAX_INFLIGHT, 'bounded_callback_inflight')
        permit = Permit(epoch, kind)
        epoch.inflight[permit] = threading.get_ident()
        return permit


def leave(worker, permit):
    primary = sys.exc_info()[1]
    caller = sys._getframe(1)
    trace = primary.__traceback__ if primary is not None else None
    own_failure = False
    while trace is not None:
        if trace.tb_frame is caller:
            own_failure = True
            break
        trace = trace.tb_next
    # An outer caller may be inside an unrelated except block. Only an
    # exception raised through this exact callback frame is its primary error.
    if not own_failure:
        primary = None
    epoch = None
    try:
        epoch = actual(worker)
        need(type(permit) is Permit and permit.seal is SOURCE_SEAL and permit.epoch is epoch,
            'original_callback_permit_required')
        with locked(epoch):
            actual(worker)
            need(permit in epoch.inflight and epoch.inflight[permit] == threading.get_ident(),
                'original_callback_return_identity')
            del epoch.inflight[permit]
    except BaseException as error:
        # No forced lock/inflight cleanup. The retained permit is UNKNOWN;
        # subsequent managed calls stay refused. A finally failure cannot
        # replace the original callback's already raised exception.
        if epoch is not None and epoch.closed_error is None:
            epoch.closed_error = error
        if primary is None:
            raise
        try:
            primary.add_note('managed callback closure UNKNOWN:' + type(error).__name__)
        except AttributeError:
            pass


def held_result(kind):
    need(kind in KINDS and kind.startswith('_queue_'), 'queue_hold_kind_required')
    return dict(status='held', reason='SELECTED_FINITE_PARENT_WINDOW_ACTIVE',
        managed_callback=kind, existing_queue_retained=True,
        new_unmediated_write=False, automatic_retry=False,
        execution_eligible=False, released=False, refund=False)


class Window:
    """Short locked transitions; child/renewal never runs while holding RLock."""
    def __init__(self, worker, task, scope):
        self.worker = worker
        self.task = deepcopy(task)
        self.scope = deepcopy(scope)
        self.epoch = actual(worker)
        self.closed = False
        self.started = datetime.now(timezone.utc)
        self.tick = time.monotonic()
        self.io = worker._research_d_io
        need(self.io is not None and self.io.worker is worker and self.io._task == self.task
            and self.io.scope == self.scope, 'actual_current_IO_scope_required')
        need(methods(worker) == self.epoch.pins, 'installed_participant_source_changed')
        self.owner_pins = original.method_source(self.io.owner, 'guard')
        with self.io.owner.guard(self.task) as boundary:
            self.boundary = deepcopy(boundary)
        with locked(self.epoch):
            actual(worker)
            need(self.epoch.window is None and not self.epoch.inflight,
                'inflight_managed_writer_or_window_refuses_no_force')
            now = datetime.now(timezone.utc)
            expiry = datetime.fromisoformat(self.boundary['lease_expires_at'].replace('Z', '+00:00'))
            need(expiry.utcoffset() is not None and self.started <= now < expiry
                and 0 <= time.monotonic()-self.tick <= 5, 'terminal_custody_clock')
            self.epoch.window = self

    def observation(self):
        need(not self.closed, 'window_closed')
        with locked(self.epoch):
            actual(self.worker)
            need(self.worker._research_d_io is self.io and self.io._task == self.task
                and self.io.scope == self.scope and self.epoch.window is self
                and not self.epoch.inflight, 'managed_exclusion_changed')
            return dict(schema='original_four_parent_callbacks_finite_exclusion_v1',
                covered_callbacks=list(KINDS), worker_generation=self.epoch.identity[1],
                runtime_source_sha256=self.epoch.identity[2], source_pins=dict(self.epoch.pins),
                active_managed_callback_count=0, scope=self.scope,
                project_all_writers_fenced=False, full_external_pending_complete=False,
                old_queue_and_charge_released=False, physical_all11_growth_qualified=False)

    def close(self):
        if self.closed:
            return
        try:
            need(self.worker._research_d_io is self.io and self.io._task == self.task
                and self.io.scope == self.scope, 'terminal_current_IO_scope_changed')
            need(methods(self.worker) == self.epoch.pins, 'terminal_participant_source_changed')
            need(original.method_source(self.io.owner, 'guard') == self.owner_pins,
                'terminal_original_owner_guard_changed')
            with self.io.owner.guard(self.task) as terminal:
                # The source-bound original guard authenticates the received
                # renewal. Its provenance label may change; claim/task/scope
                # custody and all remaining fields must stay identical.
                expected = dict(terminal, lease_expires_at=self.boundary['lease_expires_at'],
                    source=self.boundary.get('source'))
                initial = dict(self.boundary, source=self.boundary.get('source'))
                need(type(terminal.get('source')) is str and bool(terminal['source'])
                    and expected == initial and datetime.fromisoformat(
                    terminal['lease_expires_at'].replace('Z', '+00:00')) >= datetime.fromisoformat(
                    self.boundary['lease_expires_at'].replace('Z', '+00:00')),
                    'terminal_claim_changed_or_lease_regressed')
            # guard.__exit__ also performs original custody I/O. Source checks
            # must follow that boundary, before the last pure clock decision.
            need(original.method_source(self.io.owner, 'guard') == self.owner_pins
                and methods(self.worker) == self.epoch.pins,
                'terminal_after_guard_source_changed')
            with locked(self.epoch):
                actual(self.worker)
                need(self.epoch.window is self and not self.epoch.inflight,
                    'terminal_managed_exclusion_changed')
                now = datetime.now(timezone.utc)
                expiry = datetime.fromisoformat(terminal['lease_expires_at'].replace('Z', '+00:00'))
                need(expiry.utcoffset() is not None and self.started <= now < expiry
                    and time.monotonic() >= self.tick, 'terminal_close_clock_or_lease')
                self.epoch.window = None
                self.closed = True
        except BaseException as error:
            if self.epoch.closed_error is None:
                self.epoch.closed_error = error
            raise self.epoch.closed_error

    def __enter__(self):
        return self

    def __exit__(self, exc_type, error, traceback):
        if error is None:
            self.close()
        else:
            try:
                self.close()
            except BaseException as close_error:
                try:
                    error.add_note('managed participant closure UNKNOWN:' + type(close_error).__name__)
                except AttributeError:
                    pass
        return False
