"""Retain actual baseline dependencies; changes must be explicit, never implicit drift."""
import hashlib
import json
from pathlib import Path
import tomllib
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

B=Path(__file__).resolve().parent
before=json.loads((B/'before.json').read_text())
project=tomllib.loads((B/'candidate/pyproject.toml').read_text())
assert project['project']['version']=='0.21.2'
old={canonicalize_name(n):v for n,v in before['installed_packages']}
new=dict(old,**{'hermes-agent':'0.21.2'})
for n,v in [('pytest','9.1.1'),('pytest-asyncio','1.3.0')]:
    if n not in new:new[n]=v
env=dict(python_version='3.11',python_full_version='3.11.15',sys_platform='linux',platform_system='Linux',platform_machine='x86_64',platform_release='Linux',extra='')
checks=[]
for raw in project['project']['dependencies']:
    r=Requirement(raw); applicable=not r.marker or r.marker.evaluate(env)
    version=new.get(canonicalize_name(r.name))
    checks.append(dict(requirement=raw,applicable=applicable,installed_version=version,satisfied=not applicable or bool(version and version in r.specifier)))
assert all(r['satisfied'] for r in checks),[r for r in checks if not r['satisfied']]
(B/'requirements.txt').write_text(''.join(n+'=='+v+'\n' for n,v in sorted(new.items()) if n!='hermes-agent'))
(B/'dependency-plan.json').write_text(json.dumps(dict(profile='baseline-preserving exact pins; not full upstream lock or all extras',
    baseline_commit=before['commit'],changes={k:[old.get(k),v] for k,v in new.items() if v!=old.get(k)},
    production_config_not_copied=True,checks=checks,requirements_sha256=hashlib.sha256((B/'requirements.txt').read_bytes()).hexdigest()),indent=2)+'\n')
print(json.dumps(dict(packages=len(new),changes={k:[old.get(k),v] for k,v in new.items() if v!=old.get(k)})))
