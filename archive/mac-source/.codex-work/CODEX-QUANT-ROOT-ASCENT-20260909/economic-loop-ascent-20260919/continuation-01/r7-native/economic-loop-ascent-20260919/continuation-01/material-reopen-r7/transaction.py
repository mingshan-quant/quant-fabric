"""Single registry-pointer transaction. Main holds existing owner locks.

Frozen before/after bytes are custody, never a blanket rollback instruction.
No policy creation, reservation, dispatch, model call or canonical write.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path

SCHEMA = 'research_material_selection_transaction_v1'


def require(ok, reason):
    if not ok:
        raise ValueError('material_selection:'+reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False)+'\n').encode()


def blob(raw):
    return {'sha256': sha(raw), 'base64': base64.b64encode(raw).decode()}


def unblob(value):
    raw = base64.b64decode(value['base64'], validate=True)
    require(sha(raw) == value['sha256'], 'plan_blob_hash')
    return raw


def build_plan(before, descriptor_reference, proof, pins):
    registry = json.loads(before)
    old = registry['development_supply']
    require(old.get('enabled') is True and old.get('material_reopen') != descriptor_reference,
            'new_selection_required')
    after = copy.deepcopy(registry)
    after['development_supply']['material_reopen'] = copy.deepcopy(descriptor_reference)
    plan = {'schema_version': SCHEMA, 'before': blob(before), 'after': blob(encoded(after)),
            'descriptor_reference': descriptor_reference, 'proof': proof, 'pins': pins}
    validate(plan, pins)
    return encoded(plan)


def validate(plan, pins):
    require(plan.get('schema_version') == SCHEMA and plan.get('pins') == pins, 'plan_identity')
    before, after = unblob(plan['before']), unblob(plan['after'])
    old, new = json.loads(before), json.loads(after)
    expected = copy.deepcopy(old)
    expected['development_supply']['material_reopen'] = plan['descriptor_reference']
    require(new == expected and new != old, 'only_material_pointer_may_change')
    require(old['development_supply'].get('enabled') is True, 'policy_not_enabled')
    ref = plan['descriptor_reference']
    require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'descriptor_reference')
    return before, after, old['development_supply'], new['development_supply']


def apply_or_recover(*, registry_path, transaction_dir, pins, frozen, replace_checked,
                     plan_raw=None, before_cas=None):
    """Recover the frozen plan before evaluating a fresh allocation or idle gate."""
    registry_path, transaction_dir = Path(registry_path), Path(transaction_dir)
    require(not (transaction_dir/'rollback-plan.json').exists(), 'rollback_started_apply_forbidden')
    plan_path = transaction_dir/'plan.json'
    if plan_path.exists():
        require(not plan_path.is_symlink(), 'plan_symlink')
        saved = plan_path.read_bytes()
        require(plan_raw is None or plan_raw == saved, 'competing_plan')
        plan_raw = saved
    require(plan_raw is not None, 'plan_required')
    plan = json.loads(plan_raw)
    before, after, old_ref, new_ref = validate(plan, pins)
    current = registry_path.read_bytes()
    require(not registry_path.is_symlink(), 'registry_symlink')
    current_ref = json.loads(current).get('development_supply')
    require(current == before or current_ref == new_ref, 'foreign_selection_or_authority_changed')
    frozen(plan_path, plan_raw)
    frozen(transaction_dir/'registry.preimage.json', before)
    frozen(transaction_dir/'selection-proof.json', encoded(plan['proof']))
    changed = False
    if current == before:
        require(before_cas is not None, 'fresh_pre_cas_check_required')
        before_cas(plan)
        replace_checked(registry_path, before, after)
        changed = True
    observed = registry_path.read_bytes()
    require(json.loads(observed).get('development_supply') == new_ref, 'selection_not_current')
    receipt = {'schema_version': SCHEMA, 'status': 'MATERIAL_POINTER_SELECTED_NO_DISPATCH',
               'plan_sha256': sha(plan_raw), 'descriptor_reference': plan['descriptor_reference'],
               'registry_before_sha256': sha(before), 'planned_registry_after_sha256': sha(after),
               'policy_unchanged': True, 'budget_unchanged': True, 'economic_acceptance': False}
    frozen(transaction_dir/'receipt.json', encoded(receipt))
    return {'receipt': receipt, 'cas_performed': changed, 'observed_registry_sha256': sha(observed),
            'later_registry_fields_preserved': observed != after}


def rollback(*, registry_path, transaction_dir, pins, target_request_exists, frozen, replace_checked,
             preview=False):
    """Close this descriptor's admission; keep reserved inputs and their reader.

    Do not restore old code/policy/rounds, even if nothing is reserved yet.
    Existing execution/result recovery continues under its frozen descriptor.
    """
    directory = Path(transaction_dir)
    plan_raw = (directory/'plan.json').read_bytes()
    plan = json.loads(plan_raw)
    _, _, _, new_ref = validate(plan, pins)
    revoked_ref = copy.deepcopy(new_ref)
    revoked = list(revoked_ref.get('material_reopen_revoked', []))
    selected_sha = plan['descriptor_reference']['sha256']
    require(selected_sha not in revoked, 'already_revoked_in_original_plan')
    revoked_ref['material_reopen_revoked'] = revoked+[selected_sha]
    path = Path(registry_path)
    require(not path.is_symlink(), 'registry_symlink')
    before = path.read_bytes(); value = json.loads(before)
    target = directory/'rollback-plan.json'
    if target.exists():
        require(not target.is_symlink(), 'rollback_plan_symlink')
        raw = target.read_bytes(); saved = json.loads(raw)
        require(saved['plan_sha256'] == sha(plan_raw) and saved['pins'] == pins, 'rollback_plan_identity')
        rb_before, rb_after = unblob(saved['before']), unblob(saved['after'])
        expected = json.loads(rb_before)
        require(expected['development_supply'] == new_ref, 'rollback_preimage_ref')
        expected['development_supply'] = revoked_ref
        require(expected == json.loads(rb_after), 'rollback_only_pointer')
        require(before == rb_before or value.get('development_supply') == revoked_ref, 'rollback_foreign_selection')
    else:
        require(value.get('development_supply') == new_ref, 'rollback_foreign_selection')
        value['development_supply'] = revoked_ref
        rb_before, rb_after = before, encoded(value)
        saved = {'plan_sha256': sha(plan_raw), 'pins': pins, 'before': blob(rb_before), 'after': blob(rb_after),
                 'reserved_request_preserved': bool(target_request_exists())}
        raw = encoded(saved)
    if preview:
        return {'status': 'ROLLBACK_PREVIEW_ONLY', 'plan_sha256': sha(raw), 'no_writes': True}
    frozen(target, raw)
    changed = False
    if before == rb_before:
        replace_checked(path, rb_before, rb_after); changed = True
    observed = path.read_bytes()
    require(json.loads(observed).get('development_supply') == revoked_ref, 'rollback_not_current')
    receipt = {'status': 'MATERIAL_ADMISSION_REVOKED_HISTORY_AND_RECONSTRUCTION_RETAINED', 'plan_sha256': sha(plan_raw),
               'rollback_plan_sha256': sha(raw), 'policy_and_history_unchanged': True,
               'request_preserved': saved['reserved_request_preserved'], 'code_rollback': False, 'refund': False}
    frozen(directory/'rollback-receipt.json', encoded(receipt))
    return {'receipt': receipt, 'cas_performed': changed, 'observed_registry_sha256': sha(observed)}
