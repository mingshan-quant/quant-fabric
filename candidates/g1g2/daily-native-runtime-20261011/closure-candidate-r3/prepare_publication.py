"""Prepare original closure spec plus the exact foreign-parent shell binding."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from targets import BASE, ShellTarget, shell_path, upgrade

LIVE = Path('/opt/quant-fabric/10_scripts')


def prepare(live, definition):
    with upgrade.existing_reader(live) as guard:
        current, _ = upgrade.current_unlocked(live)
        if current['target_lock_identity'] != upgrade.p.target_lock_identity(guard):
            raise ValueError('PREPARE_LOCK_BINDING')
        if (current['spec_id'] != definition['previous_spec_id'] or current['generation'] != 'new'
                or current['entry'] != definition['previous_wrapper_pin']
                or current['closure'] != definition['bridge_spec']['old']):
            raise ValueError('CURRENT_NOT_REVIEWED_PREIMAGE')
        target = ShellTarget(shell_path(live, definition))
        try:
            binding = target.capture(definition['shell_old_pin'])
        finally:
            target.close()
    for name, pin in definition['bridge_spec']['new'].items():
        upgrade.p.read_pin(BASE/'candidate'/name, pin)
    spec = {'schema': 'quant-fabric/report-closure-upgrade/1',
            'task_id': definition['bridge_spec']['task_id'], 'scope': definition['bridge_spec']['scope'],
            'current': current, 'new': definition['bridge_spec']['new']}
    if upgrade.validate(spec)[0] != definition['spec_id']:
        raise ValueError('NEW_SPEC_BINDING')
    return {'publication_spec': spec, 'shell_target_binding': binding,
            'definition_sha256': upgrade.p.sha(upgrade.p.raw_json(definition)),
            'status': 'SPEC_AND_REAL_SHELL_PREPARED_NOT_PUBLISHED'}


def main():
    if len(sys.argv) != 1:
        raise ValueError('NO_ARGUMENTS')
    result = prepare(LIVE, json.loads((HERE/'DEFINITION.json').read_bytes()))
    outputs = {'PREPARED_SPEC.json': result['publication_spec'], 'PREPARE_RECEIPT.json': result}
    if Path(__file__).absolute().parent != HERE or any((HERE/n).exists() or (HERE/n).is_symlink() for n in outputs):
        raise ValueError('PREPARE_CREATE_ONLY_OR_ALIAS')
    for name, value in outputs.items():
        with (HERE/name).open('xb') as stream:
            stream.write(upgrade.p.raw_json(value))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
