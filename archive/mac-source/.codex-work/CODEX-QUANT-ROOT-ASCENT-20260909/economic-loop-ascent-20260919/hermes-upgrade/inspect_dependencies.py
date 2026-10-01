"""Bounded exact-path dependency evidence; no purges, caches walks or token reads."""
import json
from collect import context, save

CODE=r'''
import datetime,hashlib,json,os,platform,re
from pathlib import Path
R=Path('/opt/quant-fabric');home=R/'09_configs/hermes';root=R/'06_services/hermes'
releases=[p for p in root.iterdir() if p.is_dir() and not p.is_symlink()]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_passed':True,'libc':platform.libc_ver(),'machine':platform.machine(),'static_scan':{'paths':[],'bytes':0,'capped':False},'release_references':{str(p):[] for p in releases}}
paths=[]
for base in (R/'10_scripts',home/'scripts',Path('/etc/systemd/system'),Path('/etc/cron.d')):
 if base.exists():paths += [p for p in base.iterdir() if p.is_file() and p.suffix in ('.py','.sh','.service','.timer','.conf','')]
paths += list(Path('/etc/systemd/system').glob('*.service.d/*.conf'))
paths += [Path('/etc/crontab'),Path('/var/spool/cron/root')]
for base in (R/'06_services/cloud-hub-api',*releases):
 paths += [base/'venv/pyvenv.cfg']+list(base.glob('venv/lib/python*/site-packages/*.pth'))
for p in paths:
 if not p.is_file() or p.stat().st_size>500000:continue
 if out['static_scan']['bytes']+p.stat().st_size>24000000:out['static_scan']['capped']=True;break
 raw=p.read_bytes();out['static_scan']['bytes']+=len(raw);out['static_scan']['paths'].append(str(p))
 for target in releases:
  if str(target).encode() in raw:out['release_references'][str(target)].append(str(p))
out['google_skill']={}
for base in (home/'skills/productivity/google-workspace',root/'hermes-agent/skills/productivity/google-workspace'):
 for rel in ('SKILL.md','scripts/google_api.py','scripts/setup.py'):
  p=base/rel
  if p.is_file():out['google_skill'][str(p)]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
out['google_credential_files']={}
for name in ('google_token.json','google_client_secret.json'):
 p=home/name
 out['google_credential_files'][name]={'exists':p.is_file(),'mode':oct(p.stat().st_mode&0o777) if p.exists() else None,'contents_read':False}
out['root_runtime_link']={}
p=Path('/root/.local/share/uv/python/cpython-3.11.15-linux-x86_64-gnu/bin/python3.11')
out['root_runtime_link']={'path':str(p),'exists':p.exists(),'realpath':str(p.resolve())}
print(json.dumps(out))
'''

if __name__=='__main__':
    data=context.run(CODE,90);save('hub-dependencies.json',data)
    data['static_scan']['files']=len(data['static_scan'].pop('paths'))
    print(json.dumps(data,indent=2))
