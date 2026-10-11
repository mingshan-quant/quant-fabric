"""Pair only the actual Hermes scripts shell; original report lock is retained."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from targets import BASE, ShellTarget, shell_path, upgrade


def pair(live, definition, receipt, action):
    if action not in ('apply', 'restore'):
        raise ValueError('PAIR_ACTION')
    p = upgrade.p
    if receipt['definition_sha256'] != p.sha(p.raw_json(definition)):
        raise ValueError('PAIR_PREPARED_DEFINITION_CHANGED')
    spec = receipt['publication_spec']
    if upgrade.validate(spec)[0] != definition['spec_id'] or spec['new'] != definition['bridge_spec']['new']:
        raise ValueError('PAIR_PREPARED_SPEC_CHANGED')
    binding = receipt['shell_target_binding']
    if binding['preimage_pin'] != definition['shell_old_pin']:
        raise ValueError('PAIR_PREPARED_SHELL_PIN')
    desired_pin = definition['shell_new_pin' if action == 'apply' else 'shell_old_pin']
    source = BASE/('new.daily_report_deliver_existing.sh' if action == 'apply' else 'old.daily_report_deliver_existing.sh')
    desired = p.read_pin(source, desired_pin)
    target = ShellTarget(shell_path(live, definition))
    try:
        target.check(binding)
        with p.writer(p.control_path(live, definition['spec_id'])) as guard:
            current, _ = upgrade.current_unlocked(live)
            if current['target_lock_identity'] != p.target_lock_identity(guard) or current['target_lock_identity'] != spec['current']['target_lock_identity']:
                raise ValueError('PAIR_LOCK_BINDING')
            expected = definition['bridge_spec']['new' if action == 'apply' else 'old']
            allowed = {(definition['spec_id'], 'new')} if action == 'apply' else {(definition['spec_id'], 'old'), (definition['previous_spec_id'], 'new')}
            if (current['spec_id'], current['generation']) not in allowed or current['closure'] != expected:
                raise ValueError('PAIR_CLOSURE_NOT_REQUIRED_GENERATION')
            target.check(binding)
            raw, leaf = target.read()
            actual = upgrade.pin(raw)
            if actual not in (definition['shell_old_pin'], definition['shell_new_pin']):
                raise ValueError('PAIR_SHELL_CAS_CONFLICT')
            original = binding['preimage_file']
            if any(leaf[k] != original[k] for k in ('uid', 'gid', 'mode')):
                raise ValueError('PAIR_SHELL_OWNER_GROUP_MODE_CHANGED')
            if action == 'apply' and actual == definition['shell_old_pin'] and leaf != binding['preimage_file']:
                raise ValueError('PAIR_ORIGINAL_SHELL_OBJECT_CHANGED')
            if raw != desired:
                target.replace(desired, raw, binding, guard)
            pinned = target.capture(desired_pin)
            return {'status': 'REAL_SHELL_PAIRED_NOT_DELIVERY', 'action': action,
                    'target': str(target.path), 'closure_spec_id': current['spec_id'],
                    'generation': current['generation'], 'shell_pin': pinned['preimage_pin'],
                    'parent': pinned['parent']}
    finally:
        target.close()


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise ValueError('USAGE_APPLY_OR_RESTORE')
    definition = json.loads((HERE/'DEFINITION.json').read_bytes())
    receipt = json.loads((HERE/'PREPARE_RECEIPT.json').read_bytes())
    print(json.dumps(pair(Path('/opt/quant-fabric/10_scripts'), definition, receipt, sys.argv[1]), sort_keys=True))
