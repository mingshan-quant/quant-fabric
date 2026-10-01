"""RETIRED: context.run() selects a now-missing Hub interpreter. No SSH allowed.

No DB queries, credential-file reads, process-environment reads, Hermes CLI,
service operations, tests, retries, or remote writes. This is an inventory,
not a quiescence/acceptance gate and not a custom-adapter compatibility verdict.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
B = Path(__file__).resolve().parent
CONTEXT = B.parents[1] / "economic-loop-ascent-20260919/continuation-01/context.py"

CODE = r'''
import ast,datetime,hashlib,json,os,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric');L=R/'06_services/hermes/hermes-agent'
H=R/'09_configs/hermes';unit='hermes-gateway-cloud-hub.service'
def command(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=10)
 if p.returncode:raise RuntimeError('Read-only command failed: '+args[0])
 if len(p.stdout)>65536:raise RuntimeError('Read output cap')
 return p.stdout.strip()
def service():
 keys=('Id','ActiveState','SubState','MainPID','NRestarts','ExecMainStartTimestamp','WorkingDirectory',
       'FragmentPath','DropInPaths','EnvironmentFiles','KillMode','MemoryMax','MemoryHigh','TasksMax','ControlGroup')
 return dict(line.split('=',1) for line in command(['systemctl','show',unit,*['-p'+k for k in keys]]).splitlines() if '=' in line)
out={'observed_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'hostguard_passed':True,
     'remote_writes':False,'credential_contents_read':False,'process_environment_read':False}
before=service();target=L.resolve(strict=True);pid=before.get('MainPID','0')
out['service']=before;out['link']={'symlink':L.is_symlink(),'resolved':str(target)}
out['git_head']=command(['git','--no-optional-locks','-C',str(target),'rev-parse','HEAD'])
out['tracked_clean']=not bool(command(['git','--no-optional-locks','-C',str(target),'status','--porcelain=v1','--untracked-files=no']))
if pid!='0':
 out['process']={'pid':int(pid),'cwd':os.readlink('/proc/'+pid+'/cwd'),'exe':os.readlink('/proc/'+pid+'/exe')}
out['environment_file_metadata_only']={}
for path in (H/'.env',H/'config.yaml'):
 if path.exists():
  st=path.stat();out['environment_file_metadata_only'][str(path)]={'bytes':st.st_size,'mode':oct(st.st_mode&0o777),'mtime_ns':st.st_mtime_ns}
out['source_metadata']={}
named=[target/'hermes_cli/__init__.py',target/'gateway/platforms/qqbot/adapter.py',R/'10_scripts/hermes_gateway_cloud_hub_run.sh']
for directory in (R/'10_scripts',H/'plugins',H/'hooks'):
 if not directory.is_dir():continue
 entries=list(directory.iterdir())
 if len(entries)>2000:raise RuntimeError('Directory entry cap')
 out.setdefault('relevant_names',{})[str(directory)]=[p.name for p in entries if any(t in p.name.lower() for t in ('qq','hermes','resource','r69','r70','cleanup'))][:60]
for site in target.glob('venv/lib/python*/site-packages'):
 for p in list(site.glob('*.pth'))+list(site.glob('*customize.py')):
  if len(named)>=64:raise RuntimeError('Source file-count cap')
  named.append(p)
for p in named:
 if not p.is_file():continue
 if p.stat().st_size>300000:raise RuntimeError('Source byte cap')
 raw=p.read_bytes();out['source_metadata'][str(p)]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
 if p==target/'hermes_cli/__init__.py':
  for n in ast.parse(raw).body:
   if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='__version__' for t in n.targets):out['source_version']=ast.literal_eval(n.value)
out['custom_source_contents_collected']=False
out['custom_qq_guard_status']='NOT_INSPECTED_FROM_NAMES_OR_HASHES'
out['database_layout_status']='NOT_QUERIED'
fs=os.statvfs(R);out['capacity']={'available_bytes':fs.f_bavail*fs.f_frsize,'available_inodes':fs.f_favail}
after=service();out['stable_sample']=before==after and target==L.resolve(strict=True)
if not out['stable_sample']:raise RuntimeError('Runtime identity changed during bounded sample')
print(json.dumps(out))
'''


def main():
    raise SystemExit("RETIRED_MISSING_INTERPRETER: no SSH attempted; use runtime_path_probe.py --emit-workbench offline")


if __name__ == "__main__":
    main()
