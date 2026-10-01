"""No-delete, bounded dependency observations for package-download caches only."""
import json
import sys
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from context import run
CODE=r'''
import datetime,hashlib,json,os,subprocess,time
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'actions':'READ_ONLY_NO_DELETE_NO_CLEANUP_REPLAY','cache_candidates':[],'protected_runtimes':[]}
targets=[Path('/root/.cache/pip/http-v2'),Path('/root/.cache/pip/wheels'),Path('/root/.cache/uv/simple-v18'),Path('/root/.cache/uv/wheels-v5')]
for p in targets:
 item={'path':str(p),'exists':p.exists(),'classification':'REGENERABLE_PACKAGE_DOWNLOAD_CACHE',
       'decision':'CANDIDATE_ONLY_NOT_PURGE_APPROVED','current_consumer_proof':'BOUNDED_PROCESS_OPEN_FD_AND_MAPS_OBSERVATION_ONLY'}
 if p.exists() and not p.is_symlink():
  try:
   v=subprocess.run(['du','-s','-B1','--',str(p)],text=True,capture_output=True,timeout=8)
   item.update(du_exit=v.returncode,allocated_bytes=int(v.stdout.split()[0]) if v.returncode==0 else None)
  except subprocess.TimeoutExpired:item['size_gap']='BOUNDED_DU_TIMEOUT'
 else:item['allocated_bytes']=0 if not p.exists() else None
 out['cache_candidates'].append(item)
deadline=time.monotonic()+5;hits=[];denied=0;processes=0;complete=True
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 if time.monotonic()>deadline:complete=False;break
 processes+=1
 try:
  paths=[]
  for key in ('exe','cwd'):
   try:paths.append(str((proc/key).resolve(strict=True)))
   except OSError:pass
  for fd in (proc/'fd').iterdir():
   try:paths.append(os.readlink(fd))
   except OSError:pass
  maps=(proc/'maps').read_text(errors='replace')
  for p in targets:
   if any(v==str(p) or v.startswith(str(p)+'/') for v in paths) or str(p)+'/' in maps:
    hits.append({'pid':proc.name,'candidate':str(p)})
 except (OSError,PermissionError):denied+=1
out['process_probe']={'complete':complete,'processes':processes,'unreadable_or_exited':denied,'hits':hits}
for name,role in [('hermes-agent-v0.21.2-939e45c91d75-20260912','SOLE_RUNNABLE_ROLLBACK_KEEP'),
 ('hermes-agent-v0.21.3-345cd2b057a45-20260919','CURRENT_KEEP'),
 ('hermes-agent-v0.21.0-20260902T003000+0800','ALREADY_ARCHIVED_NO_REPEAT'),
 ('hermes-agent-v0.21.1-2237be355906-20260909','ALREADY_ARCHIVED_NO_REPEAT')]:
 p=R/'06_services/hermes'/name
 out['protected_runtimes'].append({'path':str(p),'exists':p.exists(),'role':role})
out['current_link']=str((R/'06_services/hermes/hermes-agent').resolve())
out['python_link']=str((R/'06_services/hermes/hermes-agent/venv/bin/python').resolve())
fs=os.statvfs(R);out['capacity']={'total_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize,
 'used_bytes':(fs.f_blocks-fs.f_bfree)*fs.f_frsize,'free_inodes':fs.f_favail}
out['remaining_preconditions']=['main must verify no concurrent package installer and acquire maintenance exclusion',
 'recheck exact target inode, links, file manifest and current open descriptors before any deletion',
 'do not include /root/.local/share/uv interpreters or archive-v0 runtime-linked wheels',
 'package download availability/rebuild proof and retained recovery dependencies remain required',
 'net reclaimed space must be measured after action; this read-only audit reclaimed zero bytes']
print(json.dumps(out))
'''
out=run(CODE,limit=65)
with (BASE/'optional-cleanup-audit.json').open('x') as f:json.dump(out,f,indent=2)
print(json.dumps(out,indent=2))
