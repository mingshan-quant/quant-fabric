"""Local freeze only. Exclusive creation; never stages or changes production."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
C = HERE.parent


def hashed(path):
    raw = path.read_bytes()
    return {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}


def frozen(name, value):
    raw = (json.dumps(value, sort_keys=True, indent=2)+'\n').encode()
    with (HERE/name).open('xb') as stream: stream.write(raw)
    return hashed(HERE/name)


def main():
    q = json.loads((HERE/'QUALIFICATION.json').read_bytes())
    if q['status'] != 'PASS' or not q['source_identity_stable']:
        raise ValueError('qualification_not_pass')
    for rel, pin in q['sources'].items():
        if hashed(HERE/rel) != pin: raise ValueError('qualified_source_changed:'+rel)
    for rel, pin in q['dependencies'].items():
        if hashed(HERE/rel) != pin: raise ValueError('qualified_dependency_changed:'+rel)
    frozen('DEPENDENCIES.json', {'schema_version': 'material_reopen_dependencies_v1',
        'paths_relative_to': 'material-reopen-r7', 'files': q['dependencies'],
        'native_mapping': 'May map exact pinned revision-01 files to sibling material-projection-r7/candidate via --material-candidate'})
    proof = subprocess.run([sys.executable, '-B', str(HERE/'verify_main_packet.py'),
            '--inputs', str(C/'material-r7-main'), '--material-candidate', str(C/'material-projection-r7/revision-01/candidate')],
            text=True, capture_output=True, timeout=30, check=True)
    frozen('MAIN_PACKET_PROOF.json', json.loads(proof.stdout))
    files = {str(p.relative_to(HERE)): hashed(p) for p in sorted(HERE.rglob('*'))
             if p.is_file() and '__pycache__' not in p.parts and p.name not in ('MANIFEST.json', 'DELIVERY.json')}
    manifest = {'schema_version': 'material_reopen_builder_delivery_v1',
        'at': datetime.now(timezone.utc).isoformat(), 'scope': 'CONTINUATION-01 material-reopen-r7',
        'files': files, 'preimages': {p.name:hashed(p) for p in (HERE/'preimage').glob('*.py')},
        'owned_deployment': {p.name:hashed(p) for p in (HERE/'candidate').glob('*.py')},
        'external_runtime_dependencies': {rel:pin for rel,pin in q['dependencies'].items() if rel.endswith('.py')},
        'production_writes': 0, 'model_calls': 0, 'economic_results': 0, 'independent_acceptance': 'NOT_SELF_ACCEPTED'}
    manifest_pin = frozen('MANIFEST.json', manifest)
    delivery = {'status': 'FROZEN_BUILDER_CANDIDATE_MAIN_NATIVE_QUALIFICATION_REQUIRED',
        'manifest': dict(path='MANIFEST.json', **manifest_pin),
        'qualification': dict(path='QUALIFICATION.json', **hashed(HERE/'QUALIFICATION.json')),
        'dependencies': dict(path='DEPENDENCIES.json', **hashed(HERE/'DEPENDENCIES.json')),
        'adapter': dict(path='main_adapter.py', **hashed(HERE/'main_adapter.py')),
        'transaction': dict(path='transaction.py', **hashed(HERE/'transaction.py')),
        'owned_runtime': manifest['owned_deployment'], 'preimages': manifest['preimages'],
        'tests_normal': 34, 'tests_optimized': 34,
        'authority': 'Main alone stages/deploys/selects; same immutable policy and budget',
        'actions': ['preview', 'apply --execute', 'replay --execute', 'rollback-preview', 'rollback --execute'],
        'rollback': 'Revoke descriptor admission, retain reserved-request reconstruction; no code or history restore',
        'remaining': ['Final Main successor descriptor', 'Main native qualification and source CAS',
                      'Normal observer/ingestion consumption', 'Scoped independent acceptance and consumption'],
        'service_restart': 'NOT_REQUESTED; Main scan shows fresh CLI consumers only',
        'production_writes': 0, 'model_calls': 0, 'economic_results': 0}
    receipt = frozen('DELIVERY.json', delivery)
    print(json.dumps({'delivery': receipt, 'manifest': manifest_pin, 'adapter': delivery['adapter']}))


if __name__ == '__main__':
    main()
