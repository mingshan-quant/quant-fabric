"""Finite delegated child allocation, consumed by the existing supply observer.

No scheduler, model calls, task writer or economic interpretation. Immutable
children reserve their full caps, including on crashes; old charges never refund.
"""
import copy
import json
import re
from pathlib import Path

from research_development_supply_contract import (
    QUIESCENT, encoded, sha, digest, timestamp, validate_policy, decision,
)

SCHEMA = 'research_development_delegation_v1'
PARENT_SCHEMA = 'research_development_parent_allocation_v2'
CONTEXT = 'governed_material_feedback_v1'
PROMPT = 'typed_governed_material_v4'
WORKER_MANIFEST = '11_packages/local-worker-client_windows_v1_manifest.json'
MIGRATION_SCHEMA = 'proposed_future_child_worker_binding_migration_v1'


def require(ok, reason):
    if not ok:
        raise ValueError('development_governance:' + reason)


def read(root, ref):
    from research_development_material_reopen import json_reference
    return json_reference(root, ref)


def ref_at(root, path):
    return {'path': str(path.relative_to(root)), 'sha256': sha(path.read_bytes())}


def envelope(root, ref, now=None):
    value = read(root, ref)
    if value.get('schema_version') == PARENT_SCHEMA:
        return parent_envelope(root, value, now)
    require(value.get('schema_version') == SCHEMA, 'schema')
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,64}', value.get('delegation_id', '')), 'identity')
    owner = value['owner_source']
    from research_development_material_reopen import read_reference
    read_reference(root, owner)
    native = read(root, value['governance_decision'])
    require(native.get('role') == 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'
            and native.get('owner_source_hash') == owner['sha256']
            and native.get('decision', {}).get('verdict') in {'KEEP', 'REVISE'}, 'actual_governance_decision')
    successor = native['decision']['successor']
    caps = value['caps']; child = value['child_caps']
    expected = {'max_proposals': 'max_new_proposals', 'max_economic_runs': 'max_new_economic_runs',
                'max_worker_seconds': 'total_cap_worker_seconds'}
    for key, nk in expected.items():
        require(type(caps.get(key)) is int and 0 < caps[key] <= successor[nk], 'cap:' + key)
    require(type(value['max_children']) is int and 1 <= value['max_children'] <= 6, 'children')
    for key, nk in (('max_proposals', 'max_proposals_per_child'),
                    ('max_economic_runs', 'max_economic_runs_per_child')):
        require(type(child.get(key)) is int and 0 < child[key] <= successor['child_allocations'][nk], 'child:' + key)
    base = read(root, value['base_policy'])
    require(timestamp(value['expires_at']) == timestamp(successor['expires_at'].split(' (')[0])
            == timestamp(base['expires_at']), 'no_expiry_extension')
    require(base['budget']['max_model_seconds'] == successor['max_model_seconds_per_proposal']
            and base['budget']['max_task_seconds'] == successor['max_task_seconds_per_economic_run']
            and base['budget']['max_concurrent_executions'] == successor['concurrency'] == 1,
            'per_request_caps')
    if now is not None:
        require(timestamp(base['not_before']) <= now < timestamp(value['expires_at']), 'expired')
    require(value['max_children'] * child['max_proposals'] <= caps['max_proposals']
            and value['max_children'] * child['max_economic_runs'] <= caps['max_economic_runs']
            and value['max_children'] * (child['max_proposals'] * base['budget']['max_model_seconds']
                + child['max_economic_runs'] * base['budget']['max_task_seconds']) <= caps['max_worker_seconds'],
            'aggregate_reservations')
    require(value['no_refund'] is True and value['no_refill'] is True, 'boundary')
    require(isinstance(value['history_policies'], list) and 1 <= len(value['history_policies']) <= 12
            and value['history_policies'][-1] == value['base_policy'], 'history')
    for old in value['history_policies']:
        read(root, old)
    from research_development_supply import rounds_at
    old_rounds = [r for old in value['history_policies'] for r in rounds_at(root, read(root, old))]
    require(all(r.get('decision') for r in old_rounds), 'unresolved_old_reservation')
    require(len(old_rounds) == value['old_charges']['proposals']
            and sum(r['decision']['status'] == 'PROGRAM_PUBLISHED' for r in old_rounds)
            == value['old_charges']['economic_runs'], 'old_charge_binding')
    original = read(root, value['history_policies'][0])
    charged = (value['old_charges']['proposals'] * original['budget']['max_model_seconds']
               + value['old_charges']['economic_runs'] * original['budget']['max_task_seconds'])
    require(charged == value['old_charges']['worker_seconds']
            and charged + caps['max_worker_seconds'] <= original['resource_bound']['maximum_reserved_worker_seconds'],
            'original_resource_ceiling')
    return value, base


def parent_limits(native):
    """Normalize total model seconds separately from the per-call ceiling."""
    require(native.get('schema_version') != 'qf_operational_governance_decision_v1'
            or 'parent_limits' in native,
            'operational_successor_requires_standalone_registration')
    p = native['parent_limits']; child = native['per_child_caps']
    require(type(p['max_model_seconds']) is int
            and type(child['max_model_seconds_per_call']) is int
            and p['max_model_seconds'] == p['max_model_calls'] * child['max_model_seconds_per_call'],
            'parent_model_seconds_scope')
    require(p['concurrency'] == {'max_concurrent_children': 1, 'max_concurrent_executions': 1}
            and child['concurrency'] == 1, 'parent_concurrency')
    result = {k: p[k] for k in ('max_children', 'max_proposals', 'max_model_calls',
        'max_economic_runs', 'max_task_seconds', 'max_total_worker_seconds',
        'max_output_tokens_per_call', 'not_before', 'expires_at')}
    result.update(max_model_seconds=child['max_model_seconds_per_call'], concurrency=1)
    return result


def parent_envelope(root, value, now=None):
    """A new Owner-bound resource pool, never a refund of a settled envelope."""
    from research_development_material_reopen import read_reference
    from research_development_supply import rounds_at
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,64}', value.get('delegation_id', '')), 'identity')
    read_reference(root, value['owner_source'])
    native = read(root, value['governance_decision'])
    require(native.get('role') == 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'
            and native.get('owner_source_hash') == value['owner_source']['sha256']
            and (native.get('verdict') == 'REVISE__ADOPT_SUBALLOCATION_PATH_WITH_REDUCED_HORIZON_6_CHILDREN'
                 or (native.get('schema_version') == 'bounded_research_allocation_decision_v1'
                     and native.get('verdict') == 'ADOPT_BOUNDED_RESEARCH_ALLOCATION')),
            'parent_operational_decision')
    limits = parent_limits(native)
    require(value['parent_limits'] == limits, 'parent_limits_changed')
    positive = ('max_children', 'max_proposals', 'max_model_calls', 'max_economic_runs',
                'max_model_seconds', 'max_task_seconds', 'max_total_worker_seconds',
                'max_output_tokens_per_call', 'concurrency')
    require(all(type(limits.get(k)) is int and limits[k] > 0 for k in positive), 'parent_limit_types')
    require(limits['max_children'] <= 12 and limits['max_proposals'] <= 24
            and limits['max_model_calls'] == limits['max_proposals']
            and limits['max_economic_runs'] <= 12 and limits['concurrency'] == 1
            and limits['max_model_seconds'] <= 300 and limits['max_task_seconds'] <= 1800
            and limits['max_output_tokens_per_call'] == 8192, 'parent_supported_limits')
    require(limits['max_total_worker_seconds'] == limits['max_proposals'] * limits['max_model_seconds']
            + limits['max_economic_runs'] * limits['max_task_seconds'], 'parent_resource_arithmetic')
    caps = value['caps']; child = value['child_caps']
    require(caps == {'max_proposals': limits['max_proposals'],
                     'max_economic_runs': limits['max_economic_runs'],
                     'max_worker_seconds': limits['max_total_worker_seconds']}
            and value['max_children'] == limits['max_children'], 'parent_cap_binding')
    require(child == {k: native['per_child_caps'][k] for k in ('max_proposals', 'max_economic_runs')}
            and set(child) == {'max_proposals', 'max_economic_runs'}
            and all(type(n) is int and n > 0 for n in child.values())
            and value['max_children'] * child['max_proposals'] <= caps['max_proposals']
            and value['max_children'] * child['max_economic_runs'] <= caps['max_economic_runs'],
            'parent_child_reservations')
    require(value['no_refund'] is True and value['no_refill'] is True
            and native['resource_authority_separation']['no_refund'] is True
            and native['resource_authority_separation']['no_refill'] is True
            and native['resource_authority_separation']['no_new_payment'] is True,
            'parent_no_refund_or_purchase')
    base = read(root, value['base_policy'])
    require('delegated_allocation' not in base and 'same_contract_repair' not in base,
            'parent_template_not_old_child')
    require(base['mission_source'] == value['owner_source']
            and timestamp(base['not_before']) == timestamp(limits['not_before'])
            and timestamp(base['expires_at']) == timestamp(limits['expires_at'])
            and timestamp(value['expires_at']) == timestamp(limits['expires_at']), 'parent_time_authority')
    require(base['budget']['max_model_seconds'] == limits['max_model_seconds']
            and base['budget']['max_task_seconds'] == limits['max_task_seconds']
            and base['budget']['max_concurrent_executions'] == limits['concurrency'], 'parent_request_caps')
    profile = base['research_profile']['policy']
    require(profile['max_requests'] == 1 and profile['max_tokens'] == limits['max_output_tokens_per_call']
            and profile['retries'] == 0, 'parent_model_request_bounds')
    validate_policy(base, now or timestamp(base['not_before']))
    require(base['worker_identity'] == manifest_worker_identity(read(root, value['worker_manifest'])),
            'parent_retained_worker_identity')
    history = value['history_policies']
    require(isinstance(history, list) and 1 <= len(history) <= 24
            and history[-1] == value['predecessor_policy']
            and len({r['path'] for r in history}) == len(history), 'parent_history')
    prior = read(root, value['predecessor_policy'])
    predecessor, _ = verify_child(root, prior)
    require(prior['delegated_allocation']['envelope'] == value['predecessor_envelope']
            and prior['delegated_allocation']['child_index'] == predecessor['max_children']
            and prior['delegated_allocation']['prior_policies'] + [value['predecessor_policy']] == history,
            'parent_predecessor_prefix')
    rounds = [r for old in history for r in rounds_at(root, read(root, old))]
    require(all(r.get('decision') for r in rounds), 'parent_unsettled_history')
    require(value['old_charges'] == {'proposals': len(rounds),
            'economic_runs': sum(r['decision']['status'] == 'PROGRAM_PUBLISHED' for r in rounds)},
            'parent_old_charges_preserved')
    require(value['old_reserved_worker_seconds'] == predecessor.get('old_reserved_worker_seconds',
            predecessor.get('old_charges', {}).get('worker_seconds', 0)) + predecessor['caps']['max_worker_seconds'],
            'parent_prior_reservations_preserved')
    origin = read(root, value['material_source_policy'])
    require(base['template'] == origin['template'] and base['asset'] == origin['asset']
            and base['sample_class'] == origin['sample_class'], 'parent_input_scope')
    return value, base


def child_path(root, value, index):
    return root / '11_packages/research_supply' / (value['delegation_id'] + '-child-' + str(index).zfill(2)) / 'policy.json'


def make_child(value, base, ref, index, history):
    require(type(index) is int and 1 <= index <= value['max_children'], 'child_index')
    child = copy.deepcopy(base)
    child.pop('same_contract_repair', None)
    child['policy_id'] = value['delegation_id'] + '-child-' + str(index).zfill(2)
    child['prompt_contract'] = PROMPT
    child['budget']['max_proposals'] = value['child_caps']['max_proposals']
    child['budget']['max_economic_executions'] = value['child_caps']['max_economic_runs']
    child['resource_bound']['maximum_reserved_worker_seconds'] = (
        child['budget']['max_proposals'] * child['budget']['max_model_seconds']
        + child['budget']['max_economic_executions'] * child['budget']['max_task_seconds'])
    child['delegated_allocation'] = {'envelope': ref, 'child_index': index, 'prior_policies': history}
    if value['schema_version'] == PARENT_SCHEMA:
        child['delegated_allocation']['parent_resource_allocation'] = ref
    child['allocation_basis'] = 'FINITE_HERMES_DECIDED_SUCCESSOR; full child reservation; no refund or self-refill'
    return child


def manifest_worker_identity(manifest):
    version = manifest.get('worker_version')
    require(isinstance(version, str) and re.fullmatch(r'[Vv]?1\.1\.23\.\d+', version), 'worker_manifest_version')
    identity = {'version': version.lstrip('Vv'), 'source_hash': manifest.get('source_hash'),
                'package_hash': manifest.get('package_hash'),
                'manifest_identity_hash': sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                    separators=(',', ':'), allow_nan=False).encode())}
    require(manifest.get('zip_sha256') == identity['package_hash']
            and all(isinstance(identity[k], str) and re.fullmatch('[0-9a-f]{64}', identity[k])
                    for k in ('source_hash', 'package_hash', 'manifest_identity_hash')), 'worker_manifest_identity')
    files = manifest.get('files')
    require(isinstance(files, list) and len({row['path'] for row in files}) == len(files)
            and {row['path']: row['sha256'] for row in files}.get('local_worker_client.py')
            == identity['source_hash'], 'worker_manifest_source')
    return identity


def desired_worker_identity(root):
    path = root / WORKER_MANIFEST
    require(not path.is_symlink() and path.is_file(), 'desired_worker_manifest_missing')
    return manifest_worker_identity(json.loads(path.read_bytes()))


def worker_migration(root, value, base, ref, index, history, migration_ref):
    """Validate retained operational authority, never the latest registry pointer."""
    wrapper = read(root, migration_ref)
    require(set(wrapper) == {'request', 'request_sha256', 'decision_reference'}, 'worker_migration_wrapper')
    request = wrapper['request']
    require(wrapper['request_sha256'] == digest(request), 'worker_migration_request_digest')
    expected_keys = {'schema_version', 'status', 'original_envelope', 'base_policy',
        'original_governance_decision', 'owner_source', 'preserved_child_prefix',
        'first_eligible_child_index', 'last_eligible_child_index', 'source_worker_identity',
        'target_worker_identity', 'target_manifest', 'allowed_policy_changes',
        'required_new_lineage_field', 'unchanged', 'reservation_accounting',
        'required_before_admission', 'deployment_performed', 'governance_approved',
        'independent_acceptance', 'new_allocation', 'budget_refund', 'economic_or_model_attempt'}
    require(set(request) == expected_keys and request['schema_version'] == MIGRATION_SCHEMA
            and request['status'] == 'UNSIGNED_REVIEW_REQUEST_NOT_AUTHORITY_NOT_ADMISSIBLE', 'worker_migration_request_schema')
    require(request['original_envelope'] == ref and request['base_policy'] == value['base_policy']
            and request['owner_source'] == value['owner_source']
            and request['original_governance_decision'] == value['governance_decision'], 'worker_migration_authority_binding')
    unchanged = ('caps', 'child_caps', 'max_children', 'old_charges', 'expires_at',
                 'no_refund', 'no_refill', 'material_descriptor', 'history_policies')
    require(encoded(request['unchanged']) == encoded({k: value[k] for k in unchanged}), 'worker_migration_limits_changed')
    require(all(request[k] is False for k in ('deployment_performed', 'governance_approved',
            'independent_acceptance', 'new_allocation', 'budget_refund', 'economic_or_model_attempt')),
            'worker_migration_proposal_claims')
    first, last = request['first_eligible_child_index'], request['last_eligible_child_index']
    require(type(first) is int and type(last) is int and 2 <= first <= index <= last <= min(3, value['max_children']),
            'worker_migration_future_child_only')
    require(history[:len(value['history_policies'])] == value['history_policies']
            and len(history) == len(value['history_policies']) + index - 1
            and request['preserved_child_prefix'] == history[len(value['history_policies']):len(value['history_policies'])+first-1],
            'worker_migration_reserved_prefix')
    reservation = (value['child_caps']['max_proposals'] * base['budget']['max_model_seconds']
                   + value['child_caps']['max_economic_runs'] * base['budget']['max_task_seconds'])
    require(encoded(request['reservation_accounting']) == encoded({
        'existing_child_reservations_worker_seconds': (first-1)*reservation,
        'remaining_child_reservations_worker_seconds': value['caps']['max_worker_seconds']-(first-1)*reservation,
        'accounting_scope': 'FULL_CHILD_RESERVATIONS_NOT_ACTUAL_MODEL_CALLS_OR_REFUND'}), 'worker_migration_reservation_change')
    require(request['source_worker_identity'] == base['worker_identity']
            and request['allowed_policy_changes'] == ['worker_identity', 'worker_version']
            and request['required_new_lineage_field'] == 'delegated_allocation.worker_binding_migration',
            'worker_migration_delta_scope')
    require(request['target_manifest']['path'] != WORKER_MANIFEST, 'worker_migration_requires_retained_manifest')
    manifest = read(root, request['target_manifest'])
    identity = manifest_worker_identity(manifest)
    require(identity == request['target_worker_identity'] and identity['version'] in {'1.1.23.131', '1.1.23.132'},
            'worker_migration_target_identity')
    files = {row['path']: row['sha256'] for row in manifest['files']}
    profile = base['research_profile']
    require(files.get('qf_research_profile_guard.mjs') == profile['guard_sha256']
            and files.get('qf_research_profile_pins.json') == profile['pins_sha256']
            and profile['completion_policy']['contract'] == 'qf_structured_completion_v130',
            'worker_migration_research_profile_changed')
    native = read(root, wrapper['decision_reference'])
    require(native.get('role') == 'OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'
            and native.get('request_sha256') == wrapper['request_sha256']
            and native.get('verdict') == 'KEEP' and native.get('target_worker_identity') == identity,
            'worker_migration_operational_decision')
    return identity


def make_bound_child(root, value, base, ref, index, history, migration_ref=None):
    child = make_child(value, base, ref, index, history)
    if migration_ref is not None:
        identity = worker_migration(root, value, base, ref, index, history, migration_ref)
        child['worker_identity'] = identity
        child['worker_version'] = identity['version']
        child['delegated_allocation']['worker_binding_migration'] = copy.deepcopy(migration_ref)
    return child


def verify_child(root, policy):
    binding = policy['delegated_allocation']; ref = binding['envelope']
    value, base = envelope(root, ref)
    i = binding['child_index']; history = list(value['history_policies'])
    require(type(i) is int and 1 <= i <= value['max_children'], 'child_index')
    for j in range(1, i):
        p = child_path(root, value, j)
        prior = json.loads(p.read_bytes())
        migration = prior.get('delegated_allocation', {}).get('worker_binding_migration')
        require(prior == make_bound_child(root, value, base, ref, j, history, migration), 'prior_child_changed')
        history.append(ref_at(root, p))
    require(policy == make_bound_child(root, value, base, ref, i, history,
                                      binding.get('worker_binding_migration')), 'child_policy_changed')
    return value, base


def inherited_feedback(root, policy):
    from research_development_supply import rounds_at
    value, _ = verify_child(root, policy)
    if value['schema_version'] == PARENT_SCHEMA:
        import research_development_governance as governance
        from research_development_feedback import inherited_feedback_v2
        return inherited_feedback_v2(root, policy, governance)
    result = []
    for ref in policy['delegated_allocation']['prior_policies']:
        prior = read(root, ref)
        for row in rounds_at(root, prior):
            require(row.get('decision'), 'unresolved_predecessor')
            d = row['decision']; directory = row['directory']
            result.append({'task_id': row['request']['task']['task_id'], 'status': d['status'],
                'reason': d.get('reason'), 'reopen_if': d.get('reopen_if'),
                'hypothesis': d.get('hypothesis'), 'execution_key': d.get('execution_key'),
                'decision_reference': ref_at(root, directory / 'decision.json'),
                'request_reference': ref_at(root, directory / 'request.json'),
                'classification_scope': 'proposal_or_engineering_not_economic_reject'})
    require(len(result) <= (64 if value['schema_version'] == PARENT_SCHEMA else 18), 'history_bound')
    return result


def material_context(root, policy):
    value, base = verify_child(root, policy)
    # Reuse the accepted projection verifier and exact original source custody;
    # this is explicit retained material, NOT a fabricated material-change event.
    from research_development_material_reopen import resolve
    origin = read(root, value['material_source_policy']) if value['schema_version'] == PARENT_SCHEMA else base
    proof = resolve(root, origin, value['material_descriptor'])
    b = proof['context']
    binding = {'schema_version': CONTEXT, 'request_contract': PROMPT,
        'envelope_reference': policy['delegated_allocation']['envelope'],
        'projection_reference': b['projection_reference'], 'authority_reference': b['authority_reference'],
        'material_fingerprint': b['material_fingerprint'],
        'material_role': 'REUSED_EXPOSED_INPUT_NOT_NEW_INFORMATION'}
    return binding, proof['projection']


def bind_context(root, policy, context):
    context = copy.deepcopy(context)
    inherited = inherited_feedback(root, policy)
    context['previous_proposals'] = inherited + context['previous_proposals']
    context['governed_material'], context['material_projection'] = material_context(root, policy)
    value, _ = verify_child(root, policy)
    context['feedback_projection_version'] = ('cross_allocation_feedback_v3_bounded_parent_v2'
        if value['schema_version'] == PARENT_SCHEMA else 'cross_allocation_feedback_v2')
    return context


def validate_context(root, policy, request, registry, for_admission=True):
    selected, projection = material_context(root, policy)
    context = request['context']
    if 'material_reopen' in context:
        from research_development_material_reopen import reconstruct, admission_authority
        material = reconstruct(root, policy, request)
        if for_admission:
            admission_authority(registry, material['context'])
        from research_development_supply import verify_material_predecessor
        verify_material_predecessor(root, policy, material)
        projection = material['projection']
        selected = dict(selected, projection_reference=copy.deepcopy(material['context']['projection_reference']),
                        authority_reference=copy.deepcopy(material['context']['authority_reference']),
                        material_fingerprint=material['context']['material_fingerprint'])
    require(context.get('governed_material') == selected and context.get('material_projection') == projection,
            'material_context_changed')
    inherited = inherited_feedback(root, policy)
    require(context.get('previous_proposals', [])[:len(inherited)] == inherited, 'feedback_not_carried')
    if for_admission:
        gate = registry.get('development_governance') or {}
        ref = policy['delegated_allocation']['envelope']
        require(gate.get('enabled') is True and {k: gate.get(k) for k in ('path', 'sha256')} == ref,
                'delegation_revoked')
        migration = policy['delegated_allocation'].get('worker_binding_migration')
        if migration is not None:
            require(gate.get('worker_binding_migration') == migration, 'worker_migration_revoked')
        require(policy.get('worker_identity') == desired_worker_identity(root)
                and policy.get('worker_version') == policy['worker_identity']['version'],
                'worker_migration_desired_identity_mismatch')


def recover_child_receipt(root, value, current, registry_bytes):
    from research_development_supply import frozen, rounds_at
    directory = child_path(root, value, current['delegated_allocation']['child_index']).parent
    receipt = directory / 'publication.json'
    if receipt.exists():
        saved = json.loads(receipt.read_bytes())
        transaction = directory / saved.get('transaction', '.')
        require(transaction.resolve().is_relative_to(directory.resolve()), 'transaction_path')
    else:
        transactions = [directory] + list((directory / 'transactions').glob('*'))
        require(len(transactions) <= 8, 'transaction_retry_bound')
        matches = [p for p in transactions if (p / 'registry-after.json').is_file()
                   and (p / 'registry-after.json').read_bytes() == registry_bytes]
        require(len(matches) == 1, 'child_receipt_recovery_foreign_registry')
        transaction = matches[0]
    require((transaction / 'allocation.json').is_file(), 'child_publication_intent_missing')
    intent = json.loads((transaction / 'allocation.json').read_bytes())
    before = (transaction / 'registry-before.json').read_bytes()
    after = (transaction / 'registry-after.json').read_bytes()
    old_registry = json.loads(before)
    old_ref = old_registry['development_supply']
    old_policy = read(root, {k: old_ref[k] for k in ('path', 'sha256')})
    expected_after = copy.deepcopy(old_registry)
    expected_after['development_supply'] = {'enabled': True, **ref_at(root, directory / 'policy.json')}
    require(encoded(expected_after) == after and old_ref.get('enabled') is True,
            'child_publication_unrelated_mutation')
    require(intent['program_state'] in QUIESCENT, 'child_publication_nonterminal')
    old_choose = decision(old_policy, rounds_at(root, old_policy), intent['program_state'], timestamp(old_policy['not_before']))
    expected_intent = make_intent(current, ref_at(root, directory / 'policy.json'), old_ref,
                                  old_choose, intent['program_state'], before, after)
    require(intent == expected_intent and old_choose['status'] == 'WAIT_BOUNDED_ALLOCATION_REVIEW',
            'child_publication_intent_changed')
    selected = json.loads(after)['development_supply']
    require(intent['registry_before_sha256'] == sha(before) and intent['registry_after_sha256'] == sha(after)
            and intent['policy'] == ref_at(root, directory / 'policy.json')
            and intent['envelope'] == current['delegated_allocation']['envelope']
            and intent['child_index'] == current['delegated_allocation']['child_index']
            and {k: selected[k] for k in ('path', 'sha256')} == intent['policy'], 'child_publication_binding')
    expected = encoded({'status': 'PUBLISHED', 'transaction': str(transaction.relative_to(directory)), **intent})
    if receipt.exists():
        require(receipt.read_bytes() == expected, 'child_publication_receipt_changed')
    else:
        require(registry_bytes == after, 'child_receipt_recovery_foreign_registry')
        frozen(receipt, expected)


def make_intent(policy, ref, old_ref, choose, program_state, before, after):
    binding = policy['delegated_allocation']
    return {'schema_version': 'delegated_child_publication_v1', 'envelope': binding['envelope'],
        'child_index': binding['child_index'], 'policy': ref, 'predecessor': old_ref,
        'predecessor_terminal': choose, 'program_state': program_state,
        'registry_before_sha256': sha(before), 'registry_after_sha256': sha(after),
        'reserved_worker_seconds': policy['resource_bound']['maximum_reserved_worker_seconds'],
        'economic_evidence': False, 'owner': 'existing_observer_candidate_bridge'}


def maybe_advance(root, now):
    """Called under supply lock; reuse admission lock for one registry CAS."""
    from research_development_supply import load, lock, checked, rounds_at, planning_rounds, frozen, replace_checked, REGISTRY, publish_state
    from research_program_controller import program_runtime
    registry = load(root / REGISTRY)
    gate = registry.get('development_governance') or {}
    if gate.get('enabled') is not True:
        return
    ref = {k: gate[k] for k in ('path', 'sha256')}
    current_ref = registry.get('development_supply') or {}
    if not current_ref.get('enabled'):
        return
    current = read(root, {k: current_ref[k] for k in ('path', 'sha256')})
    declaration = read(root, ref)
    # A retained old pool cannot govern a separately allocated successor. It
    # remains auditable but must not block or spend against the new allocation.
    belongs = (current.get('delegated_allocation', {}).get('envelope') == ref
               or {k: current_ref[k] for k in ('path', 'sha256')}
                  == declaration.get('predecessor_policy', declaration.get('base_policy')))
    if not belongs:
        return
    value, base = envelope(root, ref, now)
    with lock(root / '14_ledgers/.research_program_admission.lock'):
        before = (root / REGISTRY).read_bytes(); registry = json.loads(before)
        require(registry.get('development_governance') == gate, 'governance_cas')
        current_ref = registry['development_supply']
        require(current_ref.get('enabled') is True, 'current_disabled')
        current = load(checked(root, current_ref))
        same_envelope = current.get('delegated_allocation', {}).get('envelope') == ref
        if current.get('delegated_allocation') and same_envelope:
            verify_child(root, current)
            recover_child_receipt(root, value, current, before)
        active = [x for x in registry['programs'] if x.get('enabled')]
        require(len(active) == 1, 'program_owner_ambiguous')
        selection, evidence = program_runtime(load(checked(root, active[0])), root)
        rounds = rounds_at(root, current)
        rounds = planning_rounds(root, current, rounds)
        if rounds and rounds[-1].get('decision', {}).get('status') in {'EXECUTION_FAILURE', 'HONEST_ABSTAIN'}:
            return  # Exhaustion never turns a technical failure or material wait into a retry.
        choose = decision(current, rounds, selection['status'], now)
        if choose['status'] != 'WAIT_BOUNDED_ALLOCATION_REVIEW':
            return
        # A completed failed economic execution must be repaired, never silently retried.
        if selection['status'] not in QUIESCENT:
            return
        if value['schema_version'] == PARENT_SCHEMA and not same_envelope:
            require({k: current_ref[k] for k in ('path', 'sha256')} == value['predecessor_policy'],
                    'parent_transition_predecessor')
            verify_child(root, current)
            index = 1; history = list(value['history_policies'])
        elif current.get('delegated_allocation'):
            verify_child(root, current)
            require(current['delegated_allocation']['envelope'] == ref, 'different_envelope')
            index = current['delegated_allocation']['child_index'] + 1
            history = current['delegated_allocation']['prior_policies'] + [ref_at(root, checked(root, current_ref))]
        else:
            require(current == base and {k: current_ref[k] for k in ('path', 'sha256')} == value['base_policy'],
                    'wrong_predecessor')
            index = 1; history = list(value['history_policies'])
        if index > value['max_children']:
            return
        policy = make_bound_child(root, value, base, ref, index, history, gate.get('worker_binding_migration'))
        require(policy.get('worker_identity') == desired_worker_identity(root),
                'worker_migration_required_or_desired_identity_mismatch')
        validate_policy(policy, now)
        inherited_feedback(root, policy)
        material_context(root, policy)
        path = child_path(root, value, index)
        directory = path.parent
        require((root / REGISTRY).read_bytes() == before, 'governance_prewrite_cas')
        require(policy.get('worker_identity') == desired_worker_identity(root),
                'worker_migration_required_or_desired_identity_mismatch')
        frozen(path, encoded(policy))
        selected = {'enabled': True, **ref_at(root, path)}
        after = copy.deepcopy(registry); after['development_supply'] = selected
        intent = make_intent(policy, ref_at(root, path), current_ref, choose, selection['status'], before, encoded(after))
        transaction = directory
        if (directory / 'registry-before.json').exists() and (directory / 'registry-before.json').read_bytes() != before:
            # A crash before CAS reserved the SAME child. Retain that intent and
            # rebase only while the exact predecessor still owns the pointer.
            transaction = directory / 'transactions' / sha(before)
            require(len(list((directory / 'transactions').glob('*'))) < 7 or transaction.exists(),
                    'transaction_retry_bound')
        frozen(transaction / 'registry-before.json', before)
        frozen(transaction / 'registry-after.json', encoded(after))
        disposition = rounds[-1].get('decision', {}).get('planning_disposition') if rounds else None
        if disposition:
            frozen(transaction / 'predecessor-rejection-disposition.json', encoded(disposition))
        frozen(transaction / 'allocation.json', encoded(intent))
        require(policy.get('worker_identity') == desired_worker_identity(root),
                'worker_migration_desired_identity_changed_before_cas')
        replace_checked(root / REGISTRY, before, encoded(after))
        frozen(directory / 'publication.json', encoded({'status': 'PUBLISHED',
            'transaction': str(transaction.relative_to(directory)), **intent}))
        publish_state(root, policy, 'DELEGATED_CHILD_REGISTERED', allocation_reference=str(transaction / 'allocation.json'))


def verify_operational_policy(root, policy, registry, *, for_admission=True):
    from research_development_operational_allocation import verify_operational_policy as verify
    return verify(root, policy, registry, for_admission=for_admission)


def register_successor06(root, bindings, *, now=None):
    from research_development_operational_allocation import register_successor06 as register
    return register(root, bindings, now=now)
