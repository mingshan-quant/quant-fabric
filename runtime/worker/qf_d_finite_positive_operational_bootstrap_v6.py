"""Actual186-compatible versioned positive-growth maintenance initialization.

Public actual186 dependencies and Host object evidence remain byte-exact.
Only the qualified maintenance owner/window binding changes from the older
profile; altered research execution and first-adopt wrappers are not selected.

This is an operational reservation policy proposed for review under the
62d1295d proof-strength clarification. The numeric margin is an engineering
choice, not a universal NTFS allocation theorem. Overshoot is failure. No
research grant, zero baseline, old-head deletion or automatic retry is issued.
"""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import FunctionType
from qf_typed_migration_r2 import namespace as finite_namespace
import ast, hashlib, os, sys, time

from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint, MAX_RECORD, decode, plain
import qf_d_positive_control_stage_actual186_v4 as stage
import qf_d_positive_control_writer_actual186_v4 as writer
import qf_d_claimed_owner_parent_window_actual186_v2 as claimed
import qf_d_ft2026_8_parent_control_window_actual186_v2 as parent_C
import qf_research_d_live as live
import qf_research_d_owner
import qf_research_d_io
import qf_research_d_forward
import qf_d_first_adopt
import qf_d_config_origin
import qf_d_current_owner_domain as methods
import qf_d_resource_producer as resources
import qf_d_finite_positive_operational_day_evidence_v2 as day_evidence
import qf_d_finite_positive_operational_cut_bridge_v2 as authority
import qf_d_ft9_first_native_profile_r1
import qf_d_finite_effect_worker_v2

MODE = 'original_finite_positive_D_operational_bootstrap_v2'
FIELD = 'original_finite_positive_D_initialization_reservation_v1'
TASK_TYPES = frozenset(('system_observability', 'worker_system_observability'))
PARAM_KEYS = frozenset(('D_first_adopt', 'action', 'intent', 'intent_sha256',
    'D_readonly_bundle_ref', 'read_only', 'no_model_call',
    'live_forbidden', 'deploy_forbidden'))
SEAL = object()
MIB = 1024 ** 2
DAY_CAP = 2_000_000_000
RESERVATION_BYTES = 96 * MIB
SAFETY_MARGIN_BYTES = 160 * MIB
TOTAL_CHARGE = RESERVATION_BYTES + SAFETY_MARGIN_BYTES
SESSION_SECONDS = 240  # finite maintenance engineering choice, not Owner TTL
PARENT_MEMORY_UPPER = 1024 ** 3  # bounded32MiB page index/copies/JSON plus native helper buffers
STOCK_READONLY_SHA = '64033df225acfd4ec583584c8a07d4335d138b36a72685bbf1c8069db879702b'
STOCK_NATIVE_SHA = '4657549fdd4c611a7418469a8580ef5859911ce52e7c0d5f919ce7974e6696aa'
STOCK_ALIAS_SHA = 'a1b80e997250f9f939d2c09f2edb36f355be039891b53fd1d77d5e2e52e7f03b'
PINS={'qf_d_ft9_first_native_profile_r1': '82a006a27308153cfd0372387c0b1e18181784db3b3140a13d0c6a3ff6c4cc00', 'qf_d_finite_effect_worker_v2': '731c90a6642a0d96fc66160694281a793ceca385b82d234c25ce5670dae60fe8', 'qf_d_finite_positive_operational_cut_bridge_v2': 'dd0335a2f92b0192e6d82ad7b3241f5c2f4575bbee32ff187932cde8cc030293', 'qf_d_finite_positive_operational_day_evidence_v2': '89d530288535b3444ec9416bbccc6cc04c63b23055b0c6db3904093534798456', 'qf_d_config_origin': '3d19280b6cfae26745a19a26dd29b1f656b0300577c527c150e47ae06e9fb3bd', 'qf_d_first_adopt': 'ab50da69dafc7e684f2fd985ff6991789a0e5934da8a345c06657b2992ee0d4b', 'qf_research_d_forward': '44c91ae4a31818b10d7c399ae5361a74be77e7d8011210620d5ffa4a39d8c373', 'qf_research_d_io': 'fc7156529ccd32cd8519ccdb4e1474b4245f8d6184f1a6da4af34c5258856337', 'qf_research_d_owner': 'd79c32b9541e49692b2ef9962f0451b2ebca859d542764ec006eca6a0754ccfa', 'qf_d_positive_control_stage_actual186_v4': 'c647f3b26e181ad314b28e36b2fb8e6bbceea4ebdfc823671a7663af31764dc0', 'qf_d_positive_control_writer_actual186_v4': 'c8e194a97b8f20856468bf98cc3214de479925d7adca04070cff672e906684cc', 'qf_d_claimed_owner_parent_window_actual186_v2': '35111abc9d8ecbe3599674ae329ff3257df9547fdaa50f0bb858435c6d45c27e', 'qf_d_ft2026_8_parent_control_window_actual186_v2': '9738e788928cfc689459ae03a4cfb1702b652c47b3b5e29938336a58e315fdbf', 'qf_research_d_live': '48d0b572411592ab80ce77052892401c4e15cfc2a16401343f04cf5dcfac7a0d', 'qf_d_current_owner_domain': '5b35ff33551802d3317f45703db4fbb955b1c686d026e1420932d1c85325f7f6', 'qf_d_resource_producer': 'a6c5cfb3555c18e803af663303d8f352a49d4f6f1b1a89c3b6a003bdedf1101c'}


def need(value, code):
    c.require(value, 'D_positive_bootstrap:' + code)


def pin(module):
    return hashlib.sha256(stage.b.read(Path(module.__file__), 128 * 1024)).hexdigest()


def plan(allocation_unit):
    """A finite plan and explicit reservation; never a physical future upper."""
    need(type(allocation_unit) is int and 0 < allocation_unit <= 2 * MIB,
         'actual_NTFS_allocation_unit_required')
    data = 5 * ((MAX_RECORD + allocation_unit - 1) // allocation_unit) * allocation_unit
    need(data <= 10 * MIB, 'finite_DATA_plan_too_large')
    return {'schema': MODE, 'new_directories': 1, 'new_DATA_files': 5,
        'create_only_publications': 2, 'owned_pending_deletions': 1,
        'maximum_record_bytes': MAX_RECORD, 'DATA_preallocation_upper_bytes': data,
        'initialization_reservation_bytes': RESERVATION_BYTES,
        'safety_margin_bytes': SAFETY_MARGIN_BYTES, 'total_retained_charge_bytes': TOTAL_CHARGE,
        'engineering_basis': 'at_most_10MiB_DATA;96MiB_operational_reservation_plus160MiB_margin',
        'universal_namespace_upper_proven': False,
        'same_claim_retry': False, 'refund': False}


def budget(sample, pending, allocation_unit, *, evidence=None):
    """Current stock is a sufficient usage upper, not a measured zero baseline."""
    p = plan(allocation_unit)
    need(type(sample) is dict and sample.get('status') == 'COMPLETE'
         and sample.get('root_count') == 11
         and sample.get('USN_covers_completed_page_interval') is True
         and sample.get('directory_DATA_stream_upper_bound_qualified') is True,
         'actual_complete_all11_stock_required')
    a = sample.get('allocated_upper_bound_bytes')
    g, peak = pending.get('persistent_growth_bytes'), pending.get('peak_bytes')
    need(all(type(n) is int and n >= 0 for n in (a, g, peak)),
         'current_stock_or_disjoint_P_UNKNOWN')
    volume = sample['volume']
    need(volume['allocation_unit_bytes'] == allocation_unit
         and all(type(volume.get(k)) is int and volume[k] >= 0
                 for k in ('free_bytes', 'capacity_bytes')), 'actual_volume_required')
    usage_evidence = None
    if evidence is not None:
        need(type(evidence) is day_evidence.Usage and evidence.seal is day_evidence.SEAL,
             'actual_source_day_evidence_required')
        usage_evidence = evidence.check(sample)
        a = usage_evidence['daily_net_growth_upper_bytes']
    usage = a + g
    need(usage + TOTAL_CHARGE <= DAY_CAP, 'insufficient_actual_daily_remaining_upper')
    reserve = max(20 * 1024 ** 3, 2 * (peak + TOTAL_CHARGE),
                  10_000_000_000, (volume['capacity_bytes'] + 9) // 10)
    need(volume['free_bytes'] - peak - TOTAL_CHARGE >= reserve,
         'original_and_Owner_current_D_headroom')
    return {'plan': p, 'preexisting_usage_upper_bytes': usage,
        'current_daily_remaining_lower_bytes': DAY_CAP - usage,
        'after_reservation_remaining_lower_bytes': DAY_CAP - usage - TOTAL_CHARGE,
        'original_shared_pending_peak_bytes': peak, 'required_free_reserve_bytes': reserve,
        'historical_charge': 'UNKNOWN_RETAINED', 'measured_baseline_bytes': None,
        'stock_route_is_sufficient_not_Owner_total_stock_cap': True,
        'original_current_stock_upper_bytes': sample['allocated_upper_bound_bytes'],
        'source_day_usage_evidence': usage_evidence, 'old_charge_released': False}


class StockCapture:
    """Actual original paged source acquisition, no caller sample dictionary."""
    def __init__(self, owner, binding):
        import qf_d_project_readonly_diagnostic_v7 as readonly
        import qf_d_project_native_pages_diagnostic_v7 as native
        import qf_d_readonly_alias_inventory_v1 as alias
        need(type(owner) is live.OnDemandStorageOwner and owner.binding == binding,
             'actual_original_owner_binding_required')
        need(pin(readonly) == STOCK_READONLY_SHA and pin(native) == STOCK_NATIVE_SHA
             and pin(alias) == STOCK_ALIAS_SHA,
             'original_paged_native_source_changed')
        self.owner = owner; self.binding = deepcopy(binding); self.seal = SEAL
        self.pages = None; self.started = datetime.now(timezone.utc)
        self.deadline = time.monotonic() + readonly.paged.MAX_SECONDS
        # Explicit new maintenance mode invokes the very same read-only Native
        # bodies in the parent. No unbounded or untyped sampler child Job exists.
        self.native = ParentNative(native, self.deadline)
        # MAX_PAGES is the per-advance8-page limit. It is not a total8-round
        # acquisition limit: Main186 actually needed >64 directory pages while
        # its original75s budget was still available. Count total scan effects,
        # retaining the original4096-directory/object/index/deadline ceilings.
        calls = (readonly.paged.MAX_DIRS + readonly.paged.MAX_PAGES - 1) // readonly.paged.MAX_PAGES
        scanned = 0
        for _ in range(calls):
            self.pages = readonly.advance(self.pages, binding['scope'], self.native,
                                          deadline=self.deadline)
            count = self.pages['sample']['scanned_this_call']
            need(type(count) is int and 0 <= count <= readonly.paged.MAX_PAGES,
                 'original_native_per_advance_page_bound')
            scanned += count
            need(scanned <= readonly.paged.MAX_DIRS, 'finite_total_native_directory_read_bound')
            if self.pages['sample']['status'] == 'COMPLETE': break
        need(self.pages['sample']['status'] == 'COMPLETE', 'finite_native_stock_incomplete')
        self.sample = deepcopy(self.pages['sample']); self.raw_sha = c.digest(self.sample)
        need(pin(readonly) == STOCK_READONLY_SHA and pin(native) == STOCK_NATIVE_SHA
             and pin(alias) == STOCK_ALIAS_SHA,
             'terminal_paged_native_source_changed')
        need(time.monotonic() < self.deadline, 'native_stock_deadline')

    def check(self):
        need(self.seal is SEAL and self.owner.binding == self.binding
             and c.digest(self.sample) == self.raw_sha, 'retained_actual_stock_changed')
        need(self.started <= datetime.now(timezone.utc)
             and time.monotonic() < self.deadline, 'native_stock_stale')
        return deepcopy(self.sample)


class NativeReadTiming:
    """Sealed, bounded scalar evidence; no paths/arguments/exception text."""
    def __init__(self, error, operation, native_started, native_completed, source_completed, native_end, stock_end):
        self.seal = SEAL
        self.error = error
        self.operation = operation
        self.native_ms = int((native_completed - native_started) * 1000)
        self.source_ms = int((source_completed - native_completed) * 1000)
        self.stock_remaining_ms = int((stock_end - source_completed) * 1000)
        n, s = native_completed >= native_end, source_completed >= stock_end
        self.budget = 'BOTH' if n and s else ('NATIVE6' if n else ('STOCK75' if s else 'CLOCK_ORDER'))


def native_read_timing(error):
    proof = getattr(error, '_d_native_read_timing_v1', None)
    if not (type(proof) is NativeReadTiming and proof.seal is SEAL and proof.error is error
            and type(proof.operation) is str
            and proof.operation in ('head', 'changes', 'directory', 'verify_roots')
            and type(proof.budget) is str
            and proof.budget in ('NATIVE6', 'STOCK75', 'BOTH', 'CLOCK_ORDER')
            and all(type(v) is int and 0 <= v <= 3_600_000 for v in (proof.native_ms, proof.source_ms))
            and type(proof.stock_remaining_ms) is int and -3_600_000 <= proof.stock_remaining_ms <= 75_000):
        return None
    return {'schema': 'bounded_parent_native_deadline_timing_v1',
        'operation': proof.operation, 'native_elapsed_ms': proof.native_ms,
        'terminal_source_verification_ms': proof.source_ms,
        'stock_remaining_ms': proof.stock_remaining_ms, 'budget': proof.budget}


class ParentNative:
    """Bounded original native read methods, no subprocess/helper allocation.

    Kernel calls cannot be preempted by this Python deadline. A late return is
    refused; before stock capture completes there are no D writes/reservations.
    Parent memory and the physical25% margin are checked before every native
    operation, rather than inventing a zero-cap helper Job observation.
    """
    def __init__(self, module, deadline):
        self.module, self.deadline = module, deadline
        need(module is sys.modules.get('qf_d_project_native_pages_diagnostic_v7')
             and pin(module) == STOCK_NATIVE_SHA, 'actual_alias_native_source_required')

    def call(self, operation, **args):
        need(operation in ('head', 'changes', 'directory', 'verify_roots'), 'fixed_native_read_only_operation')
        before = time.monotonic()
        need(before < self.deadline, 'parent_native_shared_deadline')
        actual = resources.native_memory_and_D()
        need(actual['ram_available_bytes'] - PARENT_MEMORY_UPPER >=
             (actual['ram_total_bytes'] + 3) // 4, 'original_physical_RAM_25pct_margin')
        need(pin(self.module) == STOCK_NATIVE_SHA, 'alias_native_source_changed')
        backend = self.module.Native()
        value = getattr(backend, operation)(**args)
        # The original Native method has returned after closing its held handles.
        # Keep its exact six-second completion bound separate from the terminal
        # Source read/hash; that unchanged qualification still consumes Stock75.
        native_completed = time.monotonic()
        need(pin(self.module) == STOCK_NATIVE_SHA, 'terminal_alias_native_source_changed')
        source_completed = time.monotonic()
        try:
            need(before <= native_completed < min(self.deadline, backend.end), 'parent_native_read_deadline')
            need(native_completed <= source_completed < self.deadline, 'parent_native_shared_deadline')
        except ValueError as error:
            # Preserve this exact primary error and its original check order.
            try:
                if type(error) is ValueError and error.args in (
                        ('D_positive_bootstrap:parent_native_read_deadline',),
                        ('D_positive_bootstrap:parent_native_shared_deadline',)):
                    setattr(error, '_d_native_read_timing_v1', NativeReadTiming(
                        error, operation, backend.end - 6, native_completed, source_completed,
                        backend.end, self.deadline))
            except BaseException:
                pass
            raise
        return value

    def head(self): return self.call('head')
    def changes(self, before, target): return self.call('changes', before=before, target=target)
    def directory(self, path): return self.call('directory', path=path)
    def verify_roots(self, scope, nodes): return self.call('verify_roots', scope=scope, nodes=nodes)


class PositivePhase:
    """Real maintenance consumer before mkdir, without constructing a new CP.

    The original active-task record durably occupies the reservation first.
    Method-preserving reservation retention hooks below are mandatory assembly
    dependencies. Failed/unknown records are not cleared by heartbeat/cleanup.
    """
    def __init__(self, window, C_window, host, binding, context, config_before, config_after):
        need(type(window) is claimed.Window and type(C_window) is parent_C.Window
             and type(host) is stage.origin.HostProcessChain, 'actual_original_windows_and_Host_required')
        self.worker, self.owner = window.worker, window.owner
        need(type(self.owner) is live.OnDemandStorageOwner and self.owner.binding == binding
             and window.binding == binding and C_window.worker is self.worker,
             'actual_original_owner_binding_required')
        self.task = deepcopy(window.task); params = self.task['params']
        need(self.task.get('task_type') in TASK_TYPES and set(params) <= PARAM_KEYS
             and params.get('D_first_adopt') == MODE and params.get('action') == 'adopt'
             and params.get('read_only') is False and params.get('no_model_call') is True
             and params.get('live_forbidden') is True and params.get('deploy_forbidden') is True,
             'typed_claimed_maintenance_required')
        authority.source(sys.modules[__name__])  # No source profile means no C/D effects.
        need(binding[stage.FIELD]['control_allocation']['bytes'] >= TOTAL_CHARGE,
             'explicit_original_initialization_allocation_insufficient')
        need(getattr(self.worker, '_research_d_io', None) is None, 'unadopted_owner_only')
        self.window, self.C_window, self.host = window, C_window, host
        self.binding = deepcopy(binding); self.cut = context; self.cut_view = None
        self.context = {'external_pending': None, 'external_index': None}  # maintenance does not execute research/replay
        self.config_before, self.config_after = config_before, config_after
        self.identity = (self.worker._runtime_instance_id, self.worker._runtime_source_hash,
                         self.worker.node_id)
        previous = getattr(self.worker, '_d_positive_bootstrap_phase', None)
        if type(previous) is PositivePhase and previous.task['task_id'] == self.task['task_id']:
            if previous.first_error is not None: raise previous.first_error
            need(False, 'same_claim_initialization_already_occupied')
        self.started = datetime.now(timezone.utc); self.tick = time.monotonic()
        self.seal = writer.SEAL; self.own_sha = pin(sys.modules[__name__])
        self.first_error = None; self.attempted = self.completed = False
        self.mutations = 0; self.pending_raw = None; self.created = []; self.open_leaf = None
        self.expected_head_raw = self.expected_binding_raw = None
        self.staged = self.published = self.marker_removed = self.cleanup_attempted = False
        self.locked_cleanup = None; self.reservation = None; self.directory_created = False
        self.charge = TOTAL_CHARGE
        self.atomic_identity = retention_methods(self.worker)
        # No Checkpoint constructor: its mkdir would precede the reservation.
        self.cp = object.__new__(Checkpoint)
        self.cp.path = self.owner.fs.check(stage.d_path(binding['checkpoint_root'] if finite_namespace.FIELD in binding else stage.ROOT))
        self.cp.scope = deepcopy(binding['scope']); self.cp.scope_hash = binding['scope_sha256']
        self.cp.guard = self._owned; self.cp.fault = lambda name: None
        need(not self.cp.path.exists() and self.cp.path.parent.is_dir(),
             'absent_single_root_existing_parent_required_no_recovery_fallback')
        self.worker._d_positive_bootstrap_phase = self
        self.check()
        if finite_namespace.FIELD in binding:
            self.stock = finite_namespace.ControlStock(self.owner, self.binding)
            sample = self.stock.check()
            self.unit = sample['volume']['allocation_unit_bytes']
            need(sample['namespace_scope_sha256'] == c.scope_identity(finite_namespace.scope(binding[finite_namespace.FIELD]))
                 and self.C_window.native.volume_name(sample['volume']['volume_id']) == self.C_window.D_volume
                 and sample['initial_absence_proven'] is True, 'actual_namespace_scope_or_absence_changed')
            inputs = self.authority_check()
            self.pre_budget = finite_namespace.control_budget(self, sample, inputs['pending'])
            need(c.instant(self.cut_view['started_at']) <= c.instant(sample['started_at'])
                 <= c.instant(sample['observed_at']) < c.instant(self.cut_view['window_end']),
                 'actual_stock_interval_not_mediated')
        else:
            existing = getattr(self.worker, day_evidence.STOCK_FIELD, None)
            if (type(existing) is day_evidence.Usage and existing.window is self.window
                    and existing.C_window is self.C_window):
                self.stock = existing.stock
                existing.check(self.stock.sample)
                self.day_usage = existing
            else:
                self.stock = StockCapture(self.owner, self.binding)
                self.day_usage = day_evidence.capture(self.stock, self.window, self.C_window)
            sample = self.stock.check(); self.unit = sample['volume']['allocation_unit_bytes']
            need(sample['scope_sha256'] == binding['scope_sha256']
                 and sample['volume']['volume_id'] == self.C_window.D_volume,
                 'actual_all11_scope_or_volume_changed')
            inputs = self.authority_check()
            self.pre_budget = budget(sample, inputs['pending'], self.unit, evidence=self.day_usage)
            self.daily_usage_upper = self.pre_budget['preexisting_usage_upper_bytes'] - inputs['pending']['persistent_growth_bytes']
            need(c.instant(self.cut_view['started_at']) <= c.instant(sample['started_at'])
                 <= c.instant(sample['observed_at']) < c.instant(self.cut_view['window_end']),
                 'actual_stock_interval_not_mediated')
        self._occupy_original_active_state()

    def authority_check(self):
        view = authority.check(sys.modules[__name__], self.cut, self.worker, self.task,
                               self.owner, self.window, self.C_window, self.host)
        if hasattr(self, 'daily_usage_upper'):
            need(self.daily_usage_upper + view['pending']['persistent_growth_bytes'] + TOTAL_CHARGE
                 <= DAY_CAP, 'current_effect_pending_exceeds_day_reservation')
        self.cut_view = view
        # Durable old CP metadata remains UNKNOWN; never a global P/index proof.
        return {'pending': deepcopy(view['pending'])}

    def check_headroom(self, physical, peak):
        need(type(peak) is int and peak >= 0, 'current_effect_pending_exceeds_day_reservation')
        if finite_namespace.FIELD in self.binding:
            finite_namespace.native_headroom(physical, legacy_peak=max(peak, finite_namespace.LEGACY_MIN) + TOTAL_CHARGE)
            return
        reserve = max(20 * 1024 ** 3, 2 * (peak + TOTAL_CHARGE),
                      10_000_000_000, (physical['d_capacity_bytes'] + 9) // 10)
        need(physical['d_free_bytes'] - peak - TOTAL_CHARGE >= reserve,
             'terminal_original_and_Owner_D_headroom')

    @contextmanager
    def _owned(self):
        with self.worker._research_d_state_lock:
            with self.owner.guard(self.task) as boundary: yield boundary

    def pins(self):
        if finite_namespace.FIELD in self.binding:
            from qf_typed_migration_r2 import loaded
            loaded.module(finite_namespace)
        for name, sha in PINS.items():
            need(pin(sys.modules[name]) == sha, 'actual_original_source_changed')
        need(pin(sys.modules[__name__]) == self.own_sha, 'actual_bootstrap_source_changed')
        need(pin(writer.original) == writer.ORIGINAL_SHA, 'original_record_source_changed')
        need(retention_methods(self.worker) == self.atomic_identity,
             'actual_active_state_consumer_changed')

    def final_clock(self, now):
        need(self.started <= now and 0 <= time.monotonic() - self.tick < SESSION_SECONDS,
             'finite_initialization_clock')
        need(now < c.instant(self.boundary['lease_expires_at']), 'actual_original_lease_expired')
        need(self.cut_view is not None and
             c.instant(self.cut_view['started_at']) <= now <
             min(c.instant(self.cut_view['window_end']), c.instant(self.cut_view['lease_expires_at'])),
             'actual_mediated_window_expired')
        need(c.v2.business_window(now.isoformat(), self.binding['adopted_at'])['start'] ==
             c.v2.business_window(self.started.isoformat(), self.binding['adopted_at'])['start'],
             'business_day_crossed_reservation_retained')
        self.cut.clock()  # Last pure Root reply-age/actor/lease clocks before effect.

    def check(self):
        if self.first_error is not None: raise self.first_error
        try:
            self.window.observation(); self.C_window.observation()
            with self.worker._research_d_state_lock:
                with self.owner.guard(self.task) as boundary:
                    self.host.recheck()
            self.host.recheck(); plain(self.cp.path)
            need(stage.origin.digest(stage.b.read(Path(self.worker.config_path), stage.origin.MAX_CONFIG))
                 == self.config_before, 'original_config_preimage_changed')
            native_resources = resources.native_memory_and_D()
            if hasattr(self, 'stock'):
                need(native_resources['d_capacity_bytes'] == self.stock.sample['volume']['capacity_bytes'],
                     'actual_native_resource_volume_capacity_changed')
            total, available = native_resources['ram_total_bytes'], native_resources['ram_available_bytes']
            need(type(total) is int and type(available) is int and total > 0
                 and available - PARENT_MEMORY_UPPER >= (total + 3) // 4,
                 'original_physical_RAM_25pct_margin')
            if self.expected_head_raw is None:
                need(not (self.cp.path / 'checkpoint.json').exists(), 'old_head_requires_reconciliation')
            else:
                need(self.cp.read('checkpoint.json') == self.expected_head_raw
                     and self.cp.load()[0] == self.prepared_state, 'actual_initial_head_changed')
            if self.expected_binding_raw is not None:
                need(self.cp.read('binding.json') == self.expected_binding_raw, 'actual_binding_changed')
            if self.marker_removed:
                need(not (self.cp.path / 'pending.json').exists(), 'unknown_pending_retained')
            elif self.locked_cleanup is not None:
                need(self.locked_cleanup.read_exact() == self.pending_raw, 'held_pending_changed')
            elif self.open_leaf != 'pending.json':
                if self.pending_raw is None:
                    need(not (self.cp.path / 'pending.json').exists(), 'old_pending_requires_reconciliation')
                else:
                    need(self.cp.read('pending.json') == self.pending_raw, 'actual_pending_changed')
            state = decode(stage.b.read(Path(self.worker._active_task_state_path), MAX_RECORD))
            if self.reservation is not None:
                need(state.get(FIELD) == self.reservation, 'original_initialization_reservation_changed')
            if hasattr(self, 'day_usage'):
                self.daily_usage_upper = self.day_usage.check(self.stock.sample)['daily_net_growth_upper_bytes']
            self.pins()
            need(self.identity == (self.worker._runtime_instance_id, self.worker._runtime_source_hash,
                                   self.worker.node_id), 'actual_worker_changed')
            self.boundary = deepcopy(boundary)
            pending = self.authority_check()['pending']['peak_bytes']
            self.check_headroom(native_resources, pending)
            self.final_clock(datetime.now(timezone.utc))
        except BaseException as error:
            if self.first_error is None: self.first_error = error
            raise self.first_error

    def before_mutation(self):
        need(self.reservation is not None, 'numeric_reservation_required_BEFORE_D_effect')
        need(self.mutations < writer.MAX_MUTATIONS, 'finite_effect_budget_exhausted')
        self.check(); self.mutations += 1; self.final_clock(datetime.now(timezone.utc))

    def _occupy_original_active_state(self):
        with self.worker._research_d_state_lock:
            self.check()
            path = Path(self.worker._active_task_state_path)
            before = stage.b.read(path, MAX_RECORD); state = decode(before)
            need(FIELD not in state, 'old_initialization_reservation_retained_no_retry')
            value = {'schema': FIELD, 'mode': MODE, 'boundary': deepcopy(self.boundary),
                'task_input_sha256': live.input_identity(self.task), 'scope_sha256': self.cp.scope_hash,
                'binding_sha256': c.digest(self.binding), 'binding': deepcopy(self.binding),
                'preimage_sha256': c.digest(state),
                'budget': deepcopy(self.pre_budget),
                'mediated_operational_cut_at_reservation': deepcopy(self.cut_view),
                'allocation_bytes': TOTAL_CHARGE,
                'status': 'RESERVED_UNKNOWN_UNTIL_RECONCILED', 'refund': False,
                'same_claim_retry': False, 'historical_charge': 'UNKNOWN_RETAINED'}
            after = deepcopy(state); after[FIELD] = value
            need(len(c.encoded(after)) <= MAX_RECORD, 'original_active_state_record_bound')
            self.check()
            need(stage.b.read(path, MAX_RECORD) == before, 'original_active_state_CAS_changed')
            self.pins(); self.authority_check(); self.final_clock(datetime.now(timezone.utc))
            # Original authorized C metadata consumer, never a new D ledger.
            self.worker._research_d_atomic_active_state(after)
            self.reservation = value
            need(decode(stage.b.read(path, MAX_RECORD)) == after,
                 'original_active_reservation_readback_UNKNOWN')
            self.check()

    def initialize(self):
        """One directory then original five DATA/two publications/exact cleanup.

        Private source adapters retain original record/ref/CAS/recovery bodies;
        their globals explicitly select this new phase, not the old semantics.
        No config adoption or ResearchDIO attachment happens here.
        """
        if self.first_error is not None: raise self.first_error
        need(not self.directory_created, 'single_initialization_no_retry')
        try:
            self.check(); need(not self.cp.path.exists(), 'late_namespace_conflict_retained')
            self.final_clock(datetime.now(timezone.utc))
            self.directory_created = True  # occupy before first D effect
            self.cp.path.mkdir(parents=False, exist_ok=False)
            self.check()
            api = _writer_adapter()
            api['write_initial_stages'](self)
            api['publish_initial_stages'](self)
            api['cleanup_initial_pending'](self)
            # Cleanup completion is not budget success. Actual native accounting
            # must finish before this candidate can report initialized facts.
            if finite_namespace.FIELD in self.binding:
                result = finite_namespace.control_complete(self)
                self.worker._d_positive_bootstrap_completion = Completion(self)
                return result
            self.after_stock = StockCapture(self.owner, self.binding)
            post = self.after_stock.check()
            before_lower = self.stock.sample.get('allocated_lower_bound_bytes')
            need(type(before_lower) is int and 0 <= before_lower <=
                 self.stock.sample['allocated_upper_bound_bytes'], 'actual_before_lower_required')
            # Subtract a lower bound, never an upper that could hide growth.
            growth = max(0, post['allocated_upper_bound_bytes'] - before_lower)
            need(post['volume']['volume_id'] == self.stock.sample['volume']['volume_id'],
                 'actual_post_volume_changed')
            need(post['volume']['allocation_unit_bytes'] == self.unit
                 and post['scope_sha256'] == self.binding['scope_sha256'],
                 'actual_post_scope_or_allocation_unit_changed')
            confirmed_growth = max(0, post['allocated_lower_bound_bytes'] -
                                   self.stock.sample['allocated_upper_bound_bytes'])
            need(confirmed_growth <= TOTAL_CHARGE, 'actual_initial_growth_OVERSHOOT_reconcile_no_refund')
            need(growth <= TOTAL_CHARGE, 'observed_growth_upper_exceeds_reservation_reconcile_no_refund')
            inputs = self.authority_check()
            # Both actual observed stock and the original occupied charge remain
            # conservative; negative changes never refund the reservation.
            post_day = day_evidence.capture(self.after_stock, self.window, self.C_window)
            post_usage = post_day.check(post)
            need(post_usage['daily_net_growth_upper_bytes'] + inputs['pending']['persistent_growth_bytes']
                 <= DAY_CAP, 'observed_day_upper_exceeds_cap_reconcile_no_refund')
            result = {'schema': 'finite_positive_initialization_observation_v1',
                'actual_scope_positive_growth_upper_bytes': growth, 'retained_reservation_bytes': TOTAL_CHARGE,
                'source_day_usage_after_initialization': post_usage,
                'checkpoint_head_sha256': c.digest(self.prepared_reference),
                'original_CP_recovery_compatible': True, 'initialization_native_observed': True,
                'config_adopted': False, 'research_admission_issued': False,
                'execution_eligible': False, 'refund': False, 'retry': False}
            c.encoded(result); self.check()
            self.worker._d_positive_bootstrap_completion = Completion(self)
            return result
        except BaseException as error:
            if self.first_error is None: self.first_error = error
            raise self.first_error


def _writer_adapter():
    need(pin(writer) == PINS['qf_d_positive_control_writer_actual186_v4'], 'writer_adapter_source_changed')
    namespace = dict(vars(writer)); namespace['Phase'] = PositivePhase
    names = ('native_new', 'initial_records', 'write_initial_stages',
             'publish_initial_stages', 'cleanup_initial_pending')
    for name in names:
        old = getattr(writer, name)
        namespace[name] = FunctionType(old.__code__, namespace, name, old.__defaults__, old.__closure__)
    # Original body retains phase.charge=256MiB in CONTROL_FIELD before the
    # original state/ref/intent hashes are chosen. C evidence is never cleared.
    return namespace


def retention_methods(worker):
    pins = {}
    for name in ('_research_d_atomic_active_state', '_clear_active_task_state'):
        pins.update(methods.method_source(worker, name))
    need(len(pins) == 1 and next(iter(pins.values())) == worker._runtime_source_hash,
         'actual_semantic_Worker_retention_source_required')
    raw = stage.b.read(Path(next(iter(pins))), 1024 * 1024)
    tree = ast.parse(raw)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'LocalWorker')
    members = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    atomic = members['_research_d_atomic_active_state']
    need(len(atomic.body) == 1 and isinstance(atomic.body[0], ast.With),
         'atomic_original_lock_retention_shape_required')
    body = atomic.body[0].body
    need(len(body) == 3 and ast.unparse(body[0]) ==
         'import qf_d_finite_positive_operational_bootstrap_v6 as _d_positive'
         and ast.unparse(body[1]) == "payload = __import__('qf_active_state_results').prepare(self, payload, _d_positive.preserve_active_state)"
         and ast.unparse(body[2]) == "__import__('qf_active_state_results').write(self, payload)",
         'actual_original_active_consumer_retention_required')
    clear = members['_clear_active_task_state'].body
    need(len(clear) == 1 and isinstance(clear[0], ast.With)
         and len(clear[0].body) == 3
         and ast.unparse(clear[0].body[0]) == 'import qf_d_finite_positive_operational_bootstrap_v6 as _d_positive'
         and ast.unparse(clear[0].body[1]) == "__import__('qf_active_state_results').guard_clear(self, _d_positive.require_active_state_clearable)"
         and isinstance(clear[0].body[2], ast.Try), 'actual_original_clear_refusal_required')
    return pins


def _run(worker, task):
    """Explicit maintenance entry; original package/intent/Host/owner route.

    A newly assembled semantic Worker must dispatch this exact selector. This
    function never changes the old selector, config, loadedIO or engine route.
    """
    params = task['params']
    need(task.get('task_type') in TASK_TYPES and set(params) <= PARAM_KEYS
         and params.get('D_first_adopt') == MODE and params.get('action') == 'adopt'
         and params.get('read_only') is False and params.get('no_model_call') is True
         and params.get('live_forbidden') is True and params.get('deploy_forbidden') is True,
         'explicit_positive_maintenance_selector_required')
    with ExitStack() as custody:
        with worker._research_d_state_lock:
            stage.b.original_custody(worker, task)
            original_plan, host_sha = stage.package(worker, task)
            raw, disk, metadata = stage.origin.config_snapshot(worker)
            need(metadata['binding_keys_equal'] and disk.get('research_d_io_binding_ref') is None
                 and worker.config.get('research_d_io_binding_ref') is None,
                 'actual_unbound_original_config_required')
            intent = params['intent']
            need(c.digest(intent) == params['intent_sha256'], 'original_intent_changed')
            binding = stage.validate_intent(intent, original_plan)
            need(stage.origin.digest(raw) == intent['expected_config']['sha256'],
                 'original_config_CAS_changed')
            host = custody.enter_context(stage.origin.HostProcessChain())
            stage.origin.verify_host(stage.origin.host_metadata(worker, host),
                                     str(worker.config_path), host_sha)
            owner = live.OnDemandStorageOwner(worker, binding, stage.WindowsFilesystem())
            need(owner.verify_runtime(binding['runtime']), 'actual_original_runtime_required')
            window = custody.enter_context(claimed.Window(worker, task, binding, owner))
            C_window = custody.enter_context(parent_C.Window(worker))
            changed = stage.config_bytes(disk, binding)
            cut = custody.enter_context(authority.open_cut(sys.modules[__name__],
                worker, task, owner, window, C_window, host))
            phase = PositivePhase(window, C_window, host, binding, cut,
                intent['expected_config']['sha256'], stage.origin.digest(changed))
            result = phase.initialize()
            response = {'status': 'success', 'summary': 'finite_positive_control_initialized_not_adopted',
                        'details': result, 'evidence_count': 0}
            need(stage.b.result_fits_submission(worker, task, response), 'original_result_payload_bound')
            phase.check(); phase.final_clock(datetime.now(timezone.utc))
    # Original context exits authenticate claim/source after all native closes.
    # No success research or config adoption is inferred from initialization.
    with worker._research_d_state_lock:
        with phase.owner.guard(phase.task) as terminal: phase.boundary = deepcopy(terminal)
    phase.pins()
    need(phase.identity == (worker._runtime_instance_id, worker._runtime_source_hash, worker.node_id),
         'terminal_actual_worker_changed')
    phase.final_clock(datetime.now(timezone.utc))
    return response


def run(worker, task):
    """Preserve the primary even if original context cleanup also refuses."""
    try:
        return _run(worker, task)
    except BaseException as error:
        phase = getattr(worker, '_d_positive_bootstrap_phase', None)
        capture = getattr(worker, authority.FIELD, None)
        if (type(capture) is authority.Capture and capture.task == task
                and capture.first_error is not None):
            primary = capture.first_error
            record_failure(primary, phase if type(phase) is PositivePhase and phase.task == task else None,
                           preserved=True)
            raise primary
        if type(phase) is PositivePhase and phase.task.get('task_id') == task.get('task_id'):
            if phase.first_error is None: phase.first_error = error
            completion = getattr(worker, '_d_positive_bootstrap_completion', None)
            if type(completion) is Completion and completion.phase is phase:
                del worker._d_positive_bootstrap_completion
            record_failure(phase.first_error, phase, preserved=True)
            raise phase.first_error
        record_failure(error, None, preserved=False)
        raise


def preserve_active_state(worker, payload):
    """Mandatory method insertion before original atomic write, no clearing.

    Carry the exact original reservation even for a different next task. A
    future reconciler must prove disposition separately; this helper never
    clears it from a Hub terminal status or a caller receipt.
    """
    path = Path(worker._active_task_state_path)
    try: old = decode(stage.b.read(path, MAX_RECORD))
    except FileNotFoundError: return payload
    if FIELD not in old: return payload
    retained = old[FIELD]
    need(type(retained) is dict and retained.get('schema') == FIELD,
         'unknown_existing_reservation_record_retained')
    value = deepcopy(payload)
    need(FIELD not in value or value[FIELD] == retained, 'reservation_overwrite_forbidden')
    value[FIELD] = deepcopy(retained)
    need(len(c.encoded(value)) <= MAX_RECORD, 'retained_active_state_bound')
    return value


def require_active_state_clearable(worker):
    try: value = decode(stage.b.read(Path(worker._active_task_state_path), MAX_RECORD))
    except FileNotFoundError: return
    if FIELD not in value: return
    actual = getattr(worker, '_d_positive_bootstrap_completion', None)
    need(type(actual) is Completion and actual.worker is worker,
         'positive_initialization_UNKNOWN_requires_reconciliation_no_clear')
    actual.check(value[FIELD])


class Completion:
    """Only duplicate C evidence may clear; original D charge never clears.

    Loss of this live source object after interruption leaves the C marker
    blocked. No recovered caller dict, Hub terminal or a missing CP authorizes
    clearance. An explicit source-qualified recovery remains a separate cut.
    """
    def __init__(self, phase):
        need(type(phase) is PositivePhase and phase.seal is writer.SEAL
             and phase.completed and phase.first_error is None and phase.marker_removed,
             'actual_native_completed_phase_required')
        self.seal = SEAL; self.worker = phase.worker; self.phase = phase
        self.reservation = deepcopy(phase.reservation)
        self.head = deepcopy(phase.prepared_reference); self.state = deepcopy(phase.prepared_state)
        self.check(self.reservation)

    def check(self, reservation):
        p = self.phase
        need(self.seal is SEAL and type(p) is PositivePhase and p.first_error is None
             and reservation == self.reservation and p.reservation == self.reservation,
             'source_completed_reservation_changed')
        p.pins(); plain(p.cp.path)
        need(p.cp.load() == (self.state, c.digest(self.head))
             and p.cp.read('binding.json') == c.encoded(p.binding)
             and not (p.cp.path / 'pending.json').exists(), 'original_durable_positive_charge_changed')
        charge = self.state[stage.CONTROL_FIELD]
        need(charge['used_bytes'] >= TOTAL_CHARGE and charge['charged_bytes'] >= TOTAL_CHARGE
             and charge['refund'] is False, 'original_positive_charge_must_remain')
        need(p.identity == (self.worker._runtime_instance_id, self.worker._runtime_source_hash,
                            self.worker.node_id), 'completion_actual_worker_changed')


FAILURE_CODES = frozenset({
    'explicit_positive_maintenance_selector_required', 'typed_claimed_maintenance_required',
    'explicit_original_initialization_allocation_insufficient',
    'actual_original_windows_and_Host_required', 'actual_original_owner_binding_required',
    'actual_complete_all11_stock_required', 'finite_native_stock_incomplete',
    'current_stock_or_disjoint_P_UNKNOWN', 'insufficient_actual_daily_remaining_upper',
    'original_and_Owner_current_D_headroom', 'original_physical_RAM_25pct_margin',
    'terminal_original_and_Owner_D_headroom', 'actual_original_lease_expired',
    'actual_project_window_expired', 'actual_config_window_expired',
    'actual_mediated_window_expired', 'actual_stock_interval_not_mediated',
    'current_effect_pending_exceeds_day_reservation',
    'business_day_crossed_reservation_retained', 'old_initialization_reservation_retained_no_retry',
    'original_active_state_CAS_changed', 'original_active_reservation_readback_UNKNOWN',
    'old_head_requires_reconciliation', 'old_pending_requires_reconciliation',
    'late_namespace_conflict_retained', 'absent_single_root_existing_parent_required_no_recovery_fallback',
    'numeric_reservation_required_BEFORE_D_effect', 'finite_effect_budget_exhausted',
    'single_initialization_no_retry', 'actual_initial_growth_OVERSHOOT_reconcile_no_refund',
    'observed_growth_upper_exceeds_reservation_reconcile_no_refund',
    'observed_day_upper_exceeds_cap_reconcile_no_refund', 'actual_post_volume_changed',
    'actual_atomic_original_active_consumer_retention_required',
    'positive_initialization_UNKNOWN_requires_reconciliation_no_clear',
})


FAILURE_FIELD = '_d_operational_positive_failure_source_v2'


class Failure:
    def __init__(self, token, error, phase, preserved):
        need(token is SEAL, 'source_failure_only')
        self.seal=SEAL;self.error=error;self.preserved=preserved
        self.attempted=(phase.directory_created if type(phase) is PositivePhase
                        and type(getattr(phase,'directory_created',None)) is bool else None)


def record_failure(error, phase, *, preserved):
    # The same exception remains primary; the receipt is only safe diagnostics.
    try:setattr(error, FAILURE_FIELD, Failure(SEAL,error,phase,preserved))
    except BaseException:pass


def failure_code(error):
    value=error.args[0] if type(error) is ValueError and len(error.args)==1 else None
    if type(value) is not str:return 'UNAVAILABLE','UNMAPPED'
    prefix='D_positive_bootstrap:mediated_operational:'
    if value.startswith(prefix):
        code=value[len(prefix):]
        return ('OPERATIONAL_BRIDGE',code) if code in authority.CODES else ('UNAVAILABLE','UNMAPPED')
    prefix='D_positive_bootstrap:'
    if value.startswith(prefix):
        code=value[len(prefix):]
        return ('POSITIVE_BUDGET',code) if code in FAILURE_CODES else ('UNAVAILABLE','UNMAPPED')
    try:
        module=sys.modules.get(authority.MODULE)
        if module is None or pin(module)!=authority.SOURCE_SHA256:
            return 'UNAVAILABLE','UNMAPPED'
        if value.startswith('D_mediated:'):
            code=value[len('D_mediated:'):]
            return ('MEDIATED_CUT',code) if code in module.CODES else ('UNAVAILABLE','UNMAPPED')
        if value.startswith('D_actor:'):
            if pin(module.actor)!='82c2919fb7f892df70d8234988493cb913d9511277d065602c026010a323e1a9':
                return 'UNAVAILABLE','UNMAPPED'
            code=value[len('D_actor:'):]
            return ('ACTOR_SOURCE',code) if code in module.actor.CODES else ('UNAVAILABLE','UNMAPPED')
        if value.startswith('D_effect:'):
            if pin(module.p)!='92f845f599c3ac79d8984f413bd5e34c6748a4fee4fbcf8fd1b27fcb2a7d41c5':
                return 'UNAVAILABLE','UNMAPPED'
            code=module.p.safe_code(value)
            return ('REGISTERED_EFFECT',code) if code!='UNMAPPED' else ('UNAVAILABLE','UNMAPPED')
    except BaseException:pass
    return 'UNAVAILABLE','UNMAPPED'


def held_result(error):
    """Only fixed source codes; physical attempt is typed actual phase or UNKNOWN."""
    layer,predicate=failure_code(error)
    proof=getattr(error,FAILURE_FIELD,None)
    valid=type(proof) is Failure and proof.seal is SEAL and proof.error is error
    return {'status':'failed','summary':'finite_operational_positive_initialization_held',
        'details':{'schema':'bounded_operational_positive_failure_v2',
            'source_layer':layer,'predicate':predicate,
            'exception_class':type(error).__name__ if type(error).__name__ in
                ('ValueError','OSError','PermissionError','FileNotFoundError','ImportError') else 'UNCLASSIFIED',
            'first_failure_preserved':proof.preserved if valid else False,
            'D_initialization_effect_attempted':proof.attempted if valid else None,
            'raw_error_exported':False,'engine_started':False,'admission_issued':False,
            'reservation_refunded':False,'same_claim_retry':False},'evidence_count':0}
