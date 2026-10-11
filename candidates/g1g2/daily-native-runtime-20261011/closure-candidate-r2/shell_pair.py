"""Main-only paired shell CAS using the unchanged original report target lock."""
import json
import os
from pathlib import Path
import stat
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/'upgrade'))
import closure_upgrade as upgrade


def pair(live, definition, action):
    if action not in ('apply', 'restore'):
        raise ValueError('PAIR_ACTION')
    new_id = definition['spec_id']
    p = upgrade.p
    source = HERE/('new.daily_report_deliver_existing.sh' if action == 'apply' else 'old.daily_report_deliver_existing.sh')
    desired_pin = definition['shell_new_pin' if action == 'apply' else 'shell_old_pin']
    desired = p.read_pin(source, desired_pin)
    target = live/'daily_report_deliver_existing.sh'
    with p.writer(p.control_path(live, new_id)) as guard:
        current, _ = upgrade.current_unlocked(live)
        p.assert_target_lock(guard)
        if current['target_lock_identity'] != p.target_lock_identity(guard):
            raise ValueError('PAIR_LOCK_BINDING')
        required = definition['bridge_spec']['new' if action == 'apply' else 'old']
        allowed = {(new_id, 'new')} if action == 'apply' else {(new_id, 'old'), (definition['previous_spec_id'], 'new')}
        if (current['spec_id'], current['generation']) not in allowed or current['closure'] != required:
            raise ValueError('PAIR_CLOSURE_NOT_REQUIRED_GENERATION')
        raw = p.existing_bytes(target)
        actual = upgrade.pin(raw)
        if actual not in (definition['shell_old_pin'], definition['shell_new_pin']):
            raise ValueError('PAIR_SHELL_CAS_CONFLICT')
        info = target.stat()
        if info.st_uid != os.geteuid() or info.st_gid != os.getegid():
            raise ValueError('PAIR_OWNER_GROUP')
        if raw != desired:
            p.atomic(target, desired, expected=raw, mode=stat.S_IMODE(info.st_mode), guard=guard)
        return {'status': 'SHELL_PAIRED_NOT_DELIVERY', 'action': action,
                'closure_spec_id': current['spec_id'], 'generation': current['generation'],
                'shell_sha256': p.sha(p.read_pin(target, desired_pin))}


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise ValueError('USAGE_APPLY_OR_RESTORE')
    definition = json.loads((HERE/'DEFINITION.json').read_bytes())
    print(json.dumps(pair(Path('/opt/quant-fabric/10_scripts'), definition, sys.argv[1]), sort_keys=True))
