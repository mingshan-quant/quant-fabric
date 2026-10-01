"""Main-owned read-only identity/cold-import check. Never calls the observer."""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(root, expected):
    files = {}
    for reference in sorted((B / expected).glob('*.py')):
        target = root / '10_scripts' / reference.name
        actual = sha(target.read_bytes())
        if actual != sha(reference.read_bytes()):
            raise ValueError('deployed_identity:' + reference.name)
        files[reference.name] = {'path': str(target), 'sha256': actual}
    os.environ['QF_ROOT'] = str(root)
    sys.path.insert(0, str(root / '10_scripts'))
    for name in ('research_development_supply_contract', 'research_development_supply',
                 'research_development_publication'):
        module = importlib.import_module(name)
        if Path(module.__file__).resolve() != (root / '10_scripts' / (name + '.py')).resolve():
            raise ValueError('import_path:' + name)
    registry = root / '09_configs/research_programs_v1.json'
    raw = registry.read_bytes()
    value = json.loads(raw)
    active = [r for r in value['programs'] if r.get('enabled') is True]
    if len(active) != 1:
        raise ValueError('program_owner_count')
    state_path = root / '14_ledgers/research_development_supply_state.json'
    state = json.loads(state_path.read_bytes()) if state_path.exists() else {}
    return {'status': 'HASHES_AND_FRESH_IMPORT_PASS', 'variant': expected, 'files': files,
            'registry_sha256': sha(raw), 'active_program': active[0],
            'supply_policy': value.get('development_supply'),
            'last_supply_state': {k: state.get(k) for k in ('generated_at', 'policy_id', 'status')},
            'production_writes': 0, 'observer_called': False, 'paid_calls': 0,
            'proof_scope': 'fresh process import and read-only state, not running-process or live-chain acceptance'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--expected', choices=('candidate', 'preimage'), default='candidate')
    args = parser.parse_args()
    print(json.dumps(check(args.root.resolve(strict=True), args.expected), sort_keys=True))
