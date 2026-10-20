"""Actual186-compatible positive initialization and original guarded C config CAS.

The actual186 Host object evidence implementation is preserved by the
positive source profile. Original disk/loaded-required synchronization and
partial/UNKNOWN behavior are unchanged from reviewed config v2.

The original CP/head/256MiB charge is reused, never initialized twice. Private
CodeType adapters preserve the reviewed C native body. This is a new maintenance
semantic entry, not an old receipt/grant or research admission. Main alone
assembles its exact method-preserving dispatch and may execute it.
"""
import ast
import qf_d_operational_diagnostic_v1 as diagnostic
import hashlib
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from types import FunctionType

import qf_d_finite_positive_operational_bootstrap_v6 as positive
import qf_d_positive_control_config_actual186_v2 as original_config

MODE = positive.MODE
POSITIVE_SHA='651b7c13f867f3bb7d1f9737de8059032f2f2f76277f17d4d3b3613d349b3374'
CONFIG_SHA = '36961b986c221bab24649af6c433fcdd213c4e046177ce676e8757670c7111d4'
SEAL = object()
MAX_MUTATIONS = original_config.MAX_MUTATIONS
FIELD = '_d_positive_operational_config_adoption_v5'


def need(value, code):
    positive.need(value, 'config_v2:' + code)


def source_identity():
    need(positive is sys.modules.get('qf_d_finite_positive_operational_bootstrap_v6')
         and original_config is sys.modules.get('qf_d_positive_control_config_actual186_v2'),
         'actual_loaded_source_modules_required')
    need(positive.pin(positive) == POSITIVE_SHA
         and positive.pin(original_config) == CONFIG_SHA,
         'reviewed_positive_or_original_config_source_changed')
    raw = positive.stage.b.read(Path(original_config.__file__), 128 * 1024)
    compiled = compile(raw, str(Path(original_config.__file__)), 'exec', dont_inherit=True)
    need(original_config.replace_config.__code__ ==
         positive.methods.code_member(compiled, 'replace_config')
         and original_config.replace_config.__globals__ is vars(original_config),
         'actual_original_C_config_body_required')
    return positive.pin(sys.modules[__name__])


from qf_typed_migration_r2 import namespace as finite_namespace

class ConfigPhase:
    """Actual completed R3 control plus exact original C-only configuration.

    The maintenance lifetime is the original positive session, actual renewed
    claim and authenticated finite project/config windows. No expired research
    write certificate/history receipt is extended or used here.
    """
    def __init__(self, phase, disk, changed):
        need(type(phase) is positive.PositivePhase and phase.seal is positive.writer.SEAL
             and phase.completed and phase.marker_removed and phase.first_error is None,
             'actual_completed_positive_control_required')
        completion = getattr(phase.worker, '_d_positive_bootstrap_completion', None)
        need(type(completion) is positive.Completion and completion.phase is phase,
             'actual_retained_positive_completion_required')
        completion.check(phase.reservation)
        need(type(disk) is dict and type(changed) is bytes
             and 0 < len(changed) <= positive.stage.origin.MAX_CONFIG
             and changed == positive.stage.config_bytes(disk, phase.binding)
             and hashlib.sha256(changed).hexdigest() == phase.config_after,
             'original_exact_changed_config_required')
        self.seal = SEAL; self.control = phase; self.worker = phase.worker
        self.disk = deepcopy(disk); self.raw = changed
        self.path = Path(self.worker.config_path)
        need(PureWindowsPath(str(self.path)) == PureWindowsPath(phase.C_window.values['config_path']),
             'actual_original_C_config_path_required')
        marker = phase.prepared_state[positive.stage.FIELD]
        need(marker['expected_config_before_sha256'] == phase.config_before
             and marker['expected_config_after_sha256'] == phase.config_after,
             'actual_durable_config_CAS_identity_required')
        self.before = phase.config_before; self.after = phase.config_after
        self.transaction = positive.c.digest(phase.binding)
        self.temp = self.path.with_name('.' + self.path.name + '.D-first-' + self.transaction + '.tmp')
        self.backup = self.path.with_name('.' + self.path.name + '.D-first-' + self.transaction + '.before')
        self.started = datetime.now(timezone.utc)
        self.own_sha = source_identity()
        self.binding_ref = positive.decode(changed).get('research_d_io_binding_ref')
        need(self.binding_ref == {'path': str(PureWindowsPath(phase.binding['checkpoint_root'])/'binding.json') if finite_namespace.FIELD in phase.binding else positive.stage.BINDING,
             'sha256': positive.c.digest(phase.binding)}
             and positive.decode(changed).get('research_d_io_required') is True,
             'original_exact_required_binding_postimage')
        need(type(self.worker.config) is dict,
             'actual_loaded_original_configuration_required')
        self.memory_before = {key: deepcopy(self.worker.config.get(key)) for key in
                              ('research_d_io_required', 'research_d_io_binding_ref')}
        self.fail_closed = self.memory_synced = False
        self.snapshot = (deepcopy(phase.binding), deepcopy(phase.prepared_state),
            deepcopy(phase.prepared_reference), phase.expected_head_raw,
            phase.expected_binding_raw, deepcopy(phase.context), deepcopy(phase.reservation))
        self.attempted = False; self.mutations = 0; self.replaced = False; self.first_error = None
        previous = getattr(self.worker, FIELD, None)
        need(previous is None, 'previous_configuration_attempt_retained_no_retry')
        setattr(self.worker, FIELD, self)
        self.check()
        # Once this explicit authorized adoption attempt is qualified, make
        # the original loaded Worker required gate fail closed before C effects.
        # A failed/ambiguous Replace cannot leave the old optional engine path.
        # No IO/claim/admission or guessed binding reference is installed.
        with self.worker._research_d_state_lock:
            self.check(); self.clock()
            self.worker.config['research_d_io_required'] = True
            self.fail_closed = True

    def check(self):
        if self.first_error is not None: raise self.first_error
        phase = self.control
        try:
            need(self.seal is SEAL and type(phase) is positive.PositivePhase
                 and phase.seal is positive.writer.SEAL and phase.completed
                 and phase.marker_removed and phase.first_error is None,
                 'completed_positive_control_changed')
            need(self.snapshot == (phase.binding, phase.prepared_state,
                 phase.prepared_reference, phase.expected_head_raw, phase.expected_binding_raw,
                 phase.context, phase.reservation), 'original_control_inputs_changed')
            phase.window.observation(); phase.C_window.observation()
            with self.worker._research_d_state_lock:
                with phase.owner.guard(phase.task) as boundary:
                    phase.host.recheck()
                    inputs = {'pending': phase.cut_view['pending']}
            phase.host.recheck()
            positive.plain(phase.cp.path / 'pending.json')
            need(not (phase.cp.path / 'pending.json').exists(), 'unknown_initial_pending_retained')
            need(phase.cp.load() == (phase.prepared_state, positive.c.digest(phase.prepared_reference))
                 and phase.cp.read('binding.json') == phase.expected_binding_raw,
                 'original_completed_checkpoint_changed')
            completion = getattr(self.worker, '_d_positive_bootstrap_completion', None)
            need(type(completion) is positive.Completion and completion.phase is phase,
                 'actual_retained_positive_completion_required')
            completion.check(phase.reservation)
            active = positive.decode(positive.stage.b.read(
                Path(self.worker._active_task_state_path), positive.MAX_RECORD))
            need(active.get(positive.FIELD) == phase.reservation, 'original_C_reservation_changed')
            charge = phase.prepared_state[positive.stage.CONTROL_FIELD]
            need(charge['used_bytes'] >= positive.TOTAL_CHARGE
                 and charge['charged_bytes'] >= positive.TOTAL_CHARGE and charge['refund'] is False,
                 'original256MiB_charge_must_remain')
            physical = positive.resources.native_memory_and_D()
            need(physical['ram_available_bytes'] - positive.PARENT_MEMORY_UPPER >=
                 (physical['ram_total_bytes'] + 3) // 4, 'original_physical_RAM_25pct_margin')
            peak = inputs['pending']['peak_bytes']
            reserve = max(20 * 1024 ** 3, 2 * (peak + positive.TOTAL_CHARGE),
                          10_000_000_000, (physical['d_capacity_bytes'] + 9) // 10)
            need(physical['d_capacity_bytes'] == phase.stock.sample['volume']['capacity_bytes']
                 and physical['d_free_bytes'] - peak - positive.TOTAL_CHARGE >= reserve,
                 'original_and_Owner_D_headroom')
            actual_raw = positive.stage.b.read(self.path, positive.stage.origin.MAX_CONFIG)
            need(hashlib.sha256(actual_raw).hexdigest() == (self.after if self.replaced else self.before),
                 'original_config_preimage_or_postimage_changed')
            if finite_namespace.FIELD not in phase.binding:
                phase.daily_usage_upper = phase.day_usage.check(phase.stock.sample)['daily_net_growth_upper_bytes']
            phase.pins()
            need(source_identity() == self.own_sha, 'configuration_adapter_source_changed')
            need(getattr(self.worker, FIELD, None) is self
                 and phase.identity == (self.worker._runtime_instance_id,
                     self.worker._runtime_source_hash, self.worker.node_id)
                 and Path(self.worker.config_path) == self.path,
                 'actual_worker_or_config_path_changed')
            if self.fail_closed:
                need(self.worker.config.get('research_d_io_required') is True
                     and self.worker.config.get('research_d_io_binding_ref') ==
                         (self.binding_ref if self.memory_synced else
                          self.memory_before['research_d_io_binding_ref']),
                     'original_loaded_required_or_binding_changed')
            else:
                need(all(self.worker.config.get(key) == value
                         for key, value in self.memory_before.items()),
                     'original_loaded_configuration_changed')
            self.boundary = deepcopy(boundary); phase.boundary = deepcopy(boundary)
            pending = phase.authority_check()['pending']['peak_bytes']
            phase.check_headroom(physical, pending); self.clock()
        except BaseException as error:
            if self.first_error is None: self.first_error = error
            raise self.first_error

    def clock(self):
        now = datetime.now(timezone.utc)
        need(self.control.started <= self.started <= now, 'terminal_clock_rollback')
        self.control.final_clock(now)

    def effect(self):
        need(self.mutations < MAX_MUTATIONS, 'finite_config_effect_limit')
        self.check(); self.mutations += 1; self.clock()


def replace_config(phase):
    """Call the exact reviewed native C body with this explicit phase class."""
    need(type(phase) is ConfigPhase and phase.seal is SEAL,
         'actual_configuration_phase_required')
    phase.check()
    # Original body includes descriptor read, C CREATE_NEW, held-handle final
    # path/volume, write/flush/close, preimage CAS, ReplaceFile and readback.
    # Only the class/seal/finite guard selects the new maintenance contract.
    namespace = dict(vars(original_config))
    namespace.update(ConfigPhase=ConfigPhase, SEAL=SEAL)
    body = FunctionType(original_config.replace_config.__code__, namespace,
                        'replace_config', original_config.replace_config.__defaults__)
    return body(phase)


def _initialize_then_configure(phase, disk, changed):
    initialization = phase.initialize()
    config_phase = ConfigPhase(phase, disk, changed)
    configuration = replace_config(config_phase)
    with phase.worker._research_d_state_lock:
        config_phase.check(); config_phase.clock()
        # Synchronize only the exact original adopted binding after native
        # Replace/readback succeeded. Actual IO remains absent and cannot run.
        phase.worker.config['research_d_io_binding_ref'] = deepcopy(config_phase.binding_ref)
        config_phase.memory_synced = True
        config_phase.check(); config_phase.clock()
    if phase.binding['runtime'].get('version') == '2026.9':
        _attach_completed_ft9(phase, config_phase)
        return dict(initialization=initialization, configuration=configuration,
                    config_adopted=True, research_IO_attached=True,
                    execution_eligible=False, admission_issued=False,
                    loaded_D_required=True, loaded_binding_synchronized=True,
                    refund=False, automatic_retry=False)
    return dict(initialization=initialization, configuration=configuration,
                config_adopted=True, research_IO_attached=False,
                execution_eligible=False, admission_issued=False,
                loaded_D_required=True, loaded_binding_synchronized=True,
                refund=False, automatic_retry=False)


def _ft9_attachment_identity(phase, io, io_type, owner_type, state, head):
    need(type(io) is io_type and type(io.owner) is owner_type
         and io.worker is phase.worker and io.owner.worker is phase.worker
         and io.owner.io is io and io.binding == phase.binding
         and io.owner.binding == phase.binding and io.scope == phase.binding['scope']
         and io.active is None and io._task is None
         and io.checkpoint.path == phase.cp.path,
         'actual_FT9_first_IO_identity_required')
    need((state, head) == (phase.prepared_state, positive.c.digest(phase.prepared_reference)),
         'FT9_attachment_must_preserve_actual_checkpoint')
    charge = state[positive.stage.CONTROL_FIELD]
    need(charge['used_bytes'] >= positive.TOTAL_CHARGE
         and charge['charged_bytes'] >= positive.TOTAL_CHARGE and charge['refund'] is False,
         'FT9_attachment_original_nonzero_charge_retained')
    return True


def _check_attached_ft9(phase, config_phase):
    import qf_d_first_adopt as first
    from qf_d_forward_maintenance import ForwardStorageOwner
    from qf_typed_migration_r2 import current, loaded
    loaded.module(current)
    current.sources()
    from qf_typed_migration_r2 import io as typed_io
    io = getattr(phase.worker, '_research_d_io', None)
    need(io is config_phase.attached_ft9_io, 'actual_FT9_attached_IO_changed')
    current.qualified_io(phase.worker, io)
    state, head = io.checkpoint.load()
    from qf_research_d_live import LiveResearchDIO, OnDemandStorageOwner
    namespace_route = finite_namespace.FIELD in phase.binding
    expected_type = typed_io.TypedResearchDIO if type(io) is typed_io.TypedResearchDIO else (LiveResearchDIO if namespace_route else first.FirstResearchDIO)
    if expected_type is typed_io.TypedResearchDIO:
        need(io._original_io is config_phase.attached_ft9_first_io,
             'actual_FT9_attached_IO_changed')
    _ft9_attachment_identity(phase, io, expected_type, OnDemandStorageOwner if namespace_route else ForwardStorageOwner, state, head)
    current.lineage(phase.worker, io, state, head)
    config_phase.check(); config_phase.clock()
    return io


def _attach_completed_ft9(phase, config_phase):
    if finite_namespace.FIELD in phase.binding:
        try:
            finite_namespace.attach_completed(phase, config_phase)
            return _check_attached_ft9(phase, config_phase)
        except BaseException as error:
            phase.worker._research_d_io = None
            if config_phase.first_error is None: config_phase.first_error = error
            raise config_phase.first_error
    import qf_d_first_adopt as first
    need(phase.binding['runtime']['version'] == '2026.9'
         and config_phase.replaced and config_phase.memory_synced
         and getattr(phase.worker, '_research_d_io', None) is None
         and not hasattr(config_phase, 'ft9_attachment_attempted'),
         'single_completed_FT9_attachment_required')
    # This sticky occupancy precedes the original constructor. A failure keeps
    # config/CP/charge, required=True and first error; no retry or refund.
    config_phase.ft9_attachment_attempted = True
    config_phase.check(); config_phase.clock()
    try:
        io = first.attach(phase.worker, phase.binding, phase.owner.fs)
        config_phase.attached_ft9_first_io = io
        config_phase.attached_ft9_io = io
        _check_attached_ft9(phase, config_phase)
        from qf_typed_migration_r2 import io as typed_io
        typed = typed_io.attach_completed_first(phase.worker, io, config_phase)
        config_phase.attached_ft9_io = typed
        return _check_attached_ft9(phase, config_phase)
    except BaseException as error:
        phase.worker._research_d_io = None
        if config_phase.first_error is None:
            config_phase.first_error = error
        raise config_phase.first_error


def _terminal_configuration_check(phase):
    actual = getattr(phase.worker, FIELD, None)
    need(type(actual) is ConfigPhase and actual.control is phase and actual.replaced,
         'actual_native_configuration_completion_required')
    actual.check(); actual.clock()
    if phase.binding['runtime'].get('version') == '2026.9':
        _check_attached_ft9(phase, actual)


def _entry_body(recorder):
    """Only two explicit insertion points in the real fixed R3 entry body."""
    source_identity()
    raw = positive.stage.b.read(Path(positive.__file__), 128 * 1024)
    compiled = compile(raw, str(Path(positive.__file__)), 'exec', dont_inherit=True)
    need(positive._run.__code__ == positive.methods.code_member(compiled, '_run')
         and positive._run.__globals__ is vars(positive)
         and positive.run.__code__ == positive.methods.code_member(compiled, 'run')
         and positive.run.__globals__ is vars(positive), 'actual_original_R3_entry_body_required')
    tree = ast.parse(raw)
    entry = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == '_run')
    init = [node for node in ast.walk(entry) if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == 'result' and ast.unparse(node.value) == 'phase.initialize()']
    need(len(init) == 1, 'single_original_initialization_hook_required')
    init[0].value = ast.parse('_initialize_then_configure(phase, disk, changed)', mode='eval').body
    # Preserve the original response contract but describe the new final action.
    summaries = [node for node in ast.walk(entry) if isinstance(node, ast.Constant)
                 and node.value == 'finite_positive_control_initialized_not_adopted']
    need(len(summaries) == 1, 'single_original_response_summary_required')
    summaries[0].value = 'finite_positive_control_config_adopted_no_research'
    need(isinstance(entry.body[-1], ast.Return)
         and ast.unparse(entry.body[-1].value) == 'response', 'original_terminal_return_required')
    outer = next(n for n in entry.body if isinstance(n, ast.With))
    inner = outer.body[0]
    need(isinstance(inner, ast.With), 'original_held_custody_shape_required')
    guards = [n for n in inner.body if isinstance(n, ast.Expr)
              and ast.unparse(n.value) == 'phase.check()']
    need(len(guards) == 1, 'single_held_terminal_guard_required')
    guards[0].value = ast.parse('_terminal_configuration_check(phase)', mode='eval').body
    entry = diagnostic.instrument(entry)
    private_tree = ast.fix_missing_locations(ast.Module(body=[entry], type_ignores=[]))
    code = positive.methods.code_member(compile(private_tree, str(Path(__file__)), 'exec',
        dont_inherit=True), '_run')
    namespace = dict(vars(positive))
    namespace.update(_diagnostic_recorder=recorder,
                     _initialize_then_configure=_initialize_then_configure,
                     _terminal_configuration_check=_terminal_configuration_check)
    return FunctionType(code, namespace, '_run')


CONFIG_CODES = frozenset(['actual_completed_positive_control_required', 'actual_configuration_phase_required', 'actual_durable_config_CAS_identity_required', 'actual_loaded_original_configuration_required', 'actual_loaded_source_modules_required', 'actual_native_configuration_completion_required', 'actual_original_C_config_body_required', 'actual_original_C_config_path_required', 'actual_original_R3_entry_body_required', 'actual_retained_positive_completion_required', 'actual_worker_or_config_path_changed', 'completed_positive_control_changed', 'configuration_adapter_source_changed', 'finite_config_effect_limit', 'original256MiB_charge_must_remain', 'original_C_reservation_changed', 'original_and_Owner_D_headroom', 'original_completed_checkpoint_changed', 'original_config_preimage_or_postimage_changed', 'original_control_inputs_changed', 'original_exact_changed_config_required', 'original_exact_required_binding_postimage', 'original_held_custody_shape_required', 'original_loaded_configuration_changed', 'original_loaded_required_or_binding_changed', 'original_physical_RAM_25pct_margin', 'original_terminal_return_required', 'previous_configuration_attempt_retained_no_retry', 'reviewed_positive_or_original_config_source_changed', 'single_held_terminal_guard_required', 'single_original_initialization_hook_required', 'single_original_response_summary_required', 'terminal_clock_rollback', 'unknown_initial_pending_retained', 'actual_FT9_first_IO_identity_required', 'FT9_attachment_must_preserve_actual_checkpoint', 'FT9_attachment_original_nonzero_charge_retained', 'actual_FT9_attached_IO_changed', 'single_completed_FT9_attachment_required'])

POSITIVE_CODES = frozenset(['absent_single_root_existing_parent_required_no_recovery_fallback', 'actual_NTFS_allocation_unit_required', 'actual_active_state_consumer_changed', 'actual_alias_native_source_required', 'actual_all11_scope_or_volume_changed', 'actual_before_lower_required', 'actual_binding_changed', 'actual_bootstrap_source_changed', 'actual_complete_all11_stock_required', 'actual_initial_growth_OVERSHOOT_reconcile_no_refund', 'actual_initial_head_changed', 'actual_mediated_window_expired', 'actual_native_completed_phase_required', 'actual_native_resource_volume_capacity_changed', 'actual_original_active_consumer_retention_required', 'actual_original_clear_refusal_required', 'actual_original_lease_expired', 'actual_original_owner_binding_required', 'actual_original_runtime_required', 'actual_original_source_changed', 'actual_original_windows_and_Host_required', 'actual_pending_changed', 'actual_post_scope_or_allocation_unit_changed', 'actual_post_volume_changed', 'actual_semantic_Worker_retention_source_required', 'actual_source_day_evidence_required', 'actual_stock_interval_not_mediated', 'actual_unbound_original_config_required', 'actual_volume_required', 'actual_worker_changed', 'alias_native_source_changed', 'atomic_original_lock_retention_shape_required', 'business_day_crossed_reservation_retained', 'completion_actual_worker_changed', 'current_effect_pending_exceeds_day_reservation', 'current_stock_or_disjoint_P_UNKNOWN', 'explicit_original_initialization_allocation_insufficient', 'explicit_positive_maintenance_selector_required', 'finite_DATA_plan_too_large', 'finite_effect_budget_exhausted', 'finite_initialization_clock', 'finite_native_stock_incomplete', 'finite_total_native_directory_read_bound', 'fixed_native_read_only_operation', 'held_pending_changed', 'insufficient_actual_daily_remaining_upper', 'late_namespace_conflict_retained', 'native_stock_deadline', 'native_stock_stale', 'numeric_reservation_required_BEFORE_D_effect', 'observed_day_upper_exceeds_cap_reconcile_no_refund', 'observed_growth_upper_exceeds_reservation_reconcile_no_refund', 'old_head_requires_reconciliation', 'old_initialization_reservation_retained_no_retry', 'old_pending_requires_reconciliation', 'original_active_reservation_readback_UNKNOWN', 'original_active_state_CAS_changed', 'original_active_state_record_bound', 'original_and_Owner_current_D_headroom', 'original_config_CAS_changed', 'original_config_preimage_changed', 'original_durable_positive_charge_changed', 'original_initialization_reservation_changed', 'original_intent_changed', 'original_native_per_advance_page_bound', 'original_paged_native_source_changed', 'original_physical_RAM_25pct_margin', 'original_positive_charge_must_remain', 'original_record_source_changed', 'original_result_payload_bound', 'parent_native_read_deadline', 'parent_native_shared_deadline', 'positive_initialization_UNKNOWN_requires_reconciliation_no_clear', 'reservation_overwrite_forbidden', 'retained_active_state_bound', 'retained_actual_stock_changed', 'same_claim_initialization_already_occupied', 'single_initialization_no_retry', 'source_completed_reservation_changed', 'source_failure_only', 'terminal_actual_worker_changed', 'terminal_alias_native_source_changed', 'terminal_original_and_Owner_D_headroom', 'terminal_paged_native_source_changed', 'typed_claimed_maintenance_required', 'unadopted_owner_only', 'unknown_existing_reservation_record_retained', 'unknown_pending_retained', 'writer_adapter_source_changed'])

def run(worker, task):
    """Forward diagnostic boundary; exact old guards and effects retained."""
    recorder = diagnostic.Recorder()
    try:
        try:
            source_identity()
        except BaseException as error:
            recorder.capture(error, 'SOURCE_IDENTITY')
            raise
        try:
            entry = _entry_body(recorder)
        except BaseException as error:
            recorder.capture(error, 'ENTRY_ASSEMBLY')
            raise
        namespace = dict(vars(positive)); namespace['_run'] = entry
        guarded = FunctionType(positive.run.__code__, namespace, 'run')
        return guarded(worker, task)
    except BaseException as error:
        old = getattr(error, positive.FAILURE_FIELD, None)
        valid_old = type(old) is positive.Failure and old.seal is positive.SEAL and old.error is error
        primary = error if valid_old and old.preserved else (
            recorder.first if recorder.first is not None else error)
        recorder.capture(primary, 'UNAVAILABLE' if valid_old and old.preserved else 'CLEANUP')
        if primary is not error:
            phase = getattr(worker, '_d_positive_bootstrap_phase', None)
            if not (type(phase) is positive.PositivePhase and phase.task == task):
                phase = None
            positive.record_failure(primary, phase, preserved=True)
        raise primary


def held_result(error):
    return diagnostic.result(error, positive, CONFIG_CODES, POSITIVE_CODES)


def diagnose_source():
    """Only loaded source/CodeType/AST checks; no Worker, custody, or effect."""
    recorder = diagnostic.Recorder()
    try:
        try:
            source = source_identity()
        except BaseException as error:
            recorder.capture(error, 'SOURCE_IDENTITY')
            raise
        try:
            _entry_body(recorder)
        except BaseException as error:
            recorder.capture(error, 'ENTRY_ASSEMBLY')
            raise
        return {'schema': 'bounded_operational_source_probe_v1',
            'status': 'SOURCE_CHECKS_ONLY', 'source_sha256': source,
            'D_initialization_effect_attempted': False, 'admission_issued': False,
            'execution_eligible': False, 'automatic_retry': False}
    except BaseException as error:
        return held_result(error)
