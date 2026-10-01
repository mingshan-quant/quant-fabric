"""Bounded storage graph: metadata only, no credential content."""
import json
import sys
from pathlib import Path

C = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(C))
from context import run, save, stage_files

CODE = r'''
import datetime,json,os,subprocess,time
from pathlib import Path
R=Path('/opt/quant-fabric')
def command(args,timeout=35):
 try:
  p=subprocess.run(args,text=True,capture_output=True,timeout=timeout)
  return {'exit':p.returncode,'out':p.stdout,'err':p.stderr[:1000]}
 except subprocess.TimeoutExpired:return {'timeout':timeout}
def fs():
 s=os.statvfs(R)
 return {'total':s.f_blocks*s.f_frsize,'used':(s.f_blocks-s.f_bfree)*s.f_frsize,'available':s.f_bavail*s.f_frsize,'free_inodes':s.f_favail}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'capacity':fs(),
 'actions':'READ_ONLY','identity':'cloud-hub-01/i-j6c5p1lit9c8w4oq4wlr/cn-hongkong/47.239.19.85'}
out['du']={}
for p in ['/opt/quant-fabric','/root/.cache','/var/cache','/var/log','/opt/quant-fabric/06_services','/opt/quant-fabric/08_backups','/opt/quant-fabric/04_reports','/opt/quant-fabric/11_packages','/root/.local/share','/tmp','/var/tmp']:
 if Path(p).exists():out['du'][p]=command(['nice','-n','15','du','-x','--max-depth=1','-B1','--',p],30)
out['hermes_paths']=[{'path':str(p),'symlink':os.readlink(p) if p.is_symlink() else None} for p in (R/'06_services/hermes').iterdir()]
out['services']=command(['systemctl','show','hermes-gateway-cloud-hub.service','cloud-hub-api.service','cloud-hub-api-tls.service','-p','Id','-p','ActiveState','-p','MainPID','-p','NRestarts','-p','FragmentPath'])
out['service_units']=command(['systemctl','list-units','--all','--no-pager','--plain','--type=service'])
out['timers']=command(['systemctl','list-timers','--all','--no-pager'])
processes=[];deadline=time.monotonic()+8
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 if time.monotonic()>deadline:raise RuntimeError('process inventory incomplete')
 try:
  args=(p/'cmdline').read_bytes().split(b'\0')
  exe=os.readlink(p/'exe');cwd=os.readlink(p/'cwd')
  words=[x.decode(errors='replace') for x in args]
  paths=[x for x in words if x.startswith('/') and not any(y in x.lower() for y in ('secret','credential','token','key='))]
  processes.append({'pid':int(p.name),'exe':exe,'cwd':cwd,'path_args':paths[:8],
   'installer':any(x in ('pip','pip3','uv','dnf','yum','npm','conda') for x in (Path(w).name for w in words[:3]))})
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
out['processes']=processes
out['filesystem']=command(['findmnt','-J','-T',str(R),'-o','TARGET,SOURCE,FSTYPE,OPTIONS'])
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, limit=300)
    path = save('r48-continuation/capacity/inventory.json', result)
    stage_files([Path(__file__).resolve(), path])
    print(json.dumps({k:v for k,v in result.items() if k not in ('processes','service_units')}, indent=2))
