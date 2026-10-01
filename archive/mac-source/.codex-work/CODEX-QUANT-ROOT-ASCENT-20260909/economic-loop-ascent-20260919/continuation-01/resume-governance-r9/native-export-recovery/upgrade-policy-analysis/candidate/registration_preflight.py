"""Read-only registration preflight; Main owns acceptance and the eventual CAS.

Use the context manager and perform Main's CAS only inside its lock lifetime.
The mandatory live checker must use Main's existing authenticated-runtime and
original-custody verification. A stored Builder receipt is not that checker.
"""
from contextlib import ExitStack, contextmanager
import fcntl
import json
from pathlib import Path

FROZEN_CONSUMER_SHA256 = 'f372159ed78ab83e5cc096cff72d4f015f7ae3f676caea0b9a919cbf6082e6ac'
REGISTRY = '09_configs/research_programs_v1.json'


def require(ok, reason):
    if not ok:
        raise ValueError('migration_registration_preflight:' + reason)


def inspect_locked(root, *, wrapper_ref, acceptance_ref, expected_delivery,
                   expected_event_id, expected_event_sha256, expected_request_sha256,
                   expected_decision_sha256, now, verify_live_conditions):
    """Caller must already hold the locks acquired by registration_preflight.

verify_live_conditions(root, target_identity, migration_request) must raise on
any failed live authentication/capability/original-custody condition and return
the exact authenticated identity. This helper neither supplies nor replaces it.
"""
    import research_development_governance as g
    import canonical_delivery_registry as canonical
    root = Path(root).resolve()
    require(callable(verify_live_conditions), 'existing_live_verifier_required')
    require(Path(canonical.ROOT).resolve() == root, 'canonical_root_scope')
    require(g.sha(Path(g.__file__).read_bytes()) == FROZEN_CONSUMER_SHA256
            and g.sha((root / '10_scripts/research_development_governance.py').read_bytes())
            == FROZEN_CONSUMER_SHA256, 'frozen_consumer_changed')
    before = (root / REGISTRY).read_bytes()
    registry = json.loads(before)
    gate = registry['development_governance']
    require(gate.get('enabled') is True and 'worker_binding_migration' not in gate,
            'migration_must_be_absent_and_enabled')
    require(set(expected_delivery) == {'delivery_id', 'delivery_identity',
            'manifest_sha256', 'active_root_sha256'}, 'exact_delivery_identity_required')
    acceptance = g.read(root, acceptance_ref)
    require((root / acceptance_ref['path']).is_relative_to(root / '15_hub_acceptance'),
            'acceptance_location')
    require(not canonical.acceptance_contract_errors(acceptance), 'native_acceptance_contract')
    require(all(acceptance.get(k) == v for k, v in expected_delivery.items()), 'acceptance_identity')
    manifest_path = Path(acceptance['manifest_path'])
    require(manifest_path.is_absolute() and manifest_path.resolve() == manifest_path
            and manifest_path.is_relative_to(root / '04_reports'), 'manifest_location')
    identity = canonical.manifest_identity(manifest_path, root_binding=canonical.root_sha256())
    require(all(identity.get(k) == v for k, v in expected_delivery.items()), 'current_manifest_identity')
    manifest = json.loads(manifest_path.read_bytes())
    require(not canonical.v9_r2_review_control_errors(acceptance, manifest, identity), 'native_review_controls')
    rows = canonical.read_jsonl(canonical.LEDGER)
    events = [row for row in rows if row.get('event_id') == expected_event_id]
    require(len(events) == 1 and g.digest(events[0]) == expected_event_sha256,
            'exact_registry_event')
    event = events[0]
    require(canonical.acceptance_already_consumed(acceptance, acceptance_ref['sha256'], events)
            and all(event.get(k) == v for k, v in expected_delivery.items())
            and event.get('canonical_decision') == acceptance['decision']
            and event.get('acceptance_evidence_path') == str(root / acceptance_ref['path'])
            and event.get('source') == 'signed_hub_acceptance_v3'
            and event.get('canonical_revalidation_required') is False, 'signed_acceptance_not_consumed')
    relevant = [r for r in rows if r.get('delivery_identity') == expected_delivery['delivery_identity']
                and r.get('event_type') != 'DELIVERY_NOTIFICATION_ACK']
    require(relevant and relevant[-1] == event, 'acceptance_superseded_or_revalidation_required')
    ref = {k: gate[k] for k in ('path', 'sha256')}
    value, base = g.envelope(root, ref, now)
    wrapper = g.read(root, wrapper_ref)
    require(wrapper['request_sha256'] == expected_request_sha256
            and wrapper['decision_reference']['sha256'] == expected_decision_sha256,
            'operational_review_pins')
    request = wrapper['request']
    index = request['first_eligible_child_index']
    require(type(index) is int and 2 <= index <= 3, 'future_child_index')
    history = list(value['history_policies'])
    prefix = []
    for i in range(1, index):
        path = g.child_path(root, value, i)
        child_ref = g.ref_at(root, path)
        child = g.read(root, child_ref)
        g.verify_child(root, child)
        prefix.append(child_ref)
        history.append(child_ref)
    require(prefix == request['preserved_child_prefix'], 'current_reserved_prefix')
    current = registry['development_supply']
    require(current.get('enabled') is True
            and {k: current[k] for k in ('path', 'sha256')} == prefix[-1], 'current_predecessor')
    for i in range(index, value['max_children'] + 1):
        require(not g.child_path(root, value, i).parent.exists(), 'future_child_or_orphan_exists')
    target = g.worker_migration(root, value, base, ref, index, history, wrapper_ref)
    require(target == g.desired_worker_identity(root), 'desired_runtime_changed')
    require(verify_live_conditions(root, target, request) == target, 'authenticated_runtime_or_custody')
    require((root / REGISTRY).read_bytes() == before, 'registry_changed')
    require(target == g.desired_worker_identity(root), 'desired_runtime_changed_after_live_check')
    require(canonical.read_jsonl(canonical.LEDGER) == rows, 'canonical_registry_changed')
    return {'status': 'PRECHECK_PASSED_NOT_REGISTRATION_OR_ACCEPTANCE',
            'registry_before_sha256': g.sha(before), 'migration_reference': wrapper_ref,
            'acceptance_reference': acceptance_ref, 'canonical_event_id': expected_event_id,
            'canonical_event_sha256': expected_event_sha256, 'target_worker_identity': target,
            'next_child_index': index, 'registered': False, 'tasks_created': 0}


@contextmanager
def registration_preflight(root, *, observer_lock=Path('/run/lock/quant-fabric-research-observer.lock'), **kwargs):
    """Existing lock files only. No mkdir, file creation, ledger write or dispatch."""
    root = Path(root).resolve()
    with ExitStack() as stack:
        for path in (Path(observer_lock), root / '14_ledgers/.research_program_admission.lock',
                     root / '14_ledgers/.research_development_supply.lock',
                     root / '14_ledgers/.canonical_delivery_registry.lock'):
            require(not path.is_symlink(), 'lock_symlink')
            stream = stack.enter_context(path.open('rb'))
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield inspect_locked(root, **kwargs)
