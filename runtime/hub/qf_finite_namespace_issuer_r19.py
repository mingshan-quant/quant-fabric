"""Versioned finite-namespace read gate for the original issuer.

Source candidate only. The caller must already authenticate the original signed
policy/catalog and current claim-lock snapshot. This module never signs, writes,
creates a namespace, upgrades a Worker, grants a claim or repairs old accounts.
"""
from pathlib import Path, PureWindowsPath
import re
from datetime import timezone, timedelta

from qf_typed_engine_r1.source import need
import qf_current_eligible_common_r8 as common

SCHEMA = 'worker_deterministic_resources_v6_finite_namespace'
AUTH_SCHEMA = 'r19_finite_namespace_task_authorization_v1'
TASK = 'ft9-first-real-research-20261018-r1-trial-ft9-v1'
PROJECT = 'CODEX-QUANT-ROOT-ASCENT-20260909'
R19 = ('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
       'g1g2-ascent-20260926/takeover-20261016/mandate-r19-20261020-r1/')
OWNER_PATH = R19 + 'owner-direct-source-r1/OWNER_R19_VERBATIM_UTF8.txt'
OWNER_SHA = '1a78825e89f5f883c326635f3859a27163012b2a305628a56f164014a067e9e4'
OWNER_BYTES = 8499
MAIN_PATH = R19 + 'first-finite-namespace-main-decision-r1/MAIN_FINITE_NAMESPACE_DECISION.json'
MAIN_SHA = '7ec2cbdc0bc632e4ed72d5c0188f91915498ea98a93ff51dcbb0b1e916f1f73d'
MAIN_BYTES = 4465
TOTAL_LIMIT = 256 * 1024**2
OUTPUT_LIMIT = 128 * 1024**2
TEMP_LIMIT = 512 * 1024**2
RAM_LIMIT = 1024**3
LEGACY_MIN = 1280 * 1024**2
SHA = re.compile('[0-9a-f]{64}')
AUTH_FIELDS = frozenset(('schema', 'node_id', 'task_id', 'namespace_id',
    'namespace_root', 'owner_source_sha256', 'Main_decision_sha256',
    'persistent_limit_bytes', 'research_output_limit_bytes', 'temp_peak_limit_bytes', 'compute_seconds',
    'ram_peak_bytes', 'api_calls', 'legacy_obligation_status',
    'legacy_numeric_reserved_bytes_min'))
FIELDS = frozenset(('schema_version', 'generation', 'observed_utc', 'business_day',
    'source_identity', 'outstanding_task_ids', 'ram_total_bytes',
    'ram_available_bytes', 'd_free_bytes', 'd_capacity_bytes', 'active_compute_processes',
    'temporary_peak_bytes', 'current_dispatch_cut', 'current_dispatch_cut_sha256',
    'current_dispatch_reader_source_sha256', 'namespace', 'legacy'))
NAMESPACE_FIELDS = frozenset(('schema', 'authorization_sha256',
    'namespace_scope_sha256', 'observed_utc', 'allocated_lower_bytes',
    'allocated_upper_bytes', 'reserved_growth_bytes', 'temp_peak_bytes',
    'persistent_limit_bytes', 'research_output_limit_bytes', 'temp_peak_limit_bytes',
    'native_ntfs_usn_qualified', 'namespace_complete'))
LEGACY_FIELDS = frozenset(('scope_measurement_status', 'full_scope_net_growth_bytes',
    'retained_numeric_growth_bytes', 'retained_numeric_peak_bytes',
    'old_charge_released', 'refund'))


def authorization(value, limits):
    """Metadata-only bounds, not authority; resolve() authenticates its source."""
    need(type(value) is dict and set(value) == AUTH_FIELDS,
         'namespace_authorization_exact_fields')
    need(value['schema'] == AUTH_SCHEMA and value['node_id'] == 'local-01'
         and value['task_id'] == TASK, 'namespace_original_receiver_and_task')
    need(value['owner_source_sha256'] == OWNER_SHA and
         value['Main_decision_sha256'] == MAIN_SHA,
         'namespace_actual_owner_and_Main_source_required')
    identity = common.digest({'Main_decision_sha256': value['Main_decision_sha256'],
                              'node_id': value['node_id'], 'task_id': value['task_id']})
    root = str(PureWindowsPath('D:\\quant-fabric\\workers\\local-01\\temp') /
               ('r19-namespace-' + identity))
    need(value['namespace_id'] == identity and value['namespace_root'] == root,
         'namespace_fixed_exclusive_root_binding')
    required = {'persistent_limit_bytes': TOTAL_LIMIT, 'research_output_limit_bytes': OUTPUT_LIMIT,
        'temp_peak_limit_bytes': TEMP_LIMIT, 'compute_seconds': 1800,
        'ram_peak_bytes': RAM_LIMIT, 'api_calls': 0,
        'legacy_numeric_reserved_bytes_min': LEGACY_MIN}
    need(all(type(value[k]) is int and value[k] == amount for k, amount in required.items())
         and value['legacy_obligation_status'] == 'UNKNOWN_RETAINED',
         'namespace_finite_caps_and_legacy_retention')
    need(type(limits) is dict and all(type(limits.get(k)) is int for k in
         ('max_executions', 'max_concurrent_executions', 'max_output_bytes_per_execution',
          'temporary_peak_bytes', 'ram_peak_bytes', 'max_task_seconds')) and
         limits.get('max_executions') == 1 and
         limits.get('max_concurrent_executions') == 1 and
         limits.get('max_output_bytes_per_execution') == OUTPUT_LIMIT and
         limits.get('temporary_peak_bytes') == TEMP_LIMIT and
         limits.get('ram_peak_bytes') == RAM_LIMIT and
         type(limits.get('max_task_seconds')) is int and
         0 < limits['max_task_seconds'] <= value['compute_seconds'],
         'namespace_original_single_execution_limits')
    # This is exactly consumer.scope_identity's metadata normalization for one
    # fixed root: original v2 uses casefold/PureWindowsPath and sorted roots.
    scope_sha = common.digest({'project_id': PROJECT,
        'roots': [str(PureWindowsPath(root.casefold()))]})
    return {'authorization': value, 'authorization_sha256': common.digest(value),
            'namespace_scope_sha256': scope_sha, 'task_id': TASK}


def resolve(root, policy, issuer):
    """Resolve only a field of the original authenticated whole-pinned catalog.

    Absence selects the unchanged original v5 gate. Presence is never inferred
    from a v6 heartbeat. The original caller still validates its whole catalog,
    scope, signature, predecessor, finite limits and immutable source closure.
    """
    selected = []
    for item in policy['catalog']:
        program = issuer.obj(root, item['program'])
        trials = program.get('trials')
        need(type(trials) is list and len(trials) == 1,
             'namespace_original_single_trial_catalog')
        trial = trials[0]
        ref = {'path': trial['task_payload_path'], 'sha256': trial['task_payload_sha256']}
        if Path(ref['path']).is_absolute():
            ref['path'] = str(Path(ref['path']).relative_to(root))
        task = issuer.obj(root, ref)
        params = task.get('params')
        need(type(params) is dict, 'namespace_original_task_params')
        if 'D_finite_namespace' not in params:
            continue
        selected.append((item, task, ref))
    if not selected:
        return None
    need(len(selected) == len(policy['catalog']) == 1,
         'namespace_one_signed_catalog_task_only')
    item, task, task_ref = selected[0]
    need(task.get('task_id') == TASK and task.get('target_node') == 'local-01'
         and task.get('task_type') == 'freqtrade_min_backtest' and
         all(task['params'].get(k) is True for k in ('research_only',
             'live_forbidden', 'dry_run_forbidden', 'require_trade_cashflows')),
         'namespace_original_research_task_required')
    binding = authorization(task['params']['D_finite_namespace'], policy['limits'])
    dependencies = item['dependencies']
    need(type(dependencies) is list and 1 <= len(dependencies) <= 64,
         'namespace_original_dependency_bound')
    need(sum(ref == task_ref for ref in dependencies) == 1,
         'namespace_whole_task_in_original_dependencies')
    owner = [ref for ref in dependencies if ref.get('sha256') == OWNER_SHA]
    need(owner == [{'path': OWNER_PATH, 'sha256': OWNER_SHA}] and
         len(issuer.ref(root, owner[0], 131072)) == OWNER_BYTES,
         'namespace_protected_whole_Owner_source_required')
    decision = [ref for ref in dependencies
                if ref.get('sha256') == binding['authorization']['Main_decision_sha256']]
    need(decision == [{'path': MAIN_PATH, 'sha256': MAIN_SHA}],
         'namespace_protected_whole_Main_decision_required')
    need(len(issuer.ref(root, decision[0], 131072)) == MAIN_BYTES,
         'namespace_actual_Main_decision_bytes_required')
    return binding


def validate(value, limits, node, generation, now, tasks, proof, reader_sha,
             binding, *, current_task=None, retained_reply_token=None,
             dispatch_view=None, dispatch=None, selector=None):
    """Finite v6 gate. Original current-cut/claim/lease semantics stay explicit."""
    need(dispatch is not None and selector is not None and type(binding) is dict,
         'namespace_original_source_dependencies_required')
    expected = authorization(binding['authorization'], limits)
    need(binding == expected and node == 'local-01', 'namespace_bound_policy_required')
    need(type(value) is dict and value.get('canonical_authoritative') is True and
         value.get('credential_scope') == 'node_bound' and
         value.get('identity_conflict') is False and
         value.get('runtime_instance_id') == generation and
         0 <= (now - dispatch.instant(value['timestamp'])).total_seconds() <= 90,
         'namespace_fresh_authenticated_node_required')
    resource = value.get('deterministic_resources')
    need(type(resource) is dict and set(resource) == FIELDS and
         resource['schema_version'] == SCHEMA, 'namespace_v6_exact_fields')
    day = (now.astimezone(timezone(timedelta(hours=8))) - timedelta(hours=6)).date().isoformat()
    need(resource['generation'] == generation and resource['business_day'] == day and
         0 <= (now - dispatch.instant(resource['observed_utc'])).total_seconds() <= 90 and
         resource['source_identity'] == value.get('runtime_source_hash') and
         type(resource['source_identity']) is str and
         SHA.fullmatch(resource['source_identity']) is not None,
         'namespace_same_generation_source_day_fresh_required')
    numbers = ('ram_total_bytes', 'ram_available_bytes', 'd_free_bytes', 'd_capacity_bytes',
               'active_compute_processes', 'temporary_peak_bytes')
    need(all(type(resource[k]) is int and resource[k] >= 0 for k in numbers),
         'namespace_actual_native_numeric_fields_required')
    ns, legacy = resource['namespace'], resource['legacy']
    need(type(ns) is dict and set(ns) == NAMESPACE_FIELDS and
         ns['schema'] == 'r19_finite_namespace_resource_v1' and
         ns['authorization_sha256'] == binding['authorization_sha256'] and
         ns['namespace_scope_sha256'] == binding['namespace_scope_sha256'] and
         ns['namespace_complete'] is True and ns['native_ntfs_usn_qualified'] is True,
         'namespace_complete_native_scope_and_authorization_required')
    need(0 <= (now - dispatch.instant(ns['observed_utc'])).total_seconds() <= 90,
         'namespace_actual_sample_fresh_required')
    ns_numbers = ('allocated_lower_bytes', 'allocated_upper_bytes',
                  'reserved_growth_bytes', 'temp_peak_bytes',
                  'persistent_limit_bytes', 'research_output_limit_bytes', 'temp_peak_limit_bytes')
    need(all(type(ns[k]) is int and ns[k] >= 0 for k in ns_numbers) and
         ns['allocated_lower_bytes'] <= ns['allocated_upper_bytes'] and
         ns['persistent_limit_bytes'] == TOTAL_LIMIT and
         ns['research_output_limit_bytes'] == OUTPUT_LIMIT and
         ns['reserved_growth_bytes'] <= OUTPUT_LIMIT and
         ns['temp_peak_limit_bytes'] == TEMP_LIMIT and
         ns['temp_peak_bytes'] <= TEMP_LIMIT,
         'namespace_bounded_native_allocation_required')
    need(type(legacy) is dict and set(legacy) == LEGACY_FIELDS and
         legacy['scope_measurement_status'] == 'UNKNOWN_RETAINED' and
         legacy['full_scope_net_growth_bytes'] is None and
         legacy['old_charge_released'] is False and legacy['refund'] is False and
         all(type(legacy[k]) is int and legacy[k] >= LEGACY_MIN for k in
             ('retained_numeric_growth_bytes', 'retained_numeric_peak_bytes')),
         'namespace_legacy_UNKNOWN_not_zero_or_refunded')
    need(type(reader_sha) is str and SHA.fullmatch(reader_sha) is not None and
         resource['current_dispatch_reader_source_sha256'] == reader_sha,
         'namespace_exact_original_current_reader_required')
    cut = resource['current_dispatch_cut']
    need(type(cut) is dict and common.digest(cut) == resource['current_dispatch_cut_sha256'] and
         cut.get('API_source_sha256') == dispatch.API_SHA and
         cut.get('dispatch_source_proof') == proof,
         'namespace_fixed_dispatch_source_cut_required')
    # Recompute the same original snapshot; no history/retained row is omitted.
    from types import SimpleNamespace
    body = SimpleNamespace(node_id=node, worker_generation=generation,
        runtime_source_hash=resource['source_identity'], retained_task_ids=cut['retained_task_ids'])
    reply = dispatch.project(tasks, value, body, proof, at=resource['observed_utc'],
                             dispatch_view=dispatch_view,
                             namespace_binding_map={TASK: binding})
    need(reply.get('complete') is True and reply.get('current_dispatch_cut') == cut and
         reply.get('current_dispatch_cut_sha256') == resource['current_dispatch_cut_sha256'],
         'namespace_original_canonical_cut_changed_or_incomplete')
    inventory = common.inventory(cut)
    need(inventory['current_unproven_task_ids'] == [] and
         type(resource['outstanding_task_ids']) is list and
         sorted(resource['outstanding_task_ids']) == inventory['current_delivered_task_ids'],
         'namespace_original_slot_sets_and_demand_required')
    for row in cut['rows']:
        if row['original_dispatch_eligibility'] != 'ORIGINAL_CANNOT_CLAIM_OR_RENEW_CURRENT_STATUS':
            need(selector.classification(row['original_dispatch_selector'], at=now.isoformat(),
                 parse_instant=dispatch.instant) == row['original_dispatch_eligibility'],
                 'namespace_original_lease_domain_changed')
    live_claim = False
    if current_task is not None or retained_reply_token is not None:
        claim = (dispatch_view.get('states', {}).get(current_task) or {})
        need(current_task == TASK and claim.get('task_id') == TASK,
             'namespace_exact_current_cost_task_required')
        actual = tasks.get(TASK)
        need(type(actual) is dict and type(actual.get('params')) is dict and
             actual['params'].get('D_finite_namespace') == binding['authorization'],
             'namespace_actual_canonical_task_authorization_changed')
        # Original g.admission supplies current_task for an existing pending
        # canonical command as well as an already claimed one. A first claim
        # must not require its own future lease; the actual original selector
        # and whole task body determine pending eligibility. No claim/token is
        # minted here, and a pending command still consumes the new128MiB.
        if claim.get('status') == 'pending':
            need(retained_reply_token is None and
                 current_task in inventory['current_potential_task_ids'] and
                 current_task not in inventory['current_delivered_task_ids'] and
                 claim.get('target_node') == node and
                 resource['active_compute_processes'] == 0,
                 'namespace_original_pending_first_claim_required')
        else:
            live_claim = True
            need(current_task in inventory['current_delivered_task_ids'] and
                 claim.get('status') in {'claimed', 'running'} and claim.get('claimed_by') == node and
                 claim.get('worker_generation') == generation and type(claim.get('claim_id')) is str and
                 bool(claim['claim_id']) and now < dispatch.instant(claim.get('lease_expires_at')),
                 'namespace_actual_current_claim_lease_required')
        if retained_reply_token is not None:
            import hashlib
            need(claim.get('task_id') == current_task and type(retained_reply_token) is str and
                 len(retained_reply_token) == 64 and
                 hashlib.sha256(retained_reply_token.encode()).hexdigest() == claim.get('lease_token_sha256'),
                 'namespace_original_retained_reply_identity')
    need(not [task for task in inventory['current_potential_task_ids'] if task != current_task] and
         resource['active_compute_processes'] <= (1 if live_claim else 0),
         'namespace_single_current_compute_slot')
    need(legacy['retained_numeric_growth_bytes'] >=
         inventory['retained_numeric_Hub_output_reservation_bytes'],
         'namespace_old_Hub_numeric_commitments_not_released')
    need(resource['ram_total_bytes'] > 0 and resource['ram_available_bytes'] <= resource['ram_total_bytes'] and
         resource['ram_available_bytes'] - limits['ram_peak_bytes'] >=
         (resource['ram_total_bytes'] + 3) // 4, 'namespace_RAM25_margin')
    # The new initialization engineering256MiB remains an independent liability,
    # not part of research reserved_growth and never silently refunded. Adding
    # it conservatively even if a canonical aggregate already includes it is
    # allowed; it does not manufacture a lower physical peak.
    peak = (legacy['retained_numeric_peak_bytes'] + TOTAL_LIMIT +
            max(resource['temporary_peak_bytes'], ns['temp_peak_bytes']) +
            limits['temporary_peak_bytes'])
    need(resource['d_capacity_bytes'] > 0 and
         resource['d_free_bytes'] <= resource['d_capacity_bytes'] and
         resource['d_free_bytes'] - peak >=
         max(20 * 1024**3, 2 * peak, (resource['d_capacity_bytes'] + 9) // 10),
         'namespace_physical_legacy_and_new_peak_headroom')
    additional = 0 if live_claim else limits['max_output_bytes_per_execution']
    need(ns['allocated_upper_bytes'] + ns['reserved_growth_bytes'] + additional <= TOTAL_LIMIT,
         'namespace_actual_allocated_retained_and_new_cap')
    return value
