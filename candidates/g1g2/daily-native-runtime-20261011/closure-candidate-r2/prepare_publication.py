"""Prepare only. Reuse original shared reader/CAS definition; no publication call."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LIVE = Path('/opt/quant-fabric/10_scripts')
sys.path.insert(0, str(HERE/'upgrade'))
import closure_upgrade as upgrade


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def prepare(live, definition):
    current = upgrade.capture_current(live)
    if (current['spec_id'] != definition['previous_spec_id'] or current['generation'] != 'new'
            or current['entry'] != definition['previous_wrapper_pin']
            or current['closure'] != definition['bridge_spec']['old']):
        raise ValueError('CURRENT_NOT_REVIEWED_PREIMAGE')
    shell = upgrade.p.read_pin(live/'daily_report_deliver_existing.sh', definition['shell_old_pin'])
    for name, pin in definition['bridge_spec']['new'].items():
        upgrade.p.read_pin(HERE/'candidate'/name, pin)
    spec = {'schema': 'quant-fabric/report-closure-upgrade/1',
            'task_id': definition['bridge_spec']['task_id'], 'scope': definition['bridge_spec']['scope'],
            'current': current, 'new': definition['bridge_spec']['new']}
    spec_id, _ = upgrade.validate(spec)
    if spec_id != definition['spec_id']:
        raise ValueError('NEW_SPEC_BINDING')
    return {'publication_spec': spec, 'shell_preimage_sha256': sha(shell),
            'status': 'SPEC_PREPARED_NOT_PUBLISHED', 'native_pm': 'REQUIRES_SEPARATE_ACTUAL_RECEIPT'}


def main():
    if len(sys.argv) != 1:
        raise ValueError('NO_ARGUMENTS')
    definition = json.loads((HERE/'DEFINITION.json').read_bytes())
    result = prepare(LIVE, definition)
    # Only the staged candidate directory is writable, never LIVE or its ledger.
    outputs = {'PREPARED_SPEC.json': result['publication_spec'], 'PREPARE_RECEIPT.json': result}
    if Path(__file__).absolute().parent != HERE or any((HERE/name).exists() or (HERE/name).is_symlink() for name in outputs):
        raise ValueError('PREPARE_CREATE_ONLY_OR_ALIAS')
    for name, value in outputs.items():
        with (HERE/name).open('xb') as stream:
            stream.write(upgrade.p.raw_json(value))
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
