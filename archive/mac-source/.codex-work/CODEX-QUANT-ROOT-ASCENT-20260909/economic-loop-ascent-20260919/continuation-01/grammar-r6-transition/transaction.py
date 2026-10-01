"""Repair4 validation specialization of the pinned existing transaction engine.

Durability, CAS and recovery code are reused byte-for-byte, in a private module.
Only allocation/schema validation and fixed successor paths are specialized.
"""
import copy
import transition as t

engine = t.pinned_module('repair4_transaction_engine', t.HERE.parent/'repair3-preparation/transaction.py',
                        '57d1de82e685a146779519f3d8d4ab5530521d5939b15abbe8e9c73d5c456e95')
engine.SCHEMA = 'repair4_registry_transaction_v1'
engine.POLICY_ID, engine.OLD_ID, engine.OLD_SHA = t.NEW, t.OLD, t.OLD_SHA


def validate(blobs, paths):
    t.require(set(blobs) == {'before', 'after', 'prepared', 'receipt', 'policy'}, 'PLAN_BLOB_SET')
    before, after, prepared, receipt, policy = (t.load(blobs[k]) for k in
                                               ('before', 'after', 'prepared', 'receipt', 'policy'))
    ref = before.get('development_supply')
    held_ref = (prepared.get('hold_proof') or {}).get('held_reference')
    t.require(t.same(ref, t.old_ref()) or (isinstance(held_ref, dict) and t.same(ref, held_ref)
              and {k: v for k, v in held_ref.items() if k != 'engineering_hold_reference'} == t.old_ref(False)),
              'PREIMAGE_POLICY_REFERENCE')
    if ref['enabled'] is False:
        t.require(isinstance(prepared.get('hold_proof'), dict)
                  and len(prepared['hold_proof'].get('sha256', '')) == 64, 'AUDITED_HOLD_REQUIRED')
    new_ref = {'enabled': True, 'path': f'11_packages/research_supply/{t.NEW}/policy.json',
               'sha256': t.sha(blobs['policy'])}
    expected = copy.deepcopy(before); expected['development_supply'] = new_ref
    t.require(t.same(after, expected), 'SUCCESSOR_CHANGED_UNRELATED_REGISTRY')
    t.require(t.same(policy, t.successor(prepared['predecessor_policy'])), 'EXACT_SUCCESSOR_POLICY')
    t.require(prepared['status'] == 'CANDIDATE_ONLY_NOT_ACTIVATED'
              and t.same(prepared['policy'], policy)
              and prepared['policy_file_sha256'] == t.sha(blobs['policy'])
              and prepared['policy_identity_sha256'] == t.digest(policy)
              and prepared['budget_remaining'] == t.REMAINING
              and prepared['registry_before_sha256'] == t.sha(blobs['before']), 'PREPARED_POLICY_BINDING')
    t.require(receipt['status'] == 'SAME_ALLOCATION_REPAIR4_ACTIVE'
              and t.same(receipt['old_policy'], ref) and t.same(receipt['new_policy'], new_ref)
              and receipt['registry_before_sha256'] == t.sha(blobs['before'])
              and receipt['registry_after_sha256'] == t.sha(blobs['after'])
              and receipt['policy_identity'] == t.digest(policy)
              and receipt['reservation_refunded'] is False
              and receipt['total_reserved_proposals_retained'] == 4
              and receipt['direct_dispatch'] is False and receipt['economic_acceptance'] is False
              and receipt['expiry_unchanged'] == policy['expires_at'] == prepared['expires_at'],
              'RECEIPT_BINDING')
    return new_ref


engine._validate = validate
build_plan = engine.build_plan
apply_or_recover = engine.apply_or_recover


def rollback_reference(current_raw, prepared, successor_requests_empty):
    """Pure scoped rollback fixture/plan; never restore the whole old registry.

Caller must verify under both locks that no successor reservation or publication
exists. A consumed successor cannot be rolled back to replenish allowance.
"""
    t.require(successor_requests_empty is True, 'ROLLBACK_CONSUMED_OR_UNKNOWN')
    current = t.load(current_raw)
    expected = {'enabled': True, 'path': f'11_packages/research_supply/{t.NEW}/policy.json',
                'sha256': prepared['policy_file_sha256']}
    t.require(t.same(current.get('development_supply'), expected), 'ROLLBACK_FOREIGN_REFERENCE')
    current['development_supply'] = (prepared.get('hold_proof') or {}).get('held_reference', t.old_ref())
    return t.encoded(current)
