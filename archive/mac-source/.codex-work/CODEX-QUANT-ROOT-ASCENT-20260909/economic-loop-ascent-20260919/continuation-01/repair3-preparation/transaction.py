"""One repair3 registry transaction. Caller holds BOTH existing project locks.

No allocation construction, research evaluation, dispatch, network or lock owner.
Inject the existing atomic frozen/replace_checked helpers. Recovery consumes the
original durable plan, never a newly calculated policy or registry successor.
"""
import base64
import copy
import hashlib
import json
import re
from pathlib import Path

SCHEMA = 'repair3_registry_transaction_v1'
POLICY_ID = 'economic-loop-supply-c01-20260919-repair3'
OLD_ID = 'economic-loop-supply-c01-20260919-repair2'
OLD_SHA = '4fad455088b0fa9b13c4d57a62bd5e7b7cf8decb922f7967a57b0b1a1fe63fa5'
FILES = {'before': 'registry.preimage.json', 'after': 'registry.successor.json',
         'prepared': 'prepared.json', 'receipt': 'receipt.json'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, indent=2,
                       allow_nan=False) + '\n').encode()


def _pairs(items):
    out = {}
    for key, value in items:
        require(key not in out, 'DUPLICATE_JSON_KEY')
        out[key] = value
    return out


def load(raw):
    def invalid(_):
        raise ValueError('NONFINITE_JSON')
    value = json.loads(raw, object_pairs_hook=_pairs, parse_constant=invalid)
    require(isinstance(value, dict), 'JSON_OBJECT_REQUIRED')
    return value


def same(a, b):
    return encoded(a) == encoded(b)


def locations(registry_path, policy_path, transaction_dir):
    paths = {k: Path(v) for k, v in [('registry', registry_path), ('policy', policy_path),
                                    ('transaction', transaction_dir)]}
    require(all(p.is_absolute() and '..' not in p.parts for p in paths.values()), 'ABSOLUTE_PATHS_REQUIRED')
    root = paths['registry'].parent.parent
    require(paths['registry'] == root/'09_configs/research_programs_v1.json', 'REGISTRY_PATH_SCOPE')
    require(paths['policy'] == root/'11_packages/research_supply'/POLICY_ID/'policy.json', 'POLICY_PATH_SCOPE')
    require(root/'04_reports' in paths['transaction'].parents, 'TRANSACTION_PATH_SCOPE')
    require(len({str(p) for p in paths.values()}) == 3, 'PATH_COLLISION')
    return {k: str(v) for k, v in paths.items()}


def _pins(pins):
    require(isinstance(pins, dict), 'PINS_REQUIRED')
    for key in ('active_root_sha256', 'receiver_sha256'):
        require(isinstance(pins.get(key), str) and re.fullmatch('[0-9a-f]{64}', pins[key]),
                'PIN_REQUIRED_' + key)
    encoded(pins)


def _validate(blobs, paths):
    require(set(blobs) == {'before', 'after', 'prepared', 'receipt', 'policy'}, 'PLAN_BLOB_SET')
    before, after, prepared, receipt, policy = (load(blobs[k]) for k in
                                               ('before', 'after', 'prepared', 'receipt', 'policy'))
    old_ref = {'enabled': True, 'path': '11_packages/research_supply/' + OLD_ID + '/policy.json',
               'sha256': OLD_SHA}
    new_ref = {'enabled': True, 'path': '11_packages/research_supply/' + POLICY_ID + '/policy.json',
               'sha256': sha(blobs['policy'])}
    require(same(before.get('development_supply'), old_ref), 'PREIMAGE_POLICY_REFERENCE')
    expected = copy.deepcopy(before)
    expected['development_supply'] = new_ref
    require(same(after, expected), 'SUCCESSOR_CHANGED_UNRELATED_REGISTRY')
    require(prepared.get('status') == 'CANDIDATE_ONLY_NOT_ACTIVATED'
            and same(prepared.get('policy'), policy)
            and prepared.get('policy_file_sha256') == sha(blobs['policy']), 'PREPARED_POLICY_BINDING')
    policy_identity = sha(json.dumps(policy, ensure_ascii=True, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode())
    require(prepared.get('policy_identity_sha256') == policy_identity
            and receipt.get('policy_identity') == policy_identity, 'FINAL_POLICY_IDENTITY_BINDING')
    require(policy.get('policy_id') == POLICY_ID
            and same(prepared.get('budget_remaining'), {'proposals': 3, 'economic': 4, 'worker_seconds': 8100})
            and policy['budget']['max_proposals'] == 3
            and policy['budget']['max_economic_executions'] == 4
            and policy['resource_bound']['maximum_reserved_worker_seconds'] == 8100,
            'REPAIR3_ALLOCATION_CHANGED')
    require(receipt.get('status') == 'SAME_ALLOCATION_REPAIR3_ACTIVE'
            and same(receipt.get('old_policy'), old_ref)
            and same(receipt.get('new_policy'), new_ref)
            and receipt.get('registry_before_sha256') == sha(blobs['before'])
            and receipt.get('registry_after_sha256') == sha(blobs['after'])
            and receipt.get('reservation_refunded') is False
            and receipt.get('direct_dispatch') is False
            and receipt.get('economic_acceptance') is False
            and receipt.get('total_failed_reservations_retained') == 3
            and receipt.get('expiry_unchanged') == policy.get('expires_at') == prepared.get('expires_at'),
            'RECEIPT_BINDING')
    return new_ref


def build_plan(*, registry_path, policy_path, transaction_dir, before, after,
               prepared, receipt, policy, pins):
    """Pure: exact bytes in, immutable plan bytes out. Fresh checks are Main's."""
    paths = locations(registry_path, policy_path, transaction_dir)
    _pins(pins)
    blobs = dict(before=before, after=after, prepared=prepared, receipt=receipt, policy=policy)
    require(all(type(v) is bytes and len(v) <= 16 * 1024 * 1024 for v in blobs.values()), 'PLAN_BYTE_INPUT')
    _validate(blobs, paths)
    return encoded({'schema_version': SCHEMA, 'paths': paths, 'pins': copy.deepcopy(pins),
        'blobs': {k: {'sha256': sha(v), 'bytes': len(v), 'base64': base64.b64encode(v).decode('ascii')}
                  for k, v in blobs.items()}})


def _decode_plan(raw, paths, pins):
    value = load(raw)
    require(value.get('schema_version') == SCHEMA and same(value.get('paths'), paths), 'PLAN_PATH_OR_SCHEMA')
    require(same(value.get('pins'), pins), 'PLAN_ROOT_OR_RECEIVER_PINS_CHANGED')
    blobs = {}
    for key, entry in value['blobs'].items():
        blob = base64.b64decode(entry['base64'], validate=True)
        require(type(entry['bytes']) is int and entry['bytes'] == len(blob)
                and len(blob) <= 16 * 1024 * 1024 and sha(blob) == entry['sha256'], 'PLAN_CONTENT_HASH_' + key)
        blobs[key] = blob
    ref = _validate(blobs, paths)
    return blobs, ref


def _safe(path):
    # No aliases or symlinked ancestors may redirect the caller-bound locations.
    require(path.resolve(strict=False) == path and not path.is_symlink(), 'PATH_ALIAS_OR_SYMLINK')
    return path


def _existing(path, expected):
    _safe(path)
    if path.exists():
        require(path.is_file() and path.read_bytes() == expected, 'IMMUTABLE_CONFLICT_' + path.name)


def _registry_state(registry_path, policy_path, blobs, ref):
    current = _safe(registry_path).read_bytes()
    if current == blobs['before']:
        return 'PREIMAGE', current
    obj = load(current)
    require(same(obj.get('development_supply'), ref), 'FOREIGN_REGISTRY_REFERENCE_NO_OVERWRITE')
    require(_safe(policy_path).is_file() and policy_path.read_bytes() == blobs['policy'],
            'ACTIVE_POLICY_BYTES_MISMATCH')
    return 'APPLIED_EXACT' if current == blobs['after'] else 'APPLIED_WITH_LATER_REGISTRY_CHANGES', current


def apply_or_recover(*, registry_path, policy_path, transaction_dir, pins, frozen,
                     replace_checked, plan_raw=None, expected_plan_sha256=None):
    """Caller MUST hold observer + admission locks throughout, and verify pins.

    First invocation supplies build_plan output. Recovery may omit it: only the
    existing durable plan is consumed. Never call the allocation builder again.
    Optional expected_plan_sha256 strengthens caller's external custody binding.
    """
    paths = locations(registry_path, policy_path, transaction_dir)
    _pins(pins)
    registry_path, policy_path, transaction_dir = (Path(paths[k]) for k in ('registry', 'policy', 'transaction'))
    for path in (registry_path, policy_path, transaction_dir): _safe(path)
    plan_path = transaction_dir/'transaction-plan.json'
    _safe(plan_path)
    if plan_path.exists():
        durable_raw = plan_path.read_bytes()
        require(plan_raw is None or plan_raw == durable_raw, 'RECOVERY_PLAN_CHANGED')
    else:
        require(type(plan_raw) is bytes, 'NEW_TRANSACTION_REQUIRES_PLAN')
        # A killed atomic frozen() can leave only an unlinked first-plan temp.
        # It is not authoritative; preserve it and retry the same supplied plan.
        leftovers = list(transaction_dir.iterdir()) if transaction_dir.exists() else []
        require(all(p.name.startswith('.transaction-plan.json.') and p.is_file()
                    and not p.is_symlink() for p in leftovers),
                'UNPLANNED_PRIOR_MUTATIONS_REQUIRE_RECONCILIATION')
        durable_raw = plan_raw
    require(expected_plan_sha256 is None or sha(durable_raw) == expected_plan_sha256, 'PLAN_EXPECTED_HASH')
    blobs, ref = _decode_plan(durable_raw, paths, pins)
    # Reject conflicting frozen files/foreign current ownership before any write.
    for key, name in FILES.items(): _existing(transaction_dir/name, blobs[key])
    _existing(policy_path, blobs['policy'])
    state, _ = _registry_state(registry_path, policy_path, blobs, ref)
    if not plan_path.exists():
        require(state == 'PREIMAGE', 'FIRST_PLAN_REQUIRES_EXACT_PREIMAGE')
    require(not (state == 'PREIMAGE' and (transaction_dir/'receipt.json').exists()),
            'RECEIPT_EXISTS_BUT_REGISTRY_ROLLED_BACK')

    frozen(plan_path, durable_raw)  # The only prerequisite write; precedes all other mutations.
    for key in ('before', 'after', 'prepared'):
        frozen(transaction_dir/FILES[key], blobs[key])
    frozen(policy_path, blobs['policy'])
    state, current = _registry_state(registry_path, policy_path, blobs, ref)
    did_cas = False
    if state == 'PREIMAGE':
        replace_checked(registry_path, blobs['before'], blobs['after'])
        did_cas = True
    # If already applied, DO NOT CAS old registry snapshots over newer program state.
    state, current = _registry_state(registry_path, policy_path, blobs, ref)
    require(state != 'PREIMAGE', 'REGISTRY_NOT_APPLIED')
    frozen(transaction_dir/'receipt.json', blobs['receipt'])
    # Planned receipt describes original transition, not a newer registry snapshot.
    state, current = _registry_state(registry_path, policy_path, blobs, ref)
    require(state != 'PREIMAGE', 'POST_RECEIPT_REGISTRY_REVERTED')
    return {'status': 'TRANSACTION_APPLIED' if did_cas else 'TRANSACTION_ALREADY_APPLIED_RECONCILED',
        'plan_sha256': sha(durable_raw), 'receipt_sha256': sha(blobs['receipt']),
        'planned_registry_after_sha256': sha(blobs['after']), 'observed_registry_sha256': sha(current),
        'later_registry_changes_preserved': state == 'APPLIED_WITH_LATER_REGISTRY_CHANGES',
        'policy_sha256': sha(blobs['policy']), 'cas_performed': did_cas,
        'allocation_recomputed': False, 'reservation_refunded': False, 'direct_dispatch': False}
