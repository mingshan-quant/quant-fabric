#!/usr/bin/env python3
"""Verify preserved releases and this fixture suite, then freeze local hashes."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = Path(__file__).resolve().parent
PARENT = BASE.parent
sys.path.insert(0, str(PARENT / 'candidate'))
sys.path.insert(0, str(BASE / 'candidate'))
from autonomous_development_capacity import ENVELOPE
import research_governance_consumer as g


def write(name, value):
    (BASE / name).write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def main():
    preserved = {}
    for manifest in ('release/SHA256SUMS', 'handoff-20260909-0925/SHA256SUMS'):
        result = subprocess.run(['shasum', '-a', '256', '-c', manifest], cwd=PARENT,
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError('previous_frozen_release_changed:' + manifest)
        preserved[manifest] = 'HASH_VERIFIED_UNCHANGED'
    test = subprocess.run([sys.executable, str(BASE / 'test_capacity_route.py')], cwd=BASE,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'), stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, timeout=120)
    (BASE / 'TEST_OUTPUT.txt').write_text(test.stdout)
    if test.returncode:
        print(test.stdout)
        raise SystemExit(test.returncode)
    count = int(re.search(r'Ran (\d+) tests', test.stdout).group(1))
    patches = []
    for name in ('autonomous_development.py', 'research_artifact_revision_producer.py', 'observer_candidate_bridge.py'):
        directory = PARENT / ('handoff-20260909-0925/rebased' if name == 'observer_candidate_bridge.py' else 'candidate')
        before, after = (directory / name).read_text(), (BASE / 'candidate' / name).read_text()
        compile(after, name, 'exec')
        patch = ''.join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                        fromfile='a/' + name, tofile='b/' + name))
        if name == 'observer_candidate_bridge.py':
            (BASE / 'observer-capacity-only.patch').write_text(patch)
        else:
            patches.append(patch)
    (BASE / 'native-capacity-hooks.patch').write_text(''.join(patches))
    write('capacity_envelope.json', ENVELOPE)
    write('CAPACITY_ENVELOPE_ID.json', {'semantic_sha256': g.digest(ENVELOPE),
        'status': 'EXACT_DECLARATION_REQUIRES_REVIEWED_AUTHORITY_AND_SCOPE_HASH_BINDINGS'})
    template = g.read_json(PARENT / 'policy.template.json')
    template.update(enabled=False, capacity_envelope=ENVELOPE)
    write('policy.capacity.template.json', template)
    write('TEST_RESULTS.json', {'status': 'PASS', 'tests': count,
        'includes_previous_Main_suite_tests': 39, 'previous_releases': preserved,
        'model_transport': 'FIXTURE', 'worker_transport': 'FIXTURE', 'kernel_transport': 'FIXTURE',
        'native_capacity_evaluator': 'REAL_WITH_SYNTHETIC_STATVFS_AND_HISTORY',
        'actual_model_calls': 0, 'live_writes': 0, 'Main_shared_file_writes': 0,
        'recovered_seed_adapter': 'NOT_IMPLEMENTED_AWAIT_ORDINARY_BASELINE',
        'independent_acceptance': False})
    files = sorted(p for p in BASE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                   and p.name not in {'SHA256SUMS', 'RELEASE_ID.json'})
    manifest = ''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(BASE)}\n' for p in files)
    (BASE / 'SHA256SUMS').write_text(manifest)
    identity = {'status': 'FROZEN_STAGED_CAPACITY_SUPPLEMENT_NOT_DEPLOYED', 'tests': count,
        'files': len(files), 'manifest_sha256': hashlib.sha256(manifest.encode()).hexdigest(),
        'observer_patch_sha256': g.sha(BASE / 'observer-capacity-only.patch'),
        'native_patch_sha256': g.sha(BASE / 'native-capacity-hooks.patch'),
        'capacity_envelope_semantic_sha256': g.digest(ENVELOPE)}
    write('RELEASE_ID.json', identity)
    print(json.dumps(identity, indent=2))


if __name__ == '__main__':
    main()
