"""Generate exact baseline-preserving requirements and a source evidence manifest."""
import hashlib
import json
from pathlib import Path
import tomllib
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name as canonical

BASE = Path(__file__).resolve().parent
hub = json.loads((BASE / 'hub-before.json').read_text())
candidate = BASE / 'candidate'
project = tomllib.loads((candidate / 'pyproject.toml').read_text())
lock = tomllib.loads((candidate / 'uv.lock').read_text())
assert project['project']['version'] == '0.21.1'
assert hub['head']['stdout'] == '29112bef099274229cadff79cdff7bf7b99c4b77'
assert hub['status'] == {'rc': 0, 'stdout': ''}
old = {canonical(p['name']): p['version'] for p in hub['packages']}
new = dict(old, **{'hermes-agent': '0.21.1', 'nemo-relay': '0.8.3'})
(BASE / 'minimum-requirements.txt').write_text(''.join(
    f'{name}=={version}\n' for name, version in sorted(new.items()) if name != 'hermes-agent'))
(BASE / 'expected-packages.json').write_text(json.dumps(new, indent=2) + '\n')
env = dict(python_version='3.11', python_full_version='3.11.15', sys_platform='linux',
           platform_system='Linux', platform_machine='x86_64', platform_release='Linux', extra='')
checks = []
for raw in project['project']['dependencies']:
    req = Requirement(raw)
    applicable = not req.marker or req.marker.evaluate(env)
    version = new.get(canonical(req.name))
    checks.append(dict(requirement=raw, applicable=applicable, version=version,
                       satisfied=not applicable or bool(version and version in req.specifier)))
assert all(c['satisfied'] for c in checks)
locked = {canonical(p['name']): p['version'] for p in lock['package']}
relay = next(p for p in lock['package'] if p['name'] == 'nemo-relay')
wheel = next(w for w in relay['wheels'] if 'manylinux_2_17_x86_64' in w['url'])
report = {'profile': 'baseline-preserving, not upstream-locked',
          'changes': {k: [old[k], new[k]] for k in old if old[k] != new[k]},
          'candidate_lock_differences': {k: [v, locked.get(k)] for k, v in new.items() if v != locked.get(k)},
          'direct_requirements': checks, 'relay_wheel': wheel,
          'extras_policy': 'Preserve installed distributions; do not add adapters/providers or infer configuration.'}
(BASE / 'dependency-plan.json').write_text(json.dumps(report, indent=2) + '\n')
manifest = []
for p in sorted(candidate.rglob('*')):
    if p.is_file():
        data = p.read_bytes()
        manifest.append({'path': str(p.relative_to(candidate)), 'bytes': len(data),
                         'sha256': hashlib.sha256(data).hexdigest()})
(BASE / 'candidate-files.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({k: report[k] for k in ('profile', 'changes', 'candidate_lock_differences')}, indent=2))
print('SOURCE_FILES=' + str(len(manifest)))
