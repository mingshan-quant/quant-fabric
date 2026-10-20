"""R19 single-task namespace accounting over the original IO and checkpoint.

This is not an issuer or a sampler for the old eleven-root project. A real
signed task, a matching operator binding and the original claim/Job/ACK remain
mandatory. Only the new namespace is observed; old usage remains unknown.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import PureWindowsPath
import time
import sys
from qf_d_storage import consumer as c

FIELD = 'D_finite_namespace'
AUTH_SCHEMA = 'r19_finite_namespace_task_authorization_v1'
RESOURCE_SCHEMA = 'worker_deterministic_resources_v6_finite_namespace'
MARK = 'r19_finite_namespace_original_CP_v1'
PROJECT = 'CODEX-QUANT-ROOT-ASCENT-20260909'
PARENT = 'D:\\quant-fabric\\workers\\local-01\\temp'
GROWTH = 128 * 1024**2
PERSISTENT = 256 * 1024**2
TEMP = 512 * 1024**2
RAM = 1024**3
LEGACY_MIN = 1280 * 1024**2
OWNER_R19_SHA = '1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4'
MAX_DIRS = 48
MAX_OBJECTS = 4096
MAX_INDEX = 8 * 1024**2
MAX_SECONDS = 30
AUTH_KEYS = frozenset(('schema', 'node_id', 'task_id', 'namespace_id', 'namespace_root',
    'owner_source_sha256', 'Main_decision_sha256', 'persistent_limit_bytes',
    'research_output_limit_bytes', 'temp_peak_limit_bytes', 'compute_seconds', 'ram_peak_bytes', 'api_calls',
    'legacy_obligation_status', 'legacy_numeric_reserved_bytes_min'))

def need(value, reason):
    c.require(value, 'finite_namespace:' + reason)

def selected(io):
    return type(getattr(io, 'binding', None)) is dict and FIELD in io.binding

def hash_value(value):
    return type(value) is str and len(value) == 64 and all(x in '0123456789abcdef' for x in value) and value != '0' * 64

def authorization(value):
    need(type(value) is dict and set(value) == AUTH_KEYS, 'AUTH_FIELDS')
    need(value['schema'] == AUTH_SCHEMA and value['node_id'] == 'local-01', 'AUTH_IDENTITY')
    need(type(value['task_id']) is str and 0 < len(value['task_id']) <= 160, 'AUTH_TASK')
    need(hash_value(value['owner_source_sha256']) and hash_value(value['Main_decision_sha256']), 'AUTH_SOURCE_REFS')
    need(value['owner_source_sha256'] == OWNER_R19_SHA, 'OWNER_R19_SOURCE_CHANGED')
    identifier = c.digest({key: value[key] for key in ('Main_decision_sha256', 'node_id', 'task_id')})
    root = str(PureWindowsPath(PARENT) / ('r19-namespace-' + identifier))
    need(value['namespace_id'] == identifier and value['namespace_root'] == root, 'AUTH_NAMESPACE_FIXED')
    for key, expected in (('persistent_limit_bytes', PERSISTENT), ('research_output_limit_bytes', GROWTH), ('temp_peak_limit_bytes', TEMP),
                          ('compute_seconds', 1800), ('ram_peak_bytes', RAM), ('api_calls', 0),
                          ('legacy_numeric_reserved_bytes_min', LEGACY_MIN)):
        need(type(value[key]) is int and value[key] == expected, 'AUTH_FINITE_LIMITS')
    need(value['legacy_obligation_status'] == 'UNKNOWN_RETAINED', 'AUTH_OLD_UNKNOWN_RETAINED')
    return deepcopy(value)

def binding_layout(binding, value):
    root = value['namespace_root']
    expected = {'checkpoint_root': root, 'artifact_root': str(PureWindowsPath(root)/'artifacts'),
                'task_root': str(PureWindowsPath(root)/'tasks'), 'temp_root': str(PureWindowsPath(root)/'scratch'),
                'evidence_root': str(PureWindowsPath(root)/'evidence')}
    need(all(binding.get(k) == v for k, v in expected.items()), 'WRITABLE_LAYOUT_CHANGED')
    need(all(PureWindowsPath(PARENT) in PureWindowsPath(r).parents for r in expected.values()), 'PARENT_SCOPE_CHANGED')
    return expected

def policy(io, task=None):
    from . import loaded
    loaded.module(sys.modules[__name__])
    need(selected(io), 'OPERATOR_BINDING_REQUIRED')
    value = authorization(io.binding[FIELD])
    need(io.worker.node_id == value['node_id'], 'NODE_CHANGED')
    if task is not None:
        need(task.get('task_id') == value['task_id'] and
             task.get('worker_generation') == io.worker._runtime_instance_id and
             task.get('params', {}).get(FIELD) == value, 'SIGNED_TASK_BINDING_CHANGED')
    binding_layout(io.binding, value)
    return value

def scope(value):
    value = authorization(value)
    return {'project_id': PROJECT, 'persistent_roots': [value['namespace_root']],
            'source': 'R19_finite_namespace:' + value['Main_decision_sha256']}

def native_headroom(native, *, legacy_peak=1342177280, extra_peak=536870912, ram=1073741824):
    keys = ('ram_total_bytes', 'ram_available_bytes', 'd_free_bytes', 'd_capacity_bytes')
    need(type(native) is dict and all(type(native.get(k)) is int and native[k] >= 0 for k in keys)
         and native['ram_total_bytes'] > 0 and native['d_free_bytes'] <= native['d_capacity_bytes'],
         'ACTUAL_NATIVE_RESOURCE_REQUIRED')
    need(type(legacy_peak) is int and legacy_peak >= LEGACY_MIN and type(extra_peak) is int
         and 0 <= extra_peak <= TEMP, 'LEGACY_PEAK_UNKNOWN_OR_LIMIT')
    need(native['ram_available_bytes'] - ram >= (native['ram_total_bytes'] + 3) // 4, 'RAM_25_PERCENT')
    peak = legacy_peak + extra_peak
    reserve = max(20 * 1024**3, 2 * peak, (native['d_capacity_bytes'] + 9) // 10)
    need(native['d_free_bytes'] - peak >= reserve, 'PHYSICAL_HEADROOM')
    return peak

def _snapshot(value):
    """Actual original Native primitives; no task-supplied sampler or backend."""
    import qf_d_project_native_pages_diagnostic_v7 as actual
    import qf_d_project_readonly_diagnostic_v7 as readonly
    import qf_d_paged_sampling as paged
    import qf_d_readonly_alias_inventory_v1 as alias
    import qf_d_resource_producer as resources
    from .native_source import qualify
    from . import loaded
    loaded.module(sys.modules[__name__])
    qualify()
    authorization(value)
    namespace = scope(value)
    started = datetime.now(timezone.utc).isoformat()
    deadline = time.monotonic() + MAX_SECONDS
    latest_resources = None
    def call(name, **args):
        nonlocal latest_resources
        need(time.monotonic() < deadline, 'NATIVE_NAMESPACE_DEADLINE')
        latest_resources = resources.native_memory_and_D()
        native_headroom(latest_resources)
        backend = actual.Native()
        answer = getattr(backend, name)(**args)
        need(time.monotonic() < min(deadline, backend.end), 'NATIVE_CALL_DEADLINE')
        return answer
    class ReadOnlyNative:
        def head(self): return call('head')
        def changes(self, before, target): return call('changes', before=before, target=target)
        def directory(self, path): return call('directory', path=path)
        def verify_roots(self, given, nodes): return call('verify_roots', scope=given, nodes=nodes)
    native = ReadOnlyNative()
    before = native.head()
    queue = list(namespace['persistent_roots'])
    nodes = {}
    while queue:
        need(time.monotonic() < deadline and len(nodes) < MAX_DIRS, 'NAMESPACE_DIRECTORY_BOUND')
        path = queue.pop(0)
        page = native.directory(path)
        paged.page_validate(page, path, namespace, None)
        need(type(page.get('allocated_upper_bound_bytes')) is int and
             page['allocated_upper_bound_bytes'] >= page['allocated_bytes'], 'NAMESPACE_NATIVE_UPPER')
        nodes[path] = page
        queue.extend(p for p in page['children'] if p not in nodes and p not in queue)
        need(len(nodes) + len(queue) <= MAX_DIRS and
             sum(len(p['stock_records']) for p in nodes.values()) <= MAX_OBJECTS and
             sum(len(c.encoded(p)) for p in nodes.values()) <= MAX_INDEX, 'NAMESPACE_INDEX_BOUND')
    target = native.head()
    readonly.journal_to(native, before, target, nodes, queue, namespace, deadline=deadline)
    need(not queue and native.verify_roots(namespace, nodes) is True, 'NAMESPACE_CONCURRENT_CHANGE')
    final = native.head()
    readonly.journal_to(native, target, final, nodes, queue, namespace, deadline=deadline)
    need(not queue and final['volume']['volume_id'] == before['volume']['volume_id'], 'NAMESPACE_USN_CHANGED')
    inventory = alias.summarize([record for page in nodes.values() for record in page['stock_records']])
    lower = inventory['allocated_lower_bound_bytes']
    upper = inventory['allocated_namespace_upper_bound_bytes'] + sum(
        p.get('directory_stream_allocation_upper_bound_bytes', 0) for p in nodes.values())
    root = nodes[value['namespace_root']]
    if root.get('absent'):
        need(root.get('absence_verified_by_parent_enumeration') is True and
             root.get('absence_upper_from_original_parent_enumeration') is True and
             lower == upper == 0, 'NAMESPACE_ABSENCE_NOT_PROVEN')
    qualify()
    need(time.monotonic() < deadline, 'NAMESPACE_TERMINAL_DEADLINE')
    result = {'schema': 'r19_finite_namespace_native_observation_v1',
        'namespace_scope_sha256': c.scope_identity(namespace), 'authorization_sha256': c.digest(value),
        'started_at': started, 'observed_at': datetime.now(timezone.utc).isoformat(),
        'namespace_root_count': 1, 'namespace_complete': True,
        'native_ntfs_usn_qualified': True, 'allocated_lower_bytes': lower,
        'allocated_upper_bytes': upper, 'volume': deepcopy(final['volume']),
        'initial_absence_proven': root.get('absent') is True,
        'source_pages_sha256': c.digest(nodes), 'old_full_scope_measurement': 'UNKNOWN_RETAINED'}
    result['actual_native_resources'] = {k: latest_resources[k] for k in
        ('ram_total_bytes', 'ram_available_bytes', 'd_free_bytes', 'd_capacity_bytes')}
    result['actual_allocation_unit_bytes'] = final['volume']['allocation_unit_bytes']
    result['process_tree_peak_commit_bytes'] = None
    result['process_tree_peak_commit_status'] = 'NOT_MEASURED'
    result['sample_sha256'] = c.digest(result)
    return result

def capture(worker, io):
    value = policy(io)
    need(worker is io.worker and worker._research_d_io is io, 'ACTUAL_IO_REQUIRED')
    sample = _snapshot(value)
    need(sample['allocated_upper_bytes'] <= PERSISTENT, 'PERSISTENT_OVERSHOOT_NO_REFUND')
    return {'schema': 'r19_finite_namespace_usage_v1', 'parent_scope_sha256': io.scope_hash,
        'namespace_scope_sha256': sample['namespace_scope_sha256'],
        'authorization_sha256': c.digest(value), 'observed_at': sample['observed_at'],
        'business_day': __import__('qf_d_day_charge').day(c.instant(sample['observed_at'])),
        'current_stock_lower_bytes': sample['allocated_lower_bytes'],
        'current_stock_upper_bytes': sample['allocated_upper_bytes'], 'volume': sample['volume'],
        'source_sample_sha256': sample['sample_sha256'], 'native_observation': sample,
        'old_full_scope_measurement': 'UNKNOWN_RETAINED', 'old_charge_released': False}

def interval(before, after, parent_scope, business_day, reserved):
    from . import loaded
    loaded.module(sys.modules[__name__])
    need(before.get('schema') == after.get('schema') == 'r19_finite_namespace_usage_v1', 'INTERVAL_SCHEMA')
    need(before['parent_scope_sha256'] == after['parent_scope_sha256'] == parent_scope and
         before['namespace_scope_sha256'] == after['namespace_scope_sha256'] and
         before['authorization_sha256'] == after['authorization_sha256'] and
         before['business_day'] == after['business_day'] == business_day and
         before['volume']['volume_id'] == after['volume']['volume_id'], 'INTERVAL_IDENTITY_CHANGED')
    need(c.instant(before['observed_at']) <= c.instant(after['observed_at']), 'INTERVAL_CLOCK')
    need(type(reserved) is int and 0 < reserved <= GROWTH, 'INTERVAL_RESERVATION')
    low, high = before['current_stock_lower_bytes'], after['current_stock_upper_bytes']
    need(type(low) is int and type(high) is int and 0 <= low <= PERSISTENT and 0 <= high <= PERSISTENT,
         'INTERVAL_MEASUREMENT')
    growth = max(0, high - low)
    need(growth <= reserved, 'INTERVAL_OVERSHOOT_NO_REFUND')
    return {'schema': 'r19_finite_namespace_interval_receipt_v1', 'parent_scope_sha256': parent_scope,
        'namespace_scope_sha256': before['namespace_scope_sha256'], 'business_day': business_day,
        'interval_growth_upper_bytes': growth, 'reserved_growth_bytes': reserved,
        'old_full_scope_measurement': 'UNKNOWN_RETAINED', 'old_charge_released': False,
        'refund': False, 'automatic_retry': False, 'new_execution_permission': False}

def lineage(io, state, head):
    value = policy(io)
    need(head is not None and state.get('scope_sha256') == io.scope_hash, 'ACTUAL_CHECKPOINT_REQUIRED')
    first = state.get('original_first_native_D_adoption_v1') or {}
    need(first.get('identity', {}).get('historical_usage') == 'UNKNOWN_NOT_ZERO' and
         first.get('binding_sha256') == c.digest(io.binding) and
         first.get('native_initialization_not_old_head') is True, 'ORIGINAL_INITIALIZATION_LINEAGE')
    charge = state.get('original_allocated_sampling_control_r3') or {}
    need(type(charge.get('used_bytes')) is int and charge['used_bytes'] >= PERSISTENT and
         charge.get('refund') is False, 'INITIALIZATION_CHARGE_RETAINED')
    need(value == io.binding[FIELD], 'NAMESPACE_BINDING_CHANGED')
    return value

def known_day(io, observation, state, head, at, *, cached_original=False):
    """Retain the real original day charge; no old UNKNOWN becomes zero.

    A newly created, otherwise empty original checkpoint can precede the first
    original day.reserve. That exact lineage is initialization-only, not an
    observation that the old project or its day usage was empty.
    """
    import qf_d_day_charge as original
    from qf_typed_engine_r1.source import checked_function
    from . import resources
    for name in ('original_control_bytes', 'validate_field', 'day'):
        checked_function(original, resources.DAY_SHA, name)
    need(type(observation) is dict and type(state) is dict and hash_value(head) and
         observation.get('checkpoint_head_sha256') == head and
         observation.get('pending_intent_present') is False, 'DAY_PENDING_OR_UNKNOWN')
    need(state.get('scope_sha256') == io.scope_hash, 'DAY_SCOPE_CHANGED')
    if not cached_original:
        need(io.checkpoint.load() == (state, head), 'DAY_ACTUAL_CHECKPOINT_CHANGED')
    if observation.get('pending_charge_unknown') is False:
        amount = observation.get('owned_day_reserved_bytes')
        need(type(amount) is int and amount >= 0 and
             observation.get('business_day') == original.day(c.instant(at)), 'ACTUAL_DAY_CHARGE_REQUIRED')
        original.validate_field(state.get(original.FIELD), io.scope_hash)
        need(amount >= state[original.FIELD]['used_bytes'], 'DAY_CHARGE_DECREASED')
        return amount
    need(observation.get('pending_charge_unknown') is True and
         observation.get('owned_day_reserved_bytes') is None and
         observation.get('business_day') is None and original.FIELD not in state and
         state.get('reservations') == {}, 'INITIAL_DAY_NOT_PROVEN_EMPTY_CHECKPOINT')
    lineage(io, state, head)
    amount = original.original_control_bytes(state)
    need(type(amount) is int and amount >= PERSISTENT, 'INITIAL_DAY_CONTROL_CHARGE_REQUIRED')
    return amount

def known_obligations(io, state, head, day, canonical, queues, inventory, at):
    """Original matched/unmatched accounting, plus the retained old lower bound.

    The original join removes only exact CP/canonical and durable-queue overlap.
    Positive known obligations remain counted even while the old full-scope
    physical measurement is UNKNOWN. Conservative overlap is never refunded.
    """
    checkpoint = canonical.get('original_checkpoint_inventory') or {}
    need(canonical.get('status') == 'CANONICAL_READBACK_ONLY' and
         checkpoint.get('unknown_task_ids') == [] and
         canonical.get('unknown_canonical_task_ids') == [] and
         queues.get('queue_path_interval_complete') is True, 'KNOWN_PENDING_INVENTORY_UNKNOWN')
    groups = ((checkpoint, ('checkpoint_growth_reservation_bytes', 'checkpoint_peak_reservation_bytes')),
              (canonical, ('canonical_unmatched_requested_growth_bytes', 'canonical_unmatched_requested_peak_bytes')),
              (queues, ('noncanonical_pending_growth_bytes', 'noncanonical_pending_peak_bytes')))
    for source, keys in groups:
        need(all(type(source.get(k)) is int and source[k] >= 0 for k in keys), 'KNOWN_PENDING_BOUNDS_UNKNOWN')
    local_growth = local_peak = 0
    for record in state['reservations'].values():
        if record.get('status') == 'TERMINAL':
            continue
        request = record.get('request') or {}
        growth, peak = request.get('persistent_growth_bound_bytes'), request.get('peak_bound_bytes')
        need(type(growth) is int and type(peak) is int and 0 <= growth <= peak, 'LOCAL_CP_BOUNDS_UNKNOWN')
        local_growth += growth
        local_peak += peak
    retained = inventory.get('retained_numeric_Hub_output_reservation_bytes')
    need(type(retained) is int and retained >= 0, 'KNOWN_HUB_RETAINED_BOUND_UNKNOWN')
    day_bytes = known_day(io, day, state, head, at)
    # CP may have advanced inside the same guarded execution window after the
    # external cut. max retains both cuts without adding the same CP twice.
    growth = max(local_growth, checkpoint['checkpoint_growth_reservation_bytes'])
    peak = max(local_peak, checkpoint['checkpoint_peak_reservation_bytes'])
    growth += canonical['canonical_unmatched_requested_growth_bytes'] + queues['noncanonical_pending_growth_bytes']
    peak += canonical['canonical_unmatched_requested_peak_bytes'] + queues['noncanonical_pending_peak_bytes']
    floor = policy(io)['legacy_numeric_reserved_bytes_min'] + PERSISTENT
    return floor + day_bytes + growth + retained, floor + day_bytes + peak + retained, peak

def project(worker, io, native, usage, day, canonical, owned, queues, *, at):
    """New-schema view, never a numerical alias for unknown all-eleven usage."""
    value = policy(io)
    state, head = io.checkpoint.load()
    lineage(io, state, head)
    need(usage.get('schema') == 'r19_finite_namespace_usage_v1' and
         usage['namespace_scope_sha256'] == c.scope_identity(scope(value)) and
         usage['parent_scope_sha256'] == io.scope_hash and usage['authorization_sha256'] == c.digest(value),
         'NAMESPACE_ACTUAL_MEASUREMENT_REQUIRED')
    need(0 <= (c.instant(at) - c.instant(usage['observed_at'])).total_seconds() <= 90, 'NAMESPACE_STALE')
    import qf_current_eligible_common_r8 as common
    import qf_current_eligible_p_r8 as dispatch
    cut = canonical.get('current_dispatch_cut')
    inventory = common.inventory(cut)
    need(canonical.get('current_dispatch_cut_sha256') == common.digest(cut) and
         canonical.get('current_dispatch_reader_source_sha256', canonical.get('reader_source_sha256')) == dispatch.READER_SHA and
         canonical.get('node_id') == worker.node_id and canonical.get('generation') == worker._runtime_instance_id and
         canonical.get('runtime_source_sha256') == worker._runtime_source_hash and
         0 <= (c.instant(at) - c.instant(canonical['checked_at'])).total_seconds() <= 5 and
         inventory['current_unproven_task_ids'] == [], 'CURRENT_CANONICAL_CUT_REQUIRED')
    need(owned.get('status') == 'MATCH' and owned.get('worker_generation') == worker._runtime_instance_id and
         owned.get('worker_source_sha256') == worker._runtime_source_hash and
         owned.get('relevant_compute_inventory_complete') is True and
         type(owned.get('active_compute_slot_upper_bound')) is int and
         0 <= owned['active_compute_slot_upper_bound'] <= 1, 'ORIGINAL_PRIVATE_JOB_REQUIRED')
    need(queues.get('queue_path_interval_complete') is True, 'ORIGINAL_DURABLE_QUEUE_REQUIRED')
    reserved = temp = 0
    for task_id, record in state['reservations'].items():
        if record['status'] == 'TERMINAL':
            continue
        need(task_id == value['task_id'], 'OTHER_NAMESPACE_TASK_UNPROVEN')
        request = record['request']
        growth = request.get('persistent_growth_bound_bytes')
        temporary = request.get('temp_peak_bound_bytes')
        checkpoint = canonical.get('original_checkpoint_inventory') or {}
        ack = record.get('ack') or {}
        proven_terminal_hold = (record.get('status') == 'TYPED_TERMINAL_HELD_R7' and
            checkpoint.get('source_protocol') == 'typed_terminal_held_checkpoint_r7' and
            task_id in checkpoint.get('typed_qualified_task_ids', []) and
            type(ack) is dict and type(ack.get('path')) is str and hash_value(ack.get('sha256')))
        need(type(growth) is int and 0 <= growth <= GROWTH and type(temporary) is int and
             0 <= temporary <= TEMP and request.get('task_id') == task_id and
             hash_value(request.get('input_sha256')) and
             (record.get('generation') == worker._runtime_instance_id or proven_terminal_hold) and
             type(record.get('claim_id')) is str and bool(record['claim_id']), 'ORIGINAL_RESERVATION_BOUNDS')
        reserved += growth
        temp += temporary
    need(reserved <= GROWTH and temp <= TEMP and usage['current_stock_upper_bytes'] + reserved <= PERSISTENT,
         'NAMESPACE_ALLOCATED_PLUS_RESERVED_CAP')
    # Initialization is an occupied engineering obligation, not a research
    # reservation, refund or a claim that old stock was measured.
    legacy_growth, legacy_peak, known_pending_peak = known_obligations(
        io, state, head, day, canonical, queues, inventory, at)
    native_headroom(native, legacy_peak=legacy_peak, extra_peak=TEMP)
    result = dict(schema_version=RESOURCE_SCHEMA, generation=worker._runtime_instance_id,
        observed_utc=at, business_day=usage['business_day'], source_identity=worker._runtime_source_hash,
        outstanding_task_ids=inventory['current_delivered_task_ids'],
        ram_total_bytes=native['ram_total_bytes'], ram_available_bytes=native['ram_available_bytes'],
        d_free_bytes=native['d_free_bytes'], d_capacity_bytes=native['d_capacity_bytes'],
        active_compute_processes=owned['active_compute_slot_upper_bound'],
        temporary_peak_bytes=max(temp, known_pending_peak), current_dispatch_cut=deepcopy(cut),
        current_dispatch_cut_sha256=common.digest(cut),
        current_dispatch_reader_source_sha256=canonical.get('reader_source_sha256'))
    result['namespace'] = dict(schema='r19_finite_namespace_resource_v1', authorization_sha256=c.digest(value),
        namespace_scope_sha256=usage['namespace_scope_sha256'], observed_utc=usage['observed_at'],
        allocated_lower_bytes=usage['current_stock_lower_bytes'], allocated_upper_bytes=usage['current_stock_upper_bytes'],
        reserved_growth_bytes=reserved, temp_peak_bytes=temp, persistent_limit_bytes=PERSISTENT,
        research_output_limit_bytes=GROWTH, temp_peak_limit_bytes=TEMP,
        native_ntfs_usn_qualified=True, namespace_complete=True)
    result['legacy'] = dict(scope_measurement_status='UNKNOWN_RETAINED', full_scope_net_growth_bytes=None,
        retained_numeric_growth_bytes=legacy_growth, retained_numeric_peak_bytes=legacy_peak,
        old_charge_released=False, refund=False)
    return result

def budget_check(io, wire, requested=0, extra_day_charge=0, *, task=None, request=None):
    value = policy(io)
    need(wire.get('schema_version') == RESOURCE_SCHEMA and
         wire['namespace']['authorization_sha256'] == c.digest(value), 'ACTUAL_RESOURCE_VIEW_REQUIRED')
    need(type(requested) is int and 0 <= requested <= GROWTH and
         type(extra_day_charge) is int and extra_day_charge >= 0, 'NEW_RESERVATION_BOUNDS')
    ns = wire['namespace']
    additional = requested
    if task is not None or request is not None:
        policy(io, task)
        need(type(task) is dict and request == original_request(io, task) and
             requested == request['persistent_growth_bound_bytes'] and io._task == task,
             'CURRENT_REQUEST_BINDING_REQUIRED')
        with io.owner.guard(task) as boundary:
            state, head = io.checkpoint.load()
            need(head is not None and boundary['task_id'] == task['task_id'] and
                 boundary['claim_id'] == task.get('claim_id') and
                 boundary['generation'] == task['worker_generation'] == io.worker._runtime_instance_id,
                 'CURRENT_CLAIM_BINDING_REQUIRED')
            record = state['reservations'].get(task['task_id'])
            if record is not None:
                need(record.get('status') in ('RESERVED', 'STARTED') and record.get('request') == request and
                     record.get('claim_id') == boundary['claim_id'] and record.get('generation') == boundary['generation'] and
                     ns['reserved_growth_bytes'] == requested, 'CURRENT_RESERVATION_BINDING_REQUIRED')
                additional = 0
            else:
                need(ns['reserved_growth_bytes'] == 0, 'MISSING_CURRENT_RESERVATION_VIEW')
    # The original day charge is retained in legacy known obligations. Its
    # increase is a logical/nonrefundable charge, not a second physical request.
    need(ns['allocated_upper_bytes'] + ns['reserved_growth_bytes'] + additional <= PERSISTENT,
         'NAMESPACE_ALLOCATED_RESERVED_EFFECT_CAP')
    return True

def execution_budget(window):
    """Current guarded reservation, not a repeat of the initial physical ask."""
    window.check()
    import qf_d_day_charge as day
    from qf_typed_engine_r1.source import checked_function
    from . import resources
    checked_function(day, resources.DAY_SHA, 'recovery_observation')
    actual = day.recovery_observation(window.io.checkpoint)
    state, head = window.io.checkpoint.load()
    used = known_day(window.io, actual, state, head, window.before['at'])
    prior = known_day(window.io, window.before['day'], window.before['state'], window.before['head'],
                      window.before['at'], cached_original=True)
    need(used >= prior, 'CURRENT_DAY_CHARGE_DECREASED')
    base = project(window.worker, window.io, window.before['native'], window.before['usage'], actual,
        window.before['canonical'], window.before['owned'], window.before['queues'], at=window.before['at'])
    request = window.io.owner.request(window.task)
    return budget_check(window.io, base, request['persistent_growth_bound_bytes'], used-prior,
                        task=window.task, request=request)

class ControlStock:
    """One actual new-root observation; never an all-eleven stock sample."""
    def __init__(self, owner, binding):
        self.owner, self.binding = owner, deepcopy(binding)
        self.value = authorization(binding[FIELD])
        actual = _snapshot(self.value)
        self.sample = dict(actual, allocated_lower_bound_bytes=actual['allocated_lower_bytes'],
            allocated_upper_bound_bytes=actual['allocated_upper_bytes'])
        self.raw_sha = c.digest(self.sample)
    def check(self):
        need(self.owner.binding == self.binding and c.digest(self.sample) == self.raw_sha,
             'CONTROL_OBSERVATION_CHANGED')
        need(0 <= (datetime.now(timezone.utc) - c.instant(self.sample['observed_at'])).total_seconds() <= 240,
             'CONTROL_OBSERVATION_STALE')
        return deepcopy(self.sample)

def control_budget(phase, sample, pending):
    value = authorization(phase.binding[FIELD])
    need(sample['namespace_scope_sha256'] == c.scope_identity(scope(value)) and
         sample['native_ntfs_usn_qualified'] is True and sample['namespace_complete'] is True and
         sample['allocated_upper_bound_bytes'] <= PERSISTENT, 'CONTROL_NAMESPACE_SAMPLE')
    need(type(pending.get('peak_bytes')) is int and pending['peak_bytes'] >= 0,
         'CONTROL_MEDIATED_PEAK_REQUIRED')
    return {'namespace_scope_sha256': sample['namespace_scope_sha256'],
        'current_namespace_upper_bytes': sample['allocated_upper_bound_bytes'],
        'engineering_reservation_bytes': PERSISTENT, 'old_full_scope_measurement': 'UNKNOWN_RETAINED',
        'old_charge_released': False}

def control_complete(phase):
    """One fixed scratch directory, original five-record CP, actual post-read."""
    from pathlib import Path
    from qf_d_storage.checkpoint import plain
    value = authorization(phase.binding[FIELD])
    need(phase.reservation is not None and phase.completed and phase.marker_removed and
         not getattr(phase, '_namespace_scratch_attempted', False), 'CONTROL_COMPLETION_REQUIRED')
    phase.check()
    scratch = phase.owner.fs.check(phase.binding['temp_root'])
    need(scratch == Path(value['namespace_root'])/'scratch' and not scratch.exists(), 'FIXED_NEW_SCRATCH_REQUIRED')
    phase._namespace_scratch_attempted = True
    # This one additional fixed directory is explicitly separate from the
    # unchanged 23 DATA/publication syscalls and within the256MiB control hold.
    phase.final_clock(datetime.now(timezone.utc))
    scratch.mkdir(parents=False, exist_ok=False)
    plain(scratch)
    phase.check()
    after = ControlStock(phase.owner, phase.binding)
    post, before = after.check(), phase.stock.check()
    need(post['namespace_scope_sha256'] == before['namespace_scope_sha256'] and
         post['volume']['volume_id'] == before['volume']['volume_id'] and
         post['volume']['allocation_unit_bytes'] == phase.unit, 'CONTROL_POST_IDENTITY')
    growth = max(0, post['allocated_upper_bound_bytes'] - before['allocated_lower_bound_bytes'])
    need(growth <= PERSISTENT and post['allocated_upper_bound_bytes'] <= PERSISTENT,
         'CONTROL_ACTUAL_OVERSHOOT_RECONCILE')
    phase.after_stock = after
    phase.check()
    return {'schema': 'r19_finite_namespace_initialization_observation_v1',
        'namespace_scope_sha256': post['namespace_scope_sha256'], 'authorization_sha256': c.digest(value),
        'actual_namespace_initial_growth_upper_bytes': growth, 'retained_engineering_reservation_bytes': PERSISTENT,
        'namespace_native_observation': post, 'legacy_full_scope_measurement': 'UNKNOWN_RETAINED',
        'old_charge_released': False, 'original_CP_recovery_compatible': True,
        'initialization_native_observed': True, 'config_adopted': False,
        'research_admission_issued': False, 'execution_eligible': False, 'refund': False, 'retry': False}

def attach_completed(phase, config_phase):
    """Actual existing classes only; no alternate IO, checkpoint or ACK store."""
    import qf_research_d_live as live
    from . import io as typed_io
    need(config_phase.replaced and config_phase.memory_synced and phase.completed and
         phase.marker_removed and phase.worker._research_d_io is None and
         not hasattr(config_phase, 'ft9_attachment_attempted'), 'COMPLETED_SOURCE_CONTROL_REQUIRED')
    config_phase.ft9_attachment_attempted = True
    config_phase.check()
    owner = live.OnDemandStorageOwner(phase.worker, phase.binding, phase.owner.fs)
    original = live.LiveResearchDIO(phase.worker, phase.binding, c.digest(phase.binding), owner,
                                  _filesystem=phase.owner.fs)
    owner.io = original
    phase.worker._research_d_io = original
    need(original.checkpoint.load() == phase.cp.load(), 'ORIGINAL_CP_PRESERVED')
    lineage(original, *original.checkpoint.load())
    config_phase.attached_ft9_first_io = original
    config_phase.attached_ft9_io = original
    typed = typed_io.TypedResearchDIO(original)
    owner.io = typed
    phase.worker._research_d_io = typed
    config_phase.attached_ft9_io = typed
    typed.validate_current()
    lineage(typed, *typed.checkpoint.load())
    return typed

def install_existing(worker, binding, reference, filesystem=None):
    """Restart reads an existing original CP; never initialize or retry it."""
    import qf_research_d_live as live
    from . import io as typed_io
    value = authorization(binding[FIELD])
    expected = str(PureWindowsPath(value['namespace_root'])/'binding.json')
    need(reference == {'path': expected, 'sha256': c.digest(binding)}, 'EXISTING_BINDING_REFERENCE_CHANGED')
    original = live.install_from_node_config(worker, _filesystem=filesystem)
    need(type(original) is live.LiveResearchDIO, 'EXISTING_LIVE_IO_REQUIRED')
    lineage(original, *original.checkpoint.load())
    typed = typed_io.TypedResearchDIO(original)
    typed.owner.io = typed
    worker._research_d_io = typed
    typed.validate_current()
    lineage(typed, *typed.checkpoint.load())
    return typed

def numeric_decision(worker, io, task, request, acquired):
    policy(io, task)
    wire = project(worker, io, acquired['native'], acquired['usage'], acquired['day'],
                   acquired['canonical'], acquired['owned'], acquired['queues'], at=acquired['at'])
    budget_check(io, wire, request['persistent_growth_bound_bytes'], task=task, request=request)
    return {'schema': 'r19_finite_namespace_storage_decision_v1', 'task_id': task['task_id'],
        'input_sha256': request['input_sha256'], 'scope_sha256': io.scope_hash,
        'namespace_scope_sha256': acquired['usage']['namespace_scope_sha256'],
        'authorization_sha256': c.digest(policy(io, task)),
        'request_growth_bound_bytes': request['persistent_growth_bound_bytes'],
        'request_peak_bound_bytes': request['peak_bound_bytes'],
        'resource_view_sha256': c.digest(wire), 'old_full_scope_measurement': 'UNKNOWN_RETAINED',
        'old_charge_released': False, 'admission_allowed': True, 'execution_eligible': False}

def prepare_binding(base_binding, actual_authorization):
    """Data-only preparation; does not initialize, grant or declare adoption."""
    value = authorization(actual_authorization)
    binding = deepcopy(base_binding)
    need(binding.get('scope', {}).get('project_id') == PROJECT and
         len(binding['scope']['persistent_roots']) == 11 and
         binding.get('scope_sha256') == c.scope_identity(binding['scope']) and
         binding.get('runtime', {}).get('version') == '2026.9', 'ORIGINAL_READ_SCOPE_AND_RUNTIME')
    need(FIELD not in binding and 'original_first_native_D_adoption_v1' not in binding,
         'NO_PRIOR_DERIVED_BINDING')
    root = value['namespace_root']
    binding.update(checkpoint_root=root, artifact_root=str(PureWindowsPath(root)/'artifacts'),
        task_root=str(PureWindowsPath(root)/'tasks'), temp_root=str(PureWindowsPath(root)/'scratch'),
        evidence_root=str(PureWindowsPath(root)/'evidence'))
    binding[FIELD] = value
    binding['source'] += '+R19_finite_namespace:' + value['Main_decision_sha256']
    return binding

def original_request(io, task):
    """Source-owned bounds, derived from the same signed original task auth.

    The economic claim is never rewritten to add D_storage_request. The
    original owner's _original_task has already compared exact active input.
    """
    value = policy(io, task)
    from qf_research_d_io import input_identity
    return {'task_id': task['task_id'], 'input_sha256': input_identity(task),
        'persistent_growth_bound_bytes': value['research_output_limit_bytes'],
        'temp_peak_bound_bytes': value['temp_peak_limit_bytes'],
        'peak_bound_bytes': value['research_output_limit_bytes'] + value['temp_peak_limit_bytes'],
        'bounds_source': 'original_signed_catalog_D_finite_namespace:' + c.digest(value),
        'bounds_basis': 'source_qualified_original_ParentEffects_and_fixed_namespace_writable_layout'}

def original_bounds_cover(io, task, request, binding):
    policy(io, task)
    need(binding == io.binding and request == original_request(io, task), 'ORIGINAL_SOURCE_REQUEST_CHANGED')
    # The actual original parent_effects.qualify still runs independently in
    # TypedResearchDIO._validate_task before any reserve/STARTED or mkdir.
    return True
