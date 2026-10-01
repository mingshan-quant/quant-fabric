#!/usr/bin/env python3
"""Mechanically package owned proposed files; never installs or approves them."""
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def patch(before, after, target):
    return ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                      fromfile='a/' + target if before else '/dev/null', tofile='b/' + target))


targets = {
    'cache_maintenance.py': '10_scripts/cache_maintenance.py',
    'capacity_sampling.py': '10_scripts/capacity_sampling.py',
}
entry = '09_configs/hermes/scripts/maintenance_retention_v2.py'
additions = ''.join(patch('', (HERE / name).read_text(), target) for name, target in targets.items())
for base, label in (('maintenance_retention_v2.live.py', 'live'),
                    ('maintenance_retention_v2.proposed.py', 'audit-only-proposal')):
    body = patch((PARENT / base).read_text(), (HERE / 'maintenance_retention_v2.proposed.py').read_text(), entry)
    (HERE / ('automatic-retention-from-' + label + '.patch')).write_text(additions + body)

policy = {'schema': 'weekly-cache-policy-v1', 'enabled': False, 'approved_by_role': 'Main',
          'approved_unix': 0, 'expires_unix': 0,
          'engine_sha256': sha(HERE / 'cache_maintenance.py'),
          'identity': {'host': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                       'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'},
          'cache_classes': ['DNF_SOLV', 'DNF_SOLVX'],
          'recovery_reviewed': False, 'audit_cache_release': False}
(HERE / 'policy.example.json').write_text(json.dumps(policy, indent=2, sort_keys=True) + '\n')
files = sorted(p for p in HERE.iterdir() if p.is_file() and p.name != 'SHA256SUMS')
(HERE / 'SHA256SUMS').write_text(''.join(sha(p) + '  ' + p.name + '\n' for p in files))
print(json.dumps({'files': [p.name for p in files], 'engine_sha256': policy['engine_sha256'],
                  'patch_preimages': {label: sha(PARENT / name) for label, name in
                                     [('live', 'maintenance_retention_v2.live.py'),
                                      ('audit-only-proposal', 'maintenance_retention_v2.proposed.py')]},
                  'dependencies': {'capacity_guard': sha(PARENT / 'capacity_guard.py'),
                                   'shared_proof': 'main-reviewed installed pre_mutation_consumer_proof API'},
                  'approval': 'EXAMPLE_DISABLED_MAIN_REVIEW_REQUIRED'}, indent=2))
