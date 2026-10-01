"""Pure unsigned future-child migration proposal; not an admission mechanism.

The accepted envelope and original make_child remain authoritative for limits.
This prepares exact review bytes only; Main must integrate an approved consumer.
"""
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
N = HERE.parents[1]
SOURCE_PINS = {
    'research_development_supply_contract.py': 'e9feb94df2c1edb226e0b7c751cbd69e3f400cb9a1bd6475c98d5cddb394acee',
    'research_development_governance.py': 'f212ed7d98b1ace41eff14ae1d2378109fdc2f10d153dc2f2338af5053d03462',
}


def require(ok, code):
    if not ok:
        raise ValueError('worker_binding_migration:' + code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


for name, pin in SOURCE_PINS.items():
    path = N/'candidate'/name
    require(sha(path.read_bytes()) == pin, 'accepted_source_drift')
    spec = importlib.util.spec_from_file_location(name[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

from research_development_supply_contract import encoded, digest, timestamp, validate_policy
from research_development_governance import make_child


def reference(value):
    require(isinstance(value, dict) and set(value) == {'path', 'sha256'}, 'reference_shape')
    require(isinstance(value['path'], str) and not Path(value['path']).is_absolute()
            and '..' not in Path(value['path']).parts and '\\' not in value['path'], 'reference_path')
    require(isinstance(value['sha256'], str) and re.fullmatch('[0-9a-f]{64}', value['sha256']), 'reference_hash')
    return copy.deepcopy(value)


def worker_identity(manifest):
    require(isinstance(manifest.get('worker_version'), str)
            and re.fullmatch('V1[.]1[.]23[.](131|132)', manifest['worker_version']), 'explicit_131_or_132')
    require(manifest.get('package_hash') == manifest.get('zip_sha256'), 'manifest_package_binding')
    value = {'version': manifest['worker_version'][1:], 'source_hash': manifest.get('source_hash'),
        'package_hash': manifest['package_hash'],
        'manifest_identity_hash': sha(json.dumps(manifest, sort_keys=True,
            separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode())}
    for key in ('source_hash', 'package_hash', 'manifest_identity_hash'):
        require(isinstance(value[key], str) and re.fullmatch('[0-9a-f]{64}', value[key]), 'target_identity')
    files = manifest.get('files')
    require(isinstance(files, list) and len({x['path'] for x in files}) == len(files), 'manifest_files')
    require({x['path']: x['sha256'] for x in files}.get('local_worker_client.py') == value['source_hash'],
            'manifest_client_binding')
    return value


def propose(*, envelope_raw, envelope_ref, base_raw, prior_children,
            target_manifest_raw, target_manifest_ref, last_child_index, now):
    """Prepare a review request only; no current-state or authority claims.

    prior_children is the exact immutable prefix [(reference, policy_bytes), ...].
    This first migration supports an unmigrated prefix. Later migrations must
    validate each prior child's own approved migration, never reinterpret it.
    """
    reference(envelope_ref); reference(target_manifest_ref)
    require(sha(envelope_raw) == envelope_ref['sha256'], 'envelope_raw_pin')
    value, base = json.loads(envelope_raw), json.loads(base_raw)
    require(value.get('schema_version') == 'research_development_delegation_v1', 'envelope_schema')
    require(sha(base_raw) == value['base_policy']['sha256'], 'base_raw_pin')
    require(value['no_refund'] is True and value['no_refill'] is True, 'immutable_charges')
    validate_policy(base, now)
    require(timestamp(value['expires_at']) == timestamp(base['expires_at']), 'expiry_binding')
    require(type(last_child_index) is int and 1 <= last_child_index < value['max_children'], 'remaining_child_required')
    require(len(prior_children) == last_child_index, 'complete_reserved_prefix_required')
    history = copy.deepcopy(value['history_policies'])
    preserved = []
    for index, (ref, raw) in enumerate(prior_children, 1):
        reference(ref)
        require(sha(raw) == ref['sha256'], 'prior_child_raw_pin')
        policy = json.loads(raw)
        require(policy == make_child(value, base, envelope_ref, index, history),
                'prior_child_requires_its_original_binding')
        require(ref['path'] == '11_packages/research_supply/'+policy['policy_id']+'/policy.json', 'prior_child_path')
        preserved.append(copy.deepcopy(ref))
        history.append(copy.deepcopy(ref))
    require(sha(target_manifest_raw) == target_manifest_ref['sha256'], 'target_manifest_raw_pin')
    manifest = json.loads(target_manifest_raw)
    identity = worker_identity(manifest)
    files = {x['path']: x['sha256'] for x in manifest['files']}
    profile = base['research_profile']
    require(files.get('qf_research_profile_guard.mjs') == profile['guard_sha256']
            and files.get('qf_research_profile_pins.json') == profile['pins_sha256'], 'research_profile_changed')
    require(profile['completion_policy']['contract'] == 'qf_structured_completion_v130', 'completion_contract')
    index = last_child_index + 1
    expected = make_child(value, base, envelope_ref, index, history)
    preview = copy.deepcopy(expected)
    preview['worker_identity'] = identity
    preview['worker_version'] = identity['version']
    require({k for k in expected if expected[k] != preview[k]} == {'worker_identity', 'worker_version'}, 'projection_scope')
    validate_policy(preview, now)
    reserved = last_child_index * expected['resource_bound']['maximum_reserved_worker_seconds']
    request = {'schema_version': 'proposed_future_child_worker_binding_migration_v1',
        'status': 'UNSIGNED_REVIEW_REQUEST_NOT_AUTHORITY_NOT_ADMISSIBLE',
        'original_envelope': envelope_ref, 'base_policy': value['base_policy'],
        'original_governance_decision': value['governance_decision'], 'owner_source': value['owner_source'],
        'preserved_child_prefix': preserved, 'first_eligible_child_index': index,
        'last_eligible_child_index': value['max_children'],
        'source_worker_identity': base['worker_identity'], 'target_worker_identity': identity,
        'target_manifest': target_manifest_ref,
        'allowed_policy_changes': ['worker_identity', 'worker_version'],
        'required_new_lineage_field': 'delegated_allocation.worker_binding_migration',
        'unchanged': {key: value[key] for key in ('caps', 'child_caps', 'max_children', 'old_charges',
            'expires_at', 'no_refund', 'no_refill', 'material_descriptor', 'history_policies')},
        'reservation_accounting': {'existing_child_reservations_worker_seconds': reserved,
            'remaining_child_reservations_worker_seconds': value['caps']['max_worker_seconds']-reserved,
            'accounting_scope': 'FULL_CHILD_RESERVATIONS_NOT_ACTUAL_MODEL_CALLS_OR_REFUND'},
        'required_before_admission': ['authenticate_exact_operational_Hermes_decision_for_this_request',
            'independent_engineering_acceptance_for_consumer_delta',
            'recheck_enabled_original_envelope_and_exact_registry_predecessor_under_existing_locks',
            'enumerate_exact_reserved_prefix_including_preCAS_orphans_no_reuse_or_reindex',
            'original_predecessor_program_quiescent_with_repaired_valid_outcome_not_partial',
            'no_inflight_or_unresolved_request_and_no_execution_failure_or_honest_abstain_bypass',
            'current_authenticated_worker_matches_exact_target_manifest_and_capabilities'],
        'deployment_performed': False, 'governance_approved': False, 'independent_acceptance': False,
        'new_allocation': False, 'budget_refund': False, 'economic_or_model_attempt': False}
    return {'request': request, 'request_sha256': digest(request),
        'next_child_preview_without_approval_binding': preview,
        'preview_is_not_admissible': True}


def prepare_local():
    env = N/'delegation-envelope.json'
    value = json.loads(env.read_bytes())
    base = N/'fresh/20260920T041628901830Z'/value['base_policy']['path']
    child = N/'preview-child-policy-ee3e008482f6d9bc.json'
    child_raw = child.read_bytes()
    child_doc = json.loads(child_raw)
    manifest = HERE.parent/'package131/stage-v131/local-worker-client_windows_v1_v131_manifest.json'
    env_ref = child_doc['delegated_allocation']['envelope']
    child_ref = {'path': '11_packages/research_supply/'+child_doc['policy_id']+'/policy.json', 'sha256': sha(child_raw)}
    # This is the accepted local cutoff, not a fresh claim about Hub inventory.
    proposal = propose(envelope_raw=env.read_bytes(), envelope_ref=env_ref, base_raw=base.read_bytes(),
        prior_children=[(child_ref, child_raw)], target_manifest_raw=manifest.read_bytes(),
        target_manifest_ref={'path': '11_packages/local-worker-client_windows_v1_manifest.json',
                             'sha256': sha(manifest.read_bytes())},
        last_child_index=1, now=datetime.now(timezone.utc))
    proposal['local_cutoff_only'] = True
    proposal['production_state_not_queried'] = True
    proposal['sources'] = {str(path): sha(path.read_bytes()) for path in
        (env, base, child, manifest, N/'governance-session/decision.json', N/'r9-accepted-readback.json',
         N/'candidate/research_development_governance.py', N/'candidate/research_development_supply.py',
         N/'candidate/research_development_supply_contract.py',
         N/'version-binding-correction/preimage/10_scripts/research_development_publication.py')}
    out = HERE/'unsigned-v131-migration-proposal.json'
    raw = encoded(proposal)
    if out.exists():
        require(out.read_bytes() == raw, 'immutable_output_conflict')
    else:
        with out.open('xb') as stream:
            stream.write(raw)
    return {'path': str(out), 'sha256': sha(raw), 'request_sha256': proposal['request_sha256'],
            'status': proposal['request']['status']}


if __name__ == '__main__':
    print(json.dumps(prepare_local(), sort_keys=True))
