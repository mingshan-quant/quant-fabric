"""Collect only named non-secret source files, allowlisted state and dependencies."""
import json
from collect import HERE, context, save

CODE=r'''
import ast, datetime, hashlib, importlib.metadata as md, json, os, re, sqlite3, subprocess, sys
from pathlib import Path
import yaml
R=Path('/opt/quant-fabric');H=R/'06_services/hermes/hermes-agent';home=R/'09_configs/hermes'
def info(p):
 s=p.stat();return {'bytes':s.st_size,'mtime':s.st_mtime,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_passed':True,'python':sys.version,'sqlite':sqlite3.sqlite_version,
     'installed_packages':sorted((d.metadata['Name'],d.version) for d in md.distributions()),'sources':{}}
paths=[R/'10_scripts/hermes_gateway_cloud_hub_run.sh',Path('/etc/systemd/system/hermes-gateway-cloud-hub.service.d/10-killmode-process.conf')]
paths += [p for d in ('hooks','plugins','bin') if (home/d).is_dir() for p in (home/d).glob('*') if p.suffix in ('.py','.sh','.json','.yaml') and 'secret' not in p.name and 'token' not in p.name]
paths += [p for p in H.glob('venv/lib/python*/site-packages/*.pth')]
paths += [p for p in H.glob('venv/lib/python*/site-packages/*customize.py')]
paths += [home/'scripts/model_routing_v6_hourly.sh']
for p in paths:
 if p.is_file() and p.stat().st_size<150000:
  raw=p.read_text(); assert not re.search(r'\bsk-[A-Za-z0-9_-]{16,}',raw),'secret-like source refused'
  out['sources'][str(p)]={**info(p),'text':raw}
out['entrypoint']=(H/'venv/bin/hermes').read_text().splitlines()[:3]
out['venv_cfg']=(H/'venv/pyvenv.cfg').read_text()
out['git_untracked']=subprocess.check_output(['git','--no-optional-locks','-C',str(H),'ls-files','--others','--exclude-standard','--',':!venv',':!node_modules'],text=True,timeout=20)[:10000]
state=json.loads((home/'gateway_state.json').read_text())
out['gateway_state']={k:state.get(k) for k in ('pid','gateway_state','active_agents','updated_at','code_sha','code_version','started_at')}
out['gateway_state']['platforms']={k:{f:v.get(f) for f in ('state','needs_attention','error_code','connected')} for k,v in state.get('platforms',{}).items()}
out['services']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','hermes-dashboard-cloud-hub.service','-p','Id','-p','MainPID','-p','ActiveState','-p','SubState','-p','NRestarts','-p','KillMode','-p','ControlGroup'],text=True)
cfg=yaml.safe_load((home/'config.yaml').read_text())
out['config_contract']={k:cfg.get(k) for k in ('model','agent','cron','hooks_auto_accept','command_allowlist','memory','skills','fallback_providers')}
out['asset_metadata']={}
for rel in ('SOUL.md','memories/MEMORY.md','memories/USER.md','protected_ledgers.json','notification_policy.json'):
 p=home/rel
 if p.is_file():out['asset_metadata'][rel]=info(p)
out['skill_names']=[p.name for p in (home/'skills').iterdir() if p.is_dir()]
out['hook_entries']=[]
for p in (home/'hooks').glob('*/*'):
 if p.is_file() and p.stat().st_size<150000:
  out['hook_entries'].append({'path':str(p),**info(p)})
jobs=json.loads((home/'cron/jobs.json').read_text())['jobs']
out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','no_agent','script','profile','model','provider','base_url','model_snapshot','provider_snapshot','deliver','last_status','last_run_at')} for j in jobs]
out['interfaces']=[]
for j in jobs:
 name=j.get('script')
 if not name:continue
 p=Path(name) if name.startswith('/') else home/'scripts'/name
 row={'job':j['id'],'path':str(p),'exists':p.is_file(),'enabled':j.get('enabled')}
 if p.is_file() and p.stat().st_size<300000:
  raw=p.read_text(errors='replace');row.update(info(p))
  row['hermes_paths']=sorted(set(re.findall(r'/opt/quant-fabric/06_services/[^\s\x22\x27;]+',raw)))
  if p.suffix=='.py':
   try:
    tree=ast.parse(raw);row['imports']=[n.module for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)]+[x.name for n in ast.walk(tree) if isinstance(n,ast.Import) for x in n.names]
   except SyntaxError:row['syntax']='invalid'
 out['interfaces'].append(row)
out['process_references']=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  cwd=os.readlink(p/'cwd');exe=os.readlink(p/'exe');matches=[]
  for v in (cwd,exe):
   if '/06_services/hermes/' in v or '/06_services/python/' in v:matches.append(v)
  for fd in (p/'fd').iterdir():
   try:v=os.readlink(fd)
   except OSError:continue
   if any(s in v for s in ('/06_services/hermes/','/06_services/python/','/09_configs/hermes/')):matches.append(v)
  if matches:out['process_references'].append({'pid':int(p.name),'cwd':cwd,'exe':exe,'references':sorted(set(matches))[:80]})
 except (OSError,PermissionError):pass
out['release_sizes']={}
for p in H.parent.iterdir():
 if p.is_dir() and not p.is_symlink():
  r=subprocess.run(['du','-sx','-B1',str(p)],capture_output=True,text=True,timeout=20)
  out['release_sizes'][str(p)]={'rc':r.returncode,'bytes':int(r.stdout.split()[0]) if r.returncode==0 else None}
out['cache_sizes']={}
for p in (Path('/root/.cache/uv'),home/'state.db',home/'state.db-wal',home/'kanban.db'):
 if p.is_file():out['cache_sizes'][str(p)]=p.stat().st_size
print(json.dumps(out,ensure_ascii=False))
'''

if __name__=='__main__':
    data=context.run(CODE,120)
    save('hub-contracts.json',data)
    for path, record in data['sources'].items():
        p=HERE/'hub-source'/path.lstrip('/')
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(record['text'])
    print(json.dumps({k:v for k,v in data.items() if k not in ('sources','installed_packages','skill_names','jobs','process_references','interfaces')},ensure_ascii=False,indent=2))
