"""Identify current consumers separately from historical references."""
import json,sys
from pathlib import Path
C=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(C))
from context import run,save,stage_files
CODE=r'''
import datetime,hashlib,json,os,stat,time
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
targets=[str(x) for x in Path('/tmp').glob('qf-r9-*') if x.is_dir()]
targets += [str(R/'06_services/freqtrade'/n) for n in ('venv-2026.7-20260801T170712Z','freqtrade-2026.7-20260801T170712Z')]
targets += [str(R/'06_services/hermes/hermes-agent-v0.20.6-20260828T155000Z'),str(R/'08_backups/CODEX-HERMES-UPGRADE-AND-QUANT-FABRIC-DEEP-CLEAN-20260828/rollback/hermes-agent-v0.20.5-20260822T045623Z'),'/root/.cache/uv/simple-v24','/var/cache/dnf',str(D/'hermes-upgrade/cache')]
names={t:Path(t).name for t in targets}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'targets':targets,'process_hits':[],'symlink_hits':[],'reference_hits':[],'fixture_generators':[],'counts':{},'inaccessible':[]}
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  vals=[]
  for k in ('exe','cwd','root'):
   try:vals.append(os.readlink(p/k))
   except OSError:pass
  vals.extend(v.decode(errors='replace') for v in (p/'cmdline').read_bytes().split(b'\0'))
  vals.append((p/'maps').read_text(errors='replace'))
  for fd in (p/'fd').iterdir():
   try:vals.append(os.readlink(fd))
   except OSError:pass
  for t in targets:
   if any(t in s for s in vals):out['process_hits'].append({'pid':p.name,'target':t})
 except (FileNotFoundError,ProcessLookupError):pass
 except PermissionError:out['inaccessible'].append(str(p))
scan=[(R/'10_scripts','ACTIVE_CODE'),(R/'09_configs','ACTIVE_CONFIG'),(R/'01_registry','REGISTRY'),(R/'11_packages','PACKAGES'),(Path('/etc/systemd/system'),'SERVICE'),(Path('/etc/cron.d'),'CRON'),(Path('/var/spool/cron'),'CRON'),(Path('/root/.config/systemd'),'USER_SERVICE'),(R/'06_services','RUNTIME_LINKS'),(D,'HISTORY')]
deadline=time.monotonic()+100
for root,role in scan:
 count=0
 if not root.exists():continue
 for base,dirs,files in os.walk(root,followlinks=False):
  if time.monotonic()>deadline:raise RuntimeError('bounded consumer scan exceeded budget')
  dirs[:]=[d for d in dirs if d not in ('node_modules','.git','site-packages','__pycache__','cache','logs','sessions','tls','secrets','credentials')]
  for name in dirs+files:
   p=Path(base)/name
   if p.is_symlink():
    resolved=str(p.resolve())
    for t in targets:
     if resolved==t or resolved.startswith(t+'/'):out['symlink_hits'].append({'path':str(p),'target':t,'role':role})
  if role=='RUNTIME_LINKS':continue
  for name in files:
   p=Path(base)/name
   if p.is_symlink() or any(x in name.lower() for x in ('secret','credential','.env','token','.key','.pem','session','private.log')):continue
   if p.suffix not in ('.py','.sh','.json','.md','.txt','.toml','.service','.timer','.yaml','.yml','.ini','.conf',''):continue
   try:
    if p.stat().st_size>2000000:continue
    raw=p.read_bytes();s=raw.decode('utf-8');count+=1
   except (OSError,UnicodeError):continue
   matched=[t for t,n in names.items() if t in s or (role!='HISTORY' and n in s)]
   if matched:out['reference_hits'].append({'path':str(p),'role':role,'targets':matched,'sha256':hashlib.sha256(raw).hexdigest(),'lines':[{'number':i+1,'text':line[:350]} for i,line in enumerate(s.splitlines()) if any(t in line or names[t] in line for t in matched)][:12]})
   if p.suffix=='.py' and any(v in s for v in ('qf-r9-iso-','qf-r9-cas-','qf-r9-ctx-','qf-r9-r7-','qf-r9-p8-','qf-r9-tri-')):
    out['fixture_generators'].append({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'text':s[:45000]})
 out['counts'][str(root)]=count
out['fixture_files']={}
for t in targets:
 if not t.startswith('/tmp/'):continue
 files=[]
 for base,dirs,names2 in os.walk(t,followlinks=False):
  for name in names2:
   p=Path(base)/name;s=p.lstat()
   if p.suffix in ('.json','.sqlite3','.db') and (s.st_size>10000000 or len(files)<15):files.append({'path':str(p),'bytes':s.st_size})
 out['fixture_files'][t]=files[:35]
print(json.dumps(out))
'''
if __name__=='__main__':
 x=run(CODE,limit=180);p=save('r48-continuation/capacity/consumer-proof.json',x)
 stage_files([Path(__file__).resolve(),p])
 print(json.dumps({k:v for k,v in x.items() if k not in ('fixture_generators','fixture_files')},indent=2))
