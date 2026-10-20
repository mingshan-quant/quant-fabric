"""Explicit first native adoption in the original Worker, not an old-head repair.

Only original claimed maintenance can enter. No code/path injection, empty old
ledger, research grant, full-day inference, fee mutation, or legacy fallback.
"""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import threading
from datetime import datetime, timezone

import qf_d_readonly_bootstrap as b
import qf_d_config_origin as origin
from qf_d_storage import consumer as c
from qf_d_storage.checkpoint import Checkpoint, MAX_RECORD, decode, plain
from qf_d_scope_forward import promote_head
from qf_d_paged_sampling import CONTROL_FIELD, stage, current_sample
from qf_research_d_io import WindowsFilesystem, d_path, within, utc, BASE_WORKER_SHA256
from qf_research_d_live import LiveResearchDIO, OnDemandStorageOwner
from qf_research_d_forward import ForwardResearchDIO, RoutingCheckpoint
from qf_research_d_owner import read_reference

SELECTOR = 'original_ft2026_8_first_stock_managed_C_evaluated_history_adoption_v4'
FIELD = 'original_first_native_D_adoption_v1'
OPERATION = 'first_native_D_adoption'
TEMP = r'D:\quant-fabric\workers\local-01\temp'
ROOT = TEMP + r'\research-d-io'
BINDING = ROOT + r'\binding.json'
MODULES = ('qf_d_positive_control_writer_actual186_v4.py', 'qf_d_positive_control_config_actual186_v2.py', 'qf_d_first_adopt.py', 'qf_d_positive_control_stage_actual186_v4.py', 'qf_d_ft2026_8_first_stock_evaluated_history.py', 'qf_d_ft2026_8_first_control_writer.py', 'qf_d_claimed_owner_scoped_history_v2.py', 'qf_d_claimed_owner_parent_window_actual186_v2.py', 'qf_d_ft2026_8_parent_control_window_actual186_v2.py', 'qf_d_controlled_parent_participants_v1.py', 'qf_d_ft2026_8_unadopted_preflight_v2.py', 'qf_d_project_readonly_absence_streams_v2.py', 'qf_d_project_native_pages_absence_streams_v2.py', 'qf_d_config_origin.py', 'qf_d_scope_forward.py', 'qf_research_d_forward.py', 'qf_d_forward_maintenance.py', 'qf_d_paged_sampling.py', 'qf_d_native_pages.py', 'WorkerHost.ps1', 'qf_d_ft9_first_native_profile_r1.py', 'resource191/runtime/qf_typed_migration_r2/current.py', 'resource191/runtime/qf_typed_migration_r2/loaded.py', 'resource191/runtime/qf_resource_io_compat_r1.py', 'resource191/RESOURCE_COMPAT_ORIGINAL_PINS.json', 'resource191/TYPED_IMPLEMENTATION_PINS.json')

# Exact constants only: exception text can contain config secrets or native paths.
HELD_CODES = frozenset(('first_maintenance_contract', 'first_intent_identity',
    'first_explicit_source_qualification_required', 'first_actual_source_receipt_required',
    'first_actual_all_writer_exclusion_required', 'first_actual_config_writer_exclusion_required',
    'first_actual_complete_pending_required', 'first_config_memory_disk_or_path_changed',
    'first_config_preimage_changed', 'first_config_CAS_changed_before_D_write',
    'first_config_postimage_changed', 'first_existing_binding_not_ours',
    'first_existing_files_require_original_reconciliation', 'first_initial_intent_conflict',
    'first_native_lineage_required', 'first_explicit_recovery_required',
    'first_pending_requires_explicit_recover', 'first_control_allocation_insufficient',
    'first_native_allocation_unit_required', 'first_runtime_pins_unproven',
    'first_bound_checkpoint_missing_not_reinitializable', 'first_research_writer_active',
    'origin_Host_query_unproven', 'origin_Host_SYSTEM_binding',
    'origin_Host_config_or_source_changed', 'origin_Host_path_changed',
    'origin_chain_native_required', 'origin_chain_api_unproven',
    'origin_chain_process_unavailable', 'origin_chain_identity_changed',
    'origin_chain_shape', 'origin_chain_image', 'origin_chain_creation_order',
    'origin_chain_Host_pid_changed',
    'origin_config_CAS_conflict', 'origin_config_backup_conflict',
    'origin_config_partial_temp_retained', 'origin_config_replace_unknown',
    'origin_config_readback_failed'))


def held_result(error):
    code = error.args[0] if len(error.args) == 1 and type(error.args[0]) is str else None
    return {'status': 'failed', 'summary': 'D_first_adopt_held',
        'details': {'code': code if code in HELD_CODES else 'FIRST_VALIDATION_OR_NATIVE_EVIDENCE_HELD',
            'exception_class': type(error).__name__, 'error_text_exported': False,
            'engine_started': False, 'admission_issued': False, 'automatic_retry': False,
            'unrelated_work_stop_authorized': False}, 'evidence_count': 0}


def receipt(value):
    c.require(type(value) is dict and set(value) == {'reference', 'sha256'}
              and type(value['reference']) is str and 0 < len(value['reference']) <= 256
              and re.fullmatch('[0-9a-f]{64}', str(value['sha256']))
              and value['sha256'] != '0' * 64, 'first_actual_source_receipt_required')


def package(worker, task=None):
    import qf_d_forward_maintenance as forward
    plan, _ = forward.package(worker, task, optional_intent=True)
    root = Path(__file__).resolve().parent
    manifest = b.strict_json(b.read(root / 'worker_release_manifest.json', 256 * 1024))
    members = {x['path']: x for x in manifest['files']}
    for name in MODULES:
        row = members[name]; raw = b.read(root / name, 2 * 1024 * 1024)
        c.require(len(raw) == row['size_bytes'] and origin.digest(raw) == row['sha256'],
                  'first_installed_member_changed')
    return plan, members['WorkerHost.ps1']['sha256']


def validate_intent(intent, plan):
    c.require(type(intent) is dict and len(c.encoded(intent)) <= 65536
              and set(intent) == {'schema', 'qualification_receipt', 'no_prior_native_adoption',
                'expected_config', 'binding', 'extension_sha256', 'control_allocation',
                'historical_usage', 'research_authority_unchanged'}
              and intent['schema'] == 'original_D_first_adoption_intent_v1'
              and intent['no_prior_native_adoption'] is True
              and intent['historical_usage'] == 'UNKNOWN_NOT_ZERO'
              and intent['research_authority_unchanged'] is True,
              'first_explicit_source_qualification_required')
    receipt(intent['qualification_receipt'])
    expected = intent['expected_config']
    c.require(set(expected) == {'path', 'sha256'}
              and re.fullmatch('[0-9a-f]{64}', str(expected['sha256'])), 'first_config_preimage_required')
    origin.safe_project_path(expected['path'])
    allocation = intent['control_allocation']; receipt(allocation['receipt'])
    c.require(set(allocation) == {'bytes', 'receipt'} and type(allocation['bytes']) is int
              and 0 < allocation['bytes'] <= 256 * 1024 * 1024, 'first_control_allocation_required')
    binding = deepcopy(intent['binding'])
    _namespace = binding.pop('D_finite_namespace', None)
    if _namespace is not None:
        from qf_typed_migration_r2 import namespace
        _namespace = namespace.authorization(_namespace)
    c.require(set(binding) == {'scope', 'scope_sha256', 'owner_source_sha256', 'base_worker_sha256',
        'policy_sha256', 'policy_source', 'source', 'adopted_at', 'artifact_root', 'task_root',
        'temp_root', 'evidence_root', 'checkpoint_root', 'runtime'}, 'first_binding_fields_required')
    c.require(binding['scope'] == plan['scope'] and binding['scope_sha256'] == plan['scope_sha256']
              and intent['extension_sha256'] == plan['extension_sha256']
              and binding['owner_source_sha256'] == b.OWNER_SHA
              and binding['base_worker_sha256'] == BASE_WORKER_SHA256
              and binding['policy_sha256'] == b.POLICY_SHA
              and binding['policy_source'] and binding['source']
              and 'forward_scope' not in binding and FIELD not in binding,
              'first_source_scope_or_policy_changed')
    c.instant(binding['adopted_at'])
    if _namespace is None:
        c.require(binding['checkpoint_root'] == ROOT and binding['temp_root'] == TEMP,
                  'first_fixed_control_path_required')
    else:
        binding['D_finite_namespace'] = _namespace
        namespace.binding_layout(binding,_namespace)
        c.require(binding['checkpoint_root'] == _namespace['namespace_root']
                  and binding['temp_root'] == str(PureWindowsPath(_namespace['namespace_root'])/'scratch'),
                  'first_fixed_namespace_control_path_required')
    for key in ('artifact_root', 'task_root', 'temp_root', 'evidence_root', 'checkpoint_root'):
        within(binding[key], plan['scope']['persistent_roots'])
    if binding['runtime'].get('version') == '2026.9':
        import qf_d_ft9_first_native_profile_r1 as ft9
        c.require(ft9.binding_matches(binding['runtime'], b.read,
             "82a006a27308153cfd0372387c0b1e18181784db3b3140a13d0c6a3ff6c4cc00") is True, 'original_source_pinned_FT9_runtime_required')
    else:
        c.require(binding['runtime']['version'] == '2026.8'
                  and {p['path'] for p in binding['runtime']['pins']} == set(b.RUNTIME_ALLOWLIST),
                  'first_original_recovery_runtime_required')
    binding[FIELD] = {'intent_sha256': c.digest(intent), 'extension_sha256': plan['extension_sha256'],
        'historical_usage': 'UNKNOWN_NOT_ZERO', 'original_adopted_at': binding['adopted_at'],
        'control_allocation': deepcopy(allocation)}
    return binding


def lineage(state, binding):
    mark = state.get(FIELD)
    c.require(type(mark) is dict and mark['binding_sha256'] == c.digest(binding)
              and mark['identity'] == binding[FIELD]
              and state['scope_sha256'] == binding['scope_sha256']
              and not state.get('scope_transitions')
              and mark['native_initialization_not_old_head'] is True,
              'first_native_lineage_required')
    return mark


def check_context(context, scope, task, volume_id):
    c.require(type(context) is dict, 'first_context_missing')
    fence = context.get('all_writer_fence'); now = utc()
    c.require(c.fence_covers(fence, scope, now, now)
              and fence.get('writers_closed_or_usn_flushed') is True, 'first_actual_all_writer_exclusion_required')
    receipt(context['exclusion_receipt'])
    c.require(fence['receipt_sha256'] == context['exclusion_receipt']['sha256'],
              'first_exclusion_receipt_changed')
    config = context.get('config_writer_exclusion') or {}
    c.require(config.get('source') and config.get('exclusive') is True
              and config.get('task_id') == task['task_id']
              and config.get('generation') == task['worker_generation']
              and c.instant(config['start']) <= c.instant(now) <= c.instant(config['end']),
              'first_actual_config_writer_exclusion_required')
    receipt(config['receipt'])
    # This is a NEW local consumer, not a claim that the original external index is empty.
    inputs = c.owner_inputs({'scope_sha256': c.scope_identity(scope), 'reservations': {}}, scope,
        at=now, volume_id=volume_id, excluding_task=task['task_id'],
        external_pending=context.get('external_pending'), external_index=context.get('external_index'))
    c.require(inputs['pending']['persistent_growth_bytes'] is not None
              and inputs['pending']['peak_bytes'] is not None and inputs['input_index']['complete'],
              'first_actual_complete_pending_required')
    return inputs


@contextmanager
def guarded(worker, owner, task, context, volume_id):
    with worker._research_d_state_lock:
        with owner.guard(task) as boundary:
            check_context(context, owner.scope, task, volume_id)
            yield boundary
            check_context(context, owner.scope, task, volume_id)


def initial_charge(binding, unit):
    c.require(type(unit) is int and 512 <= unit <= 2 * 1024 * 1024 and unit & (unit - 1) == 0,
              'first_native_allocation_unit_required')
    allocated = lambda n: ((n + unit - 1) // unit) * unit
    charge = 8 * allocated(MAX_RECORD) + 4 * unit
    c.require(charge <= binding[FIELD]['control_allocation']['bytes'], 'first_control_allocation_insufficient')
    return charge


def install_binding(cp, binding, fault=lambda phase: None):
    """Only the durable FIRST intent owns this one stage; final is never overwritten."""
    raw = c.encoded(binding)
    pending_raw = cp.read('pending.json'); pending = decode(pending_raw)
    lineage(pending['proposed_state'], binding)
    c.require(pending['operation'] == OPERATION and pending['before_head'] is None,
              'first_binding_original_intent_required')
    final = cp.path / 'binding.json'
    temporary = cp.path / ('.binding-' + c.digest(binding) + '.stage')
    # POSIX test implementation can stop between atomic link and unlink. This
    # exact owned pair is the only exception to the original single-link rule.
    if final.exists() and temporary.exists() and os.name != 'nt':
        a, z = final.lstat(), temporary.lstat()
        c.require(stat.S_ISREG(a.st_mode) and stat.S_ISREG(z.st_mode)
            and a.st_nlink == z.st_nlink == 2 and os.path.samefile(final, temporary)
            and a.st_size == len(raw), 'first_binding_foreign_publish_pair')
        with final.open('rb') as stream:
            c.require(stream.read(65537) == raw, 'first_binding_published_bytes_changed')
        c.require(cp.read('pending.json') == pending_raw, 'first_binding_intent_changed')
        temporary.unlink(); cp.sync_directory()
    plain(final); plain(temporary)
    if final.exists():
        c.require(cp.read(final.name) == raw and not temporary.exists(), 'first_binding_file_conflict')
        return
    if temporary.exists():
        partial = cp.read(temporary.name)
        c.require(len(partial) <= len(raw) and raw.startswith(partial), 'first_binding_foreign_stage')
        # Same pending intent, path and exact expected prefix; no other original
        # file is truncated. Retried bytes remain within the initial charge.
        if partial != raw:
            with temporary.open('wb') as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    else:
        with temporary.open('xb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    cp.sync_directory(); fault('binding_stage_durable')
    c.require(cp.read(temporary.name) == raw and cp.read('pending.json') == pending_raw,
              'first_binding_stage_or_intent_changed')
    c.require(not final.exists(), 'first_binding_final_CAS')
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
        move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        move.restype = wintypes.BOOL
        c.require(move(str(temporary), str(final), 8), 'first_binding_publish_unknown')
    else:
        os.link(temporary, final); fault('binding_linked')
        temporary.unlink()
    cp.sync_directory(); fault('binding_published')
    c.require(cp.read(final.name) == raw, 'first_binding_final_readback')


def initialize(cp, binding, config_before, config_after, context, unit, fault=lambda phase: None):
    """Pending FIRST; every retained initial byte is covered by one nonrefundable charge.

    Caller already has the real owner guard and sourced control allocation. No
    old state/head is fabricated. A partial intent is retained and cannot replay.
    """
    limit = binding[FIELD]['control_allocation']['bytes']
    charge = initial_charge(binding, unit)
    pending = cp.path / 'pending.json'; head_path = cp.path / 'checkpoint.json'
    if head_path.exists():
        state, _ = cp.load(); lineage(state, binding)
        c.require(not pending.exists(), 'first_pending_requires_explicit_recover')
        return state
    with cp.guard() as boundary:
        if pending.exists():
            raw = cp.read('pending.json'); intent = decode(raw)
            state = intent['proposed_state']; lineage(state, binding)
            c.require(intent['operation'] == OPERATION and intent['before_head'] is None
                      and intent['after'] == {'path': 'state-' + c.digest(state) + '.json',
                                              'sha256': c.digest(state)}
                      and state['sequence'] == 1 and state['reservations'] == {}
                      and state['active_boundary'] is None and state['latest_sample'] is None
                      and state[CONTROL_FIELD]['used_bytes'] == charge
                      and state[FIELD]['expected_config_before_sha256'] == config_before
                      and state[FIELD]['expected_config_after_sha256'] == config_after,
                      'first_initial_intent_conflict')
        else:
            # Only a new or still-empty nominated control directory may start.
            c.require(next(cp.path.iterdir(), None) is None, 'first_existing_files_require_original_reconciliation')
            state = {'schema': 'original_consumer_storage_checkpoint_v1',
                'scope_sha256': binding['scope_sha256'], 'sequence': 1,
                'latest_sample': None, 'active_boundary': None, 'reservations': {},
                'previous_head_sha256': None, 'last_boundary': boundary, 'last_operation': OPERATION,
                FIELD: {'identity': deepcopy(binding[FIELD]), 'binding_sha256': c.digest(binding),
                    'native_initialization_not_old_head': True,
                    'expected_config_before_sha256': config_before,
                    'expected_config_after_sha256': config_after,
                    'external_pending_at_initialization': deepcopy(context['external_pending']),
                    'external_index_at_initialization': deepcopy(context['external_index']),
                    'historical_usage': 'UNKNOWN_NOT_ZERO'},
                CONTROL_FIELD: {'schema': CONTROL_FIELD, 'used_bytes': charge, 'charged_bytes': charge,
                    'allowance_bytes': limit, 'refund': False, 'prior_state': None}}
            ref = {'path': 'state-' + c.digest(state) + '.json', 'sha256': c.digest(state)}
            intent = {'schema': 'storage_checkpoint_intent_v1', 'operation': OPERATION,
                      'before_head': None, 'after': ref, 'boundary': boundary, 'proposed_state': state}
            raw = c.encoded(intent)
            c.require(len(raw) <= MAX_RECORD and len(c.encoded(binding)) <= 65536, 'first_initial_record_bound')
            with pending.open('xb') as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            cp.sync_directory(); fault('first_intent_durable')
        cp.immutable('intent', intent); cp.immutable('state', state)
        fault('first_state_durable')
        install_binding(cp, binding, fault)
        c.require(not head_path.exists() and cp.read('pending.json') == raw, 'first_initial_head_CAS')
        promote_head(cp, intent['after'], fault, 'first')
        c.require(cp.load()[0] == state and cp.read('pending.json') == raw, 'first_initial_readback')
        pending.unlink(); cp.sync_directory()
        return state


class FirstResearchDIO(ForwardResearchDIO):
    """Reuse R4 routing, sampling and lifecycle; no synthetic scope transition."""
    def __init__(self, worker, binding, owner, *, filesystem):
        self._selected_routes = {}
        LiveResearchDIO.__init__(self, worker, binding, c.digest(binding), owner, _filesystem=filesystem)
        state, _ = self.checkpoint.load(); lineage(state, binding)
        c.require(not (self.checkpoint.path / 'pending.json').exists(), 'first_unreconciled_checkpoint')
        self.checkpoint = RoutingCheckpoint(self.checkpoint.path, self.scope, self._guard)
        self.checkpoint.routing = self._routing
        self.forward_intent = {'maintenance_control_allocation_bytes': binding[FIELD]['control_allocation']['bytes']}
        owner.io = self


def config_bytes(disk, binding):
    changed = deepcopy(disk)
    changed['research_d_io_binding_ref'] = {'path': str(PureWindowsPath(binding['checkpoint_root'])/'binding.json') if 'D_finite_namespace' in binding else BINDING, 'sha256': c.digest(binding)}
    changed['research_d_io_required'] = True
    return c.encoded(changed)


def attach(worker, binding, fs):
    from qf_d_forward_maintenance import ForwardStorageOwner
    owner = ForwardStorageOwner(worker, binding, fs)
    io = FirstResearchDIO(worker, binding, owner, filesystem=fs)
    worker.config['research_d_io_required'] = True
    worker._research_d_io = io
    return io


def install_from_node_config(worker, *, _filesystem=None):
    import qf_d_forward_maintenance as previous
    if not hasattr(worker, '_research_d_state_lock'):
        worker._research_d_state_lock = threading.RLock()
    ref = worker.config.get('research_d_io_binding_ref')
    if ref is None:
        return previous.install_from_node_config(worker, _filesystem=_filesystem)
    worker.config['research_d_io_required'] = True
    try:
        binding = read_reference(ref)
        if FIELD not in binding:
            return previous.install_from_node_config(worker, _filesystem=_filesystem)
        plan, _ = package(worker)
        c.require(ref['path'] == BINDING and binding['scope'] == plan['scope']
                  and binding[FIELD]['extension_sha256'] == plan['extension_sha256'], 'first_startup_source_changed')
        fs = _filesystem or WindowsFilesystem()
        return attach(worker, binding, fs)
    except Exception:
        worker._research_d_io = None
        worker.logger.warning('D first-adoption reconciliation required; unrelated tasks continue')
        return None


def run(worker, task):
    # Keep native Host identities live and rechecked through mutation/recovery.
    with ExitStack() as custody:
        return _run(worker, task, custody)


def _run(worker, task, custody):
    params = task['params']; action = params.get('action')
    c.require(type(params.get('D_initial_control_writer')) is str
              and params['D_initial_control_writer']==CONTROL_MODE and action=='adopt',
              'first_native_control_explicit_initial_adopt_required')
    c.require(set(params) <= {'D_first_adopt', 'action', 'intent', 'intent_sha256', 'D_storage_context',
        'D_readonly_bundle_ref', 'D_initial_control_writer', 'read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'}
        and params.get('D_first_adopt') == SELECTOR
        and action in ('metadata', 'parent_diagnostic', 'adopt', 'advance', 'recover', 'rollback')
        and params.get('no_model_call') is True and params.get('live_forbidden') is True
        and params.get('deploy_forbidden') is True
        and params.get('read_only') is (action in ('metadata', 'parent_diagnostic')), 'first_maintenance_contract')
    if action == 'parent_diagnostic':
        c.require(set(params) == {'D_first_adopt', 'action', 'D_readonly_bundle_ref',
            'read_only', 'no_model_call', 'live_forbidden', 'deploy_forbidden'}, 'first_maintenance_contract')
    before = b.original_custody(worker, task)
    plan, host_sha = package(worker, task)
    if action == 'parent_diagnostic':
        report = origin.parent_diagnostic(worker)
        c.require(before == b.original_custody(worker, task), 'first_original_custody_changed')
        response = {'status': 'success', 'summary': 'Worker_parent_diagnostic_only',
            'details': {'report': {'Host_parent_diagnostic': report, 'original_claim': before,
                'package_reference_sha256': c.digest(params['D_readonly_bundle_ref']),
                'Host_binding': {'qualification': 'UNKNOWN_NOT_AN_ADOPTION_PRECONDITION_PASS'}},
                'diagnostic_only_not_qualification': True, 'engine_started': False,
                'admission_issued': False, 'FT_active_PATH_default_changed': False,
                'cost_implementation_changed': False, 'new_ledger': False}, 'evidence_count': 0}
        c.require(b.result_fits_submission(worker, task, response), 'first_result_bound')
        return response
    raw, disk, metadata = origin.config_snapshot(worker)
    try:
        host_chain = custody.enter_context(origin.HostProcessChain())
        host = origin.host_metadata(worker, host_chain)
        origin.verify_host(host, str(worker.config_path), host_sha)
        host['qualification'] = 'CURRENT_PARENT_AND_SCHEDULED_CONFIG_MATCH'
    except Exception as error:
        if action != 'metadata':
            raise
        host = origin.host_failure(error)
    fs = WindowsFilesystem()
    root = fs.check(d_path(ROOT))
    if action == 'metadata':
        reports = [origin.referenced_metadata(v.get('research_d_io_binding_ref')) for v in (worker.config, disk)]
        try:
            from qf_d_native_pages import NativePages
            native_head = NativePages(TEMP).head()
            unit = native_head['volume']['allocation_unit_bytes']
            bound = initial_charge({FIELD: {'control_allocation': {'bytes': 256 * 1024 * 1024}}}, unit)
            control = {'native_journal_head': native_head, 'initial_required_bound_bytes': bound,
                'allocation_unit_source': 'actual_native_NTFS_volume', 'reservation_issued': False}
        except Exception as error:
            control = {'status': 'UNKNOWN_NATIVE_CONTROL_BOUND',
                'exception_class': type(error).__name__, 'reservation_issued': False}
        result = {'metadata': metadata, 'Host_binding': host, 'known_references': reports,
                  'original_recovery_runtime': b.bounded_runtime_observation(list(b.RUNTIME_ALLOWLIST), TEMP),
                  'control_growth_observation': control,
                  'external_pending_source': 'original_task_resource_context_NOT_PID_or_idle',
                  'external_pending_and_all_writer_exclusion': 'REQUIRE_ORIGINAL_OWNER_RECEIPTS_NOT_GENERATED_BY_METADATA',
                  'proposed_control_root': ROOT, 'proposed_control_root_exists': root.exists(),
                  'known_head_exists': (root / 'checkpoint.json').is_file(),
                  'known_pending_exists': (root / 'pending.json').exists(),
                  'disk_wide_absence_proven': False}
    else:
        c.require(getattr(getattr(worker, '_research_d_io', None), 'active', None) is None,
                  'first_research_writer_active')
        intent = params['intent']; c.require(c.digest(intent) == params['intent_sha256'], 'first_intent_identity')
        binding = validate_intent(intent, plan)
        expected = intent['expected_config']; context = deepcopy(params['D_storage_context'])
        ref = {'path': BINDING, 'sha256': c.digest(binding)}
        disk_ref = disk.get('research_d_io_binding_ref')
        memory_ref = worker.config.get('research_d_io_binding_ref')
        recovering_memory = (action == 'recover' and disk_ref == ref
            and disk.get('research_d_io_required') is True and memory_ref in (None, ref))
        rollback_replay = (action == 'rollback' and disk_ref is None
            and disk.get('research_d_io_required') is True and memory_ref in (None, ref))
        c.require((metadata['binding_keys_equal'] or recovering_memory or rollback_replay)
                  and PureWindowsPath(expected['path']) == PureWindowsPath(str(worker.config_path))
                  and PureWindowsPath(context['config_writer_exclusion']['config_path']) == PureWindowsPath(expected['path']),
                  'first_config_memory_disk_or_path_changed')
        c.require(disk.get('research_d_io_binding_ref') in (None, ref), 'first_existing_binding_not_ours')
        c.require(origin.digest(raw) == expected['sha256'] or disk_ref == ref or rollback_replay,
                  'first_config_preimage_changed')
        from qf_d_native_pages import NativePages
        native = NativePages(TEMP); volume = native.head()['volume']
        owner = OnDemandStorageOwner(worker, binding, fs)
        c.require(owner.verify_runtime(binding['runtime']), 'first_runtime_pins_unproven')
        if not hasattr(worker, '_research_d_state_lock'):
            worker._research_d_state_lock = threading.RLock()
        @contextmanager
        def guard():
            with guarded(worker, owner, task, context, volume['volume_id']) as held:
                host_chain.recheck()
                evaluated_history.check()
                yield held
                host_chain.recheck()
                evaluated_history.check()
        # Same original owner, authenticated claim and validated binding. The
        # managed callback window is installed before any D root/config/CP
        # write; it supplements the original guarded source context.
        managed = enter_claimed_owner_window(worker, task, binding, owner, custody)
        parent_C = enter_original_C_controls(worker, custody)
        evaluated_history = EvaluatedHistory(worker, task, managed, context)
        first_stock = None
        if action == 'adopt':
            # Read-only all11 acquisition may take75s. Capture the one5s
            # authenticated history reply only after that acquisition, before
            # entering the complete original mutation guard. No D write occurs
            # under this narrower read guard.
            with worker._research_d_state_lock:
                with owner.guard(task):
                    host_chain.recheck()
                    first_stock = first_stock_before_control_write(worker, task, binding, context,
                        volume, evaluated_history=evaluated_history)
                    host_chain.recheck()
        else:
            evaluated_history.capture()
        with guard():
            c.require(origin.digest(b.read(Path(worker.config_path), origin.MAX_CONFIG)) == origin.digest(raw),
                      'first_config_CAS_changed_before_D_write')
            c.require(fs.check(d_path(TEMP)).is_dir(), 'first_existing_D_temp_required')
            initial_charge(binding, volume['allocation_unit_bytes'])
            # One nominated child only. An occupied root is never swept or cleared.
            if not root.exists():
                c.require(action == 'adopt', 'first_missing_control_root_not_recovery')
                c.require(disk.get('research_d_io_binding_ref') is None,
                          'first_bound_checkpoint_missing_not_reinitializable')
                root.mkdir()
            cp = Checkpoint(root, plan['scope'], guard)
            changed = config_bytes(disk, binding)
            c.require(not (root/'checkpoint.json').exists() and not (root/'pending.json').exists(),
                      'first_native_control_existing_originals_require_reconciliation')
            import qf_d_ft2026_8_first_control_writer_v3 as writer
            import qf_d_ft2026_8_first_control_config as config_writer
            c.require(origin.digest(b.read(Path(writer.__file__),128*1024))==CONTROL_WRITER_SHA
                      and origin.digest(b.read(Path(config_writer.__file__),128*1024))==CONFIG_WRITER_SHA,
                      'first_native_control_writer_source_changed')
            phase=writer.Phase(cp,managed,parent_C,host_chain,evaluated_history,binding,context,
                expected['sha256'],origin.digest(changed),volume['allocation_unit_bytes'])
            stages=writer.write_initial_stages(phase)
            publication=writer.publish_initial_stages(phase)
            cleanup=writer.cleanup_initial_pending(phase)
            config_phase=config_writer.ConfigPhase(phase,disk,changed)
            configured=config_writer.replace_config(config_phase)
            # This version binds config only after the original initial CP was
            # published and its exact marker disposed. No unchecked old CP
            # initialize/promote/unlink or paged-stage writes occur here.
            io=attach(worker,binding,fs)
            worker.config['research_d_io_binding_ref']=ref
            response={'status':'success','summary':'D_initial_control_native_config_adopted',
                'details':{'native_DATA_stages':stages,'create_only_publication':publication,
                    'exact_pending_cleanup':cleanup,'original_C_config_replace':configured,
                    'first_stock_before_control_write':first_stock,
                    'pending_retained':False,'config_adopted':True,'research_IO_attached':True,
                    'research_admission_issued':False,'engine_started':False,'execution_eligible':False,
                    'refund':False,'automatic_retry':False,
                    'next_step':'ACTUAL_FRESH_RESEARCH_RESOURCE_AND_WRITER_WINDOW_REQUIRED'},'evidence_count':0}
            c.require(b.result_fits_submission(worker,task,response),'first_result_bound')
            config_phase.check();config_phase.clock()
            return response
    if action not in ('metadata', 'parent_diagnostic'):
        result['managed_parent_callbacks'] = managed.observation()
        result['managed_parent_C_controls'] = parent_C.observation()
        result['evaluated_maintenance_history'] = evaluated_history.check()
    c.require(before == b.original_custody(worker, task), 'first_original_custody_changed')
    response = {'status': 'success', 'summary': 'D_first_adopt_' + action, 'details': {'report': result,
        'engine_started': False, 'admission_issued': False, 'FT_active_PATH_default_changed': False,
        'cost_implementation_changed': False, 'new_ledger': False}, 'evidence_count': 0}
    c.require(b.result_fits_submission(worker, task, response), 'first_result_bound')
    if action not in ('metadata', 'parent_diagnostic'):
        evaluated_history.check()
    return response


# This new source adds a sufficient stock route for INITIAL CONTROL WRITES.
# It does not authorize a research task or replace the original exclusion,
# current external owner inputs, Host/config custody, or pending-first state.
READONLY_SHA = '0b1d7f4a2c93127ef09036dbcd248e8dc90b1a1bdd9e4c39be6c9fe54f5047ca'
NATIVE_ABSENCE_SHA = 'd50339d9d2972c1e8bdad0219ff6e6763a883dbcd1da6c090b87348db42fe654'
PREFLIGHT_SHA = '52af40649f9aa262e7bf25807aad9b86e5fbec9f077ef3675de610b78f14a2ec'


def first_stock_before_control_write(worker, task, binding, context, volume, *, evaluated_history):
    """Called inside the actual original native Host/owner exclusion guard.

    Current stock upper bounds current net growth because the unknown true
    baseline is nonnegative; it is never recorded as an observed zero. All old
    allocated objects are counted. Complete disjoint external P/index must
    still come from the original owner source. No context is fabricated here.
    """
    import time
    import qf_d_project_readonly_absence_streams_v2 as readonly
    import qf_d_ft2026_8_unadopted_preflight_v2 as preflight
    saved_task = deepcopy(task)
    identity=(worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)
    initial_utc=datetime.now(timezone.utc)
    module_source=preflight.module_source
    from qf_d_project_native_pages_absence_streams_v2 import NativePages
    scope=binding['scope']
    c.require(binding['scope_sha256']==c.scope_identity(scope) and len(scope['persistent_roots'])==11,
              'first_stock_original_all11_scope_required')
    module_source(preflight,PREFLIGHT_SHA)
    initial=preflight.custody(worker,saved_task)
    own_source=origin.digest(b.read(Path(__file__),128*1024))
    original_config=origin.digest(b.read(Path(worker.config_path),origin.MAX_CONFIG))
    expected=saved_task['params']['intent']['expected_config']['sha256']
    c.require(original_config==expected,'first_config_CAS_changed_before_D_write')
    check_read_context(context,scope,saved_task,volume['volume_id'])
    module_source(readonly,READONLY_SHA);module_source(readonly.actual_pages,NATIVE_ABSENCE_SHA)
    native=NativePages(TEMP);deadline=time.monotonic()+readonly.paged.MAX_SECONDS;pages=None
    for _ in range(readonly.paged.MAX_PAGES):
        pages=readonly.advance(pages,scope,native,deadline=deadline)
        if pages['sample']['status']=='COMPLETE':break
    sample=pages['sample'];stock=sample.get('allocated_upper_bound_bytes')
    c.require(sample['status']=='COMPLETE' and sample['root_count']==11 and
              sample['USN_covers_completed_page_interval'] is True and
              sample['directory_DATA_stream_upper_bound_qualified'] is True and
              type(stock) is int and stock>=0,'first_stock_complete_native_upper_required')
    actual=sample['volume']
    c.require(actual['volume_id']==volume['volume_id'] and actual['capacity_bytes']==volume['capacity_bytes']
              and actual['allocation_unit_bytes']==volume['allocation_unit_bytes'],
              'first_stock_actual_volume_changed')
    evaluated_history.capture()
    # check_context is the unchanged source guard for original current P/index
    # and receipt-bound writer exclusion. It does not infer P from PID/idle.
    inputs=check_context(context,scope,saved_task,volume['volume_id'])
    c.require(c.fence_covers(context['all_writer_fence'],scope,sample['started_at'],sample['observed_at']),
              'first_stock_interval_not_original_fenced')
    persistent=inputs['pending']['persistent_growth_bytes'];peak=inputs['pending']['peak_bytes']
    control=initial_charge(binding,volume['allocation_unit_bytes'])
    projected=stock+persistent+control
    free=min(actual['free_bytes'],volume['free_bytes']);capacity=volume['capacity_bytes']
    reserve=max(10_000_000_000,(capacity+9)//10,20*1024**3,2*(peak+control))
    c.require(projected<=2_000_000_000,'first_stock_sufficient_upper_unavailable_not_day_violation')
    c.require(free-peak-control>=reserve,'first_stock_original_and_Owner_headroom')
    result={'schema':'original_first_stock_control_adoption_budget_v1','scope_sha256':binding['scope_sha256'],
        'current_all11_stock_upper_bytes':stock,'original_current_pending_growth_bytes':persistent,
        'original_current_shared_D_pending_peak_bytes':peak,'initial_control_bound_bytes':control,
        'projected_current_day_net_upper_bytes':projected,'required_D_reserve_bytes':reserve,
        'sample_started_at':sample['started_at'],'sample_observed_at':sample['observed_at'],
        'baseline_measured_bytes':None,'historical_usage':'UNKNOWN_NOT_ZERO',
        'derivation':'A_now-B06<=A_now; add actual current external P and initial precharged control bound',
        'control_writes_only':True,'research_admission_issued':False,'execution_eligible':False,'refund':False}
    # All fallible result construction/native/config/source reads precede the
    # final actual original custody and pure clock. Nothing is backdated.
    c.encoded(result)
    c.require(origin.digest(b.read(Path(worker.config_path),origin.MAX_CONFIG))==original_config,
              'first_config_CAS_changed_before_D_write')
    module_source(readonly,READONLY_SHA);module_source(readonly.actual_pages,NATIVE_ABSENCE_SHA)
    module_source(preflight,PREFLIGHT_SHA)
    final=preflight.custody(worker,saved_task)
    c.require(all(final[k]==initial[k] for k in ('task_id','claim_id','worker_generation')) and
              c.instant(final['lease_expires_at'])>=c.instant(initial['lease_expires_at']),
              'first_original_custody_changed')
    evaluated_history.check()
    c.require(origin.digest(b.read(Path(__file__),128*1024))==own_source,
              'first_stock_actual_source_changed')
    c.require((worker._runtime_instance_id,worker._runtime_source_hash,worker.node_id)==identity,
              'first_stock_actual_worker_changed')
    now=datetime.now(timezone.utc)
    evaluated_history.final_clock(now)
    c.require(initial_utc<=now and c.instant(sample['observed_at'])<=now and time.monotonic()<deadline,
              'first_stock_native_clock_or_deadline')
    c.require(c.instant(final['lease_expires_at'])>now,'first_stock_actual_lease_expired')
    c.require(c.fence_covers(context['all_writer_fence'],scope,now.isoformat(),now.isoformat()),
              'first_stock_original_project_window_expired')
    config_window=context['config_writer_exclusion']
    c.require(c.instant(config_window['start'])<=now<=c.instant(config_window['end']),
              'first_stock_original_config_window_expired')
    c.require(c.v2.business_window(now.isoformat(),binding['adopted_at'])['start']==
              c.v2.business_window(initial_utc.isoformat(),binding['adopted_at'])['start'],
              'first_stock_crossed_business_boundary')
    return result


CLAIMED_PARENT_WINDOW_SHA = '1e0c5ec943279d63c5ff001164c806289390dd1e44d78dcdbf7acfb8d2e67f75'


def enter_claimed_owner_window(worker, task, binding, actual_owner, custody):
    """Pause only the four source-qualified callbacks; never mint D authority."""
    import qf_d_claimed_owner_parent_window_v1 as claimed
    raw = b.read(Path(claimed.__file__), 128 * 1024)
    c.require(origin.digest(raw) == CLAIMED_PARENT_WINDOW_SHA,
              'first_claimed_parent_window_source_changed')
    # Constructor/guard authenticate the actual OnDemandStorageOwner and its
    # original active-state lease. No admitted IO, empty queue or fence is made.
    return custody.enter_context(claimed.Window(worker, task, binding, actual_owner))


PARENT_C_WINDOW_SHA = '27c035e51af39ae59f2d181715a91ac90b3bafd696d26dafe8f1cc2fc1b71bfa'


def enter_original_C_controls(worker, custody):
    """Hold the original parent C sinks; this does not exclude D writers.

    The caller has already authenticated its actual OnDemand owner and claimed
    callback window. No admitted IO, pending value or D authority is created.
    ExitStack closes these C handles before the outer custody window checks
    the original lease again.
    """
    import qf_d_ft2026_8_parent_control_window as parent_C
    raw = b.read(Path(parent_C.__file__), 128 * 1024)
    c.require(origin.digest(raw) == PARENT_C_WINDOW_SHA,
              'first_parent_C_control_source_changed')
    return custody.enter_context(parent_C.Window(worker))


CLAIMED_HISTORY_SHA = '565118a0dd54826e99d0d65a2ddfa53c1a835cb12e13db75746a0c3373afab6d'


def check_read_context(context, scope, task, volume_id):
    """Original exclusion/P checks for a strictly read-only acquisition.

    Only evaluated replay completeness is deferred. The exact complete original
    check_context is still mandatory before every mutation, and the authenticated
    history capture is performed after native pages so its5s age is not renewed.
    """
    c.require(type(context) is dict, 'first_context_missing')
    fence = context.get('all_writer_fence'); now = utc()
    c.require(c.fence_covers(fence, scope, now, now)
              and fence.get('writers_closed_or_usn_flushed') is True, 'first_actual_all_writer_exclusion_required')
    receipt(context['exclusion_receipt'])
    c.require(fence['receipt_sha256'] == context['exclusion_receipt']['sha256'],
              'first_exclusion_receipt_changed')
    config = context.get('config_writer_exclusion') or {}
    c.require(config.get('source') and config.get('exclusive') is True
              and config.get('task_id') == task['task_id']
              and config.get('generation') == task['worker_generation']
              and c.instant(config['start']) <= c.instant(now) <= c.instant(config['end']),
              'first_actual_config_writer_exclusion_required')
    receipt(config['receipt'])
    inputs = c.owner_inputs({'scope_sha256': c.scope_identity(scope), 'reservations': {}}, scope,
        at=now, volume_id=volume_id, excluding_task=task['task_id'],
        external_pending=context.get('external_pending'), external_index=None)
    c.require(inputs['pending']['persistent_growth_bytes'] is not None
              and inputs['pending']['peak_bytes'] is not None,
              'first_actual_complete_pending_required')
    return inputs


class EvaluatedHistory:
    """Actual sealed original receipt; a local context copy, never task mutation."""
    def __init__(self, worker, task, window, local_context):
        self.worker, self.task, self.window = worker, deepcopy(task), window
        self.context = local_context
        self.receipt = None
        self.started = False
        self.first_error = None

    def source(self):
        import qf_d_claimed_owner_scoped_history_v2 as actual
        c.require(origin.digest(b.read(Path(actual.__file__),128*1024)) == CLAIMED_HISTORY_SHA,
                  'first_claimed_evaluated_history_source_changed')
        return actual

    def capture(self):
        if self.first_error is not None:
            raise self.first_error
        c.require(not self.started, 'first_evaluated_history_no_retry_or_refresh')
        self.started = True
        try:
            actual = self.source()
            self.receipt = actual.collect(self.worker, self.task, self.window)
            c.require(type(self.receipt) is actual.Receipt and self.receipt.seal is actual.SEAL,
                      'first_actual_evaluated_history_receipt_required')
            self.context['external_index'] = self.receipt.index_for(self.task)
            return self.check()
        except BaseException as error:
            self.first_error = error
            raise

    def check(self):
        if self.first_error is not None:
            raise self.first_error
        try:
            actual = self.source()
            c.require(self.started and type(self.receipt) is actual.Receipt
                      and self.receipt.seal is actual.SEAL
                      and self.receipt.worker is self.worker and self.receipt.window is self.window,
                      'first_actual_evaluated_history_receipt_required')
            expected = self.receipt.index_for(self.task)
            c.require(self.context.get('external_index') == expected,
                      'first_actual_evaluated_history_index_changed')
            # Return the actual producer's bounded observation. No new complete
            # whole-domain index, pending quantity, D fence or IO is produced.
            value = self.receipt.check()
            self.last_observation = deepcopy(value)
            return value
        except BaseException as error:
            self.first_error = error
            raise

    def final_clock(self, now):
        """Pure final age/lease decision after the enclosing source/native reads."""
        import time
        c.require(self.first_error is None and self.receipt is not None
                  and type(getattr(self, 'last_observation', None)) is dict,
                  'first_actual_evaluated_history_receipt_required')
        checked = c.instant(self.last_observation['checked_at'])
        c.require(self.receipt.started <= now and 0 <= (now-checked).total_seconds() <= 5
                  and 0 <= time.monotonic()-self.receipt.tick <= 10
                  and now < c.instant(self.receipt.task['lease_expires_at']),
                  'first_evaluated_history_terminal_clock_age_or_lease')


CONTROL_MODE='original_source_bound_native_initial_control_config_streams_v3'
CONTROL_WRITER_SHA='c8e194a97b8f20856468bf98cc3214de479925d7adca04070cff672e906684cc'
CONFIG_WRITER_SHA='eede82daef12c75a5c03341079818b6b96b0bd3c780527c76ef55a0cb52f6ad0'
# Reuse the exact reviewed class/seal required by the new physical adapter.
# The copy's class source is not substituted as runtime receipt authority.
import qf_d_ft2026_8_first_stock_evaluated_history as reviewed_history
EvaluatedHistory=reviewed_history.EvaluatedHistory
