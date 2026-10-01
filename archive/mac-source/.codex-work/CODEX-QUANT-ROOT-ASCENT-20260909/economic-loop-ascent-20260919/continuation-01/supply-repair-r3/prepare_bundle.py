"""One-time local copying of exact reviewed test dependencies; never deploys."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
C = B.parent


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = source.read_bytes()
    if target.exists() and target.read_bytes() != raw:
        raise ValueError('dependency_already_different:' + str(target))
    if not target.exists():
        shutil.copyfile(source, target)
    return {'source': str(source), 'path': str(target.relative_to(B)),
            'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


if __name__ == '__main__':
    refs = []
    for name in ('artifact_rebind_template.py', 'research_development_materializer.py'):
        refs.append(copy(C / 'supply-frozen-r2' / name, B / 'dependencies' / name))
    refs.append(copy(C / 'source/10_scripts/deterministic_hypothesis_dsl.py',
                     B / 'dependencies/deterministic_hypothesis_dsl.py'))
    for name in ('test_contract.py', 'test_request_binding.py', 'test_profile_proof.py',
                 'test_materializer_settlement.py', 'test_publication.py', 'replay_child.py'):
        refs.append(copy(C / 'supply-tests' / name, B / 'existing-tests' / name))
    refs.append(copy(C / 'supply-inputs/template.json', B / 'fixtures/observation-template.json'))
    refs.append(copy(C / 'supply-inputs/policy.json', B / 'fixtures/retained-policy.json'))
    sys.path[:0] = [str(B / 'dependencies'), str(C / 'supply-materializer')]
    import fixture_inputs
    proposal, template, policy, parent = fixture_inputs.inputs()
    portable = {}
    for key, ref in template.items():
        source = Path(ref['path'])
        target = B / 'fixtures' / ref['sha256']
        copied = copy(source, target)
        if copied['sha256'] != ref['sha256']:
            raise ValueError('fixture_hash_changed')
        refs.append(copied)
        portable[key] = {'path': str(target.relative_to(B)), 'sha256': ref['sha256']}
    for name, obj in (('fixtures/inputs.json', [proposal, portable, policy, parent]),
                      ('dependency-custody.json', refs)):
        raw = (json.dumps(obj, sort_keys=True, indent=2) + '\n').encode()
        path = B / name
        if path.exists() and path.read_bytes() != raw:
            raise ValueError('dependency_metadata_changed')
        if not path.exists():
            with path.open('xb') as out:
                out.write(raw)
    print(json.dumps({'files': len(refs), 'bytes': sum(r['bytes'] for r in refs)}))
