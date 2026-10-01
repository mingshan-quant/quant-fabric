"""Seal official identity and calculate a baseline-preserving Linux dependency plan."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import tomllib
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

B=Path(__file__).resolve().parent
C=B/'candidate'
OLD='939e45c91d751fadd94dcd1b873ac3cb44846213'
NEW='345cd2b057a452236de401d3534b8502a7465e8d'
TAG='v2026.9.14'

def git(*args):
    return subprocess.check_output(['git','-C',str(C),*args],text=True).strip()

def save(name,value):
    (B/name).write_text(json.dumps(value,indent=2)+'\n')

if __name__=='__main__':
    assert git('rev-parse','HEAD')==NEW
    assert git('rev-parse',TAG+'^{}')==NEW
    assert not git('status','--porcelain','--untracked-files=no')
    release=json.loads((B/'official-release.json').read_text())
    assert release['release']['tag_name']==TAG and not release['release']['prerelease']
    files={p:hashlib.sha256((C/p).read_bytes()).hexdigest() for p in git('ls-files').splitlines()}
    save('provenance.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder_only':True,
         'tag':TAG,'tag_object':git('rev-parse',TAG),'commit':NEW,'baseline_commit':OLD,'tree':git('rev-parse','HEAD^{tree}'),
         'official_remote':'https://github.com/NousResearch/hermes-agent.git','source_files':files,
         'tag_signature_verified':False,'patches':[], 'production_mutation':False})
    old={canonicalize_name(n):v for n,v in json.loads((B/'hub-contracts.json').read_text())['installed_packages']}
    proj=tomllib.loads((C/'pyproject.toml').read_text())['project']
    lock=tomllib.loads((C/'uv.lock').read_text())
    locked={canonicalize_name(p['name']):p['version'] for p in lock['package']}
    target=dict(old);target['hermes-agent']=proj['version']
    env={'python_version':'3.11','python_full_version':'3.11.15','sys_platform':'linux','platform_system':'Linux',
         'platform_machine':'x86_64','platform_release':'Linux','extra':''}
    checks=[]
    for raw in proj['dependencies']:
        r=Requirement(raw);key=canonicalize_name(r.name)
        applies=not r.marker or r.marker.evaluate(env)
        version=target.get(key)
        if applies and (not version or version not in r.specifier):
            version=locked[key];assert version in r.specifier;target[key]=version
        checks.append({'requirement':raw,'applicable':applies,'target_version':version,'satisfied':not applies or bool(version and version in r.specifier)})
    assert all(c['satisfied'] for c in checks)
    (B/'requirements-linux.txt').write_text(''.join(n+'=='+v+'\n' for n,v in sorted(target.items()) if n!='hermes-agent'))
    save('dependency-plan.json',{'profile':'preserve actual Hub pins; add only unsatisfied core dependencies from official uv.lock',
        'not_all_extras':True,'checks':checks,'changes':{k:[old.get(k),v] for k,v in target.items() if v!=old.get(k)},
        'qq':'httpx core + existing aiohttp==3.14.3; no qq extra exists','python':'reuse 3.11.15 / SQLite 3.53.1; build a distinct venv at final absolute path',
        'requirements_sha256':hashlib.sha256((B/'requirements-linux.txt').read_bytes()).hexdigest()})
    changed=git('diff','--name-status',OLD,NEW).splitlines()
    save('source-delta.json',{'baseline':OLD,'candidate':NEW,'changed':changed,
        'focus_diff':git('diff',OLD,NEW,'--','plugins/model-providers/deepseek/__init__.py','cron/scheduler_script.py','hermes_state_common.py')})
    print(json.dumps({'commit':NEW,'files':len(files),'dependency_changes':{k:[old.get(k),v] for k,v in target.items() if v!=old.get(k)}}))
