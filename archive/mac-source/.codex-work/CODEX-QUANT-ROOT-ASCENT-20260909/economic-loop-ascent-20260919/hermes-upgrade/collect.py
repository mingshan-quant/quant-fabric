"""Bounded, read-only Hub evidence. Never launches Hermes or copies credentials."""
import datetime
import importlib.util
import json
from pathlib import Path
import urllib.request

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", HERE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import datetime, hashlib, json, os, subprocess
from pathlib import Path
import yaml
R = Path('/opt/quant-fabric')
H = R/'06_services/hermes/hermes-agent'
def cmd(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=20)
 return {'rc':p.returncode,'stdout':p.stdout[:60000],'stderr':p.stderr[:1000]}
def meta(p):
 if not p.exists():return {'exists':False}
 s=p.stat();v={'bytes':s.st_size,'mtime':s.st_mtime,'symlink':p.is_symlink(),'realpath':str(p.resolve())}
 if p.is_file() and s.st_size<2000000:v['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
 return v
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'guard_passed':True,'root':str(H),'git':{}}
for key,args in {'head':['rev-parse','HEAD'],'describe':['describe','--tags','--always'],'status':['status','--porcelain','--untracked-files=no'],'diff_stat':['diff','--stat'],'diff_names':['diff','--name-only'],'tags':['tag','--points-at','HEAD']}.items():
 out['git'][key]=cmd(['git','--no-optional-locks','-C',str(H)]+args)
out['service']=cmd(['systemctl','show','hermes-gateway-cloud-hub.service','-p','Id','-p','ActiveState','-p','SubState','-p','MainPID','-p','NRestarts','-p','ExecMainStartTimestamp','-p','FragmentPath','-p','DropInPaths','-p','WorkingDirectory','-p','EnvironmentFiles'])
pid=int(next((x.split('=',1)[1] for x in out['service']['stdout'].splitlines() if x.startswith('MainPID=')),'0'))
if pid:
 p=Path('/proc')/str(pid)
 env=dict(v.split('=',1) for v in (p/'environ').read_bytes().decode().split('\0') if '=' in v)
 allowed=('HERMES_HOME','HERMES_PROFILE','VIRTUAL_ENV','PYTHONPATH','PATH','HERMES_MODEL','OPENAI_BASE_URL','HERMES_SKIP_GATEWAY_PREFLIGHT','HERMES_YOLO','HERMES_ALLOW_ALL','HERMES_DISABLE_APPROVALS')
 out['process']={'pid':pid,'exe':os.readlink(p/'exe'),'cwd':os.readlink(p/'cwd'),'environment':{k:env[k] for k in allowed if k in env},'env_names':sorted(k for k in env if any(t in k for t in ('HERMES','DEEPSEEK','QQ','GOOGLE','APPROV','API','MODEL')))}
 argv=(p/'cmdline').read_bytes().decode().split('\0')
 out['process']['argv_paths_and_flags']=[v for v in argv if v.startswith('/') or v in ('-m','gateway','run','hermes_cli.main') or (v.startswith('--') and '=' not in v)]
 home=Path(env.get('HERMES_HOME',str(R/'09_configs/hermes')))
else:home=R/'09_configs/hermes'
out['home']=str(home)
out['paths']={str(p):meta(p) for p in (H,H/'venv',H/'.venv',H/'hermes_cli/__init__.py',H/'pyproject.toml',H/'uv.lock',home/'config.yaml',home/'cron/jobs.json',home/'state.db')}
cfg=yaml.safe_load((home/'config.yaml').read_text()) or {}
out['config_top_keys']=sorted(cfg)
out['profile']={k:cfg.get(k) for k in ('model','provider','base_url','max_turns','reasoning_effort','terminal','toolsets','compression','session_reset','timezone') if k in cfg}
# Only leaf values that cannot carry account secrets are retained.
def safe_tree(v):
 if isinstance(v,dict):return {k:('[REDACTED_PRESENT]' if any(s in k.lower() for s in ('key','secret','token','password','authorization','cookie','allow_from','user_id','chat_id','app_id')) else safe_tree(x)) for k,x in v.items()}
 if isinstance(v,list):return [safe_tree(x) for x in v]
 return v
out['profile']=safe_tree(out['profile'])
for key in ('platforms','approvals','approval','security','mcp_servers','custom_providers','auxiliary'):
 if key in cfg:out[key]=safe_tree(cfg[key])
out['home_entries']=[{'name':p.name,'directory':p.is_dir(),'symlink':p.is_symlink()} for p in home.iterdir()]
jpath=home/'cron/jobs.json'
if jpath.exists():
 jobs=json.loads(jpath.read_text());jobs=jobs.get('jobs',[]) if isinstance(jobs,dict) else jobs
 out['jobs']=[{k:j.get(k) for k in ('id','name','enabled','paused','schedule','next_run_at','last_run_at','last_status','model','provider','profile','script','script_path','skill','skills') if k in j} for j in jobs]
 out['job_schema_keys']=sorted({k for j in jobs for k in j})
out['service_siblings']=[{'name':p.name,'directory':p.is_dir(),'symlink':p.is_symlink(),'realpath':str(p.resolve())} for p in H.parent.iterdir()]
out['systemd_references']=[]
for base in (Path('/etc/systemd/system'),Path('/root/.config/systemd/user')):
 if not base.exists():continue
 for p in list(base.glob('*.service'))+list(base.glob('*.service.d/*.conf')):
  if p.is_file() and p.stat().st_size<50000:
   raw=p.read_text(errors='replace')
   if 'hermes' in raw.lower():
    out['systemd_references'].append({'path':str(p),'sha256':hashlib.sha256(raw.encode()).hexdigest(),'directives':[l for l in raw.splitlines() if l.startswith(('ExecStart=','WorkingDirectory=','EnvironmentFile='))]})
out['load']=Path('/proc/loadavg').read_text().strip()
fs=os.statvfs(R);out['capacity']={'total':fs.f_blocks*fs.f_frsize,'available':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail}
print(json.dumps(out,ensure_ascii=False))
'''

def save(name, data):
    (HERE / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")

if __name__ == '__main__':
    data = context.run(CODE, 120)
    save('hub-inventory.json', data)
    req = urllib.request.Request('https://api.github.com/repos/NousResearch/hermes-agent/releases/latest', headers={'Accept':'application/vnd.github+json','User-Agent':'qf-hermes-upgrade-audit'})
    with urllib.request.urlopen(req, timeout=30) as response:
        release = json.load(response)
    assert not release['draft'] and not release['prerelease']
    save('official-release.json', {'retrieved_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':req.full_url,'release':release})
    print(json.dumps(data, ensure_ascii=False, indent=2))
