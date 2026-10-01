"""Guarded nonactive build transport. No active runtime changes."""
import importlib.util
import base64
import hashlib
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('batch_context', B.parent / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
REMOTE = context.REMOTE + '/hermes-upgrade'
NEW = '/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919'

PREFLIGHT = r'''
import datetime,hashlib,json,os,shutil,subprocess
from pathlib import Path
R=Path('/opt/quant-fabric')
link=R/'06_services/hermes/hermes-agent'
new=R/'06_services/hermes/hermes-agent-v0.21.3-345cd2b057a45-20260919'
stage=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/hermes-upgrade'
fs=os.statvfs(R)
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'identity_guard_passed':True,
 'capacity':{'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail},
 'memory_kib':{k:int(v.split()[0]) for k,v in (s.split(':',1) for s in Path('/proc/meminfo').read_text().splitlines()) if k in ('MemTotal','MemAvailable','SwapFree')},
 'load':os.getloadavg(),'cpus':os.cpu_count(),'affinity':sorted(os.sched_getaffinity(0)),
 'active_target':str(link.resolve()),'new_exists':new.exists(),'stage_exists':stage.exists(),
 'tools':{k:shutil.which(k) for k in ('git','uv','nice','ionice','timeout','unshare','taskset')},
 'config_sha256':hashlib.sha256((R/'09_configs/hermes/config.yaml').read_bytes()).hexdigest()}
out['service']=subprocess.check_output(['systemctl','show','hermes-gateway-cloud-hub.service','-p','MainPID','-p','ActiveState','-p','NRestarts'],text=True).strip()
out['build_processes']=[]
for p in Path('/proc').iterdir():
 if not p.name.isdigit():continue
 try:
  comm=(p/'comm').read_text().strip()
  raw=(p/'cmdline').read_bytes()
  if comm in ('git','uv','pip','gcc','cc1','cc1plus','rustc','cargo','pytest') or b'nonactive_build.py' in raw:
   out['build_processes'].append({'pid':int(p.name),'comm':comm,'cwd':os.readlink(p/'cwd'),
      'this_candidate':str(new).encode() in raw or b'nonactive_build.py' in raw})
 except (FileNotFoundError,ProcessLookupError,PermissionError):pass
if new.exists():
 out['new_head']=subprocess.run(['git','-C',str(new),'rev-parse','HEAD'],capture_output=True,text=True).stdout.strip()
if stage.exists():
 out['stage_entries']=[p.name for p in stage.iterdir()][:40]
print(json.dumps(out))
'''


INPUTS = ('nonactive_build.py', 'target_guard.py', 'run_tests.py',
          'requirements-linux.txt', 'provenance.json', 'linux-preflight.json')


def verified(names):
    manifest = json.loads((B / 'ARTIFACTS.json').read_text())['files']
    output = {}
    for name in names:
        raw = (B / name).read_bytes()
        assert len(raw) < 2_000_000
        assert hashlib.sha256(raw).hexdigest() == manifest[name]['sha256']
        output[name] = {'base64': base64.b64encode(raw).decode(), **manifest[name]}
    assert sum(row['bytes'] for row in output.values()) < 2_000_000
    return output


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else 'preflight'
    if action == 'preflight':
        result = context.run(PREFLIGHT, 45)
        path = B / 'linux-preflight.json'
        assert not path.exists(), 'Retain original preflight evidence'
        path.write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'prepare-stage':
        rows = verified(INPUTS)
        result = {'files': {name: {k: v for k, v in row.items() if k != 'base64'} for name, row in rows.items()}}
        (B / 'staged-inputs.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'stage-start':
        rows = verified((*INPUTS, 'staged-inputs.json'))
        result = context.run('PAYLOAD=' + repr(rows) + '\nS=' + repr(REMOTE) + '\nNEW=' + repr(NEW) + r'''
import base64,datetime,hashlib,json,os,subprocess
from pathlib import Path
stage=Path(S)
assert not Path(NEW).exists()
assert Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve().name=='hermes-agent-v0.21.2-939e45c91d75-20260912'
fs=os.statvfs('/opt/quant-fabric')
assert fs.f_bavail*fs.f_frsize>8*1024**3
assert not (stage/'launch.json').exists()
os.umask(0o077)
stage.mkdir(mode=0o700,exist_ok=True)
for name,row in PAYLOAD.items():
 assert '/' not in name and name not in ('.','..')
 raw=base64.b64decode(row['base64'])
 assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
 p=stage/name
 assert not p.is_symlink()
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw)
core=max(os.sched_getaffinity(0))
args=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','1500s',
      '/usr/bin/nice','-n','19','/usr/bin/ionice','-c','3','/usr/bin/taskset','-c',str(core),
      '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11',
      '-B',str(stage/'nonactive_build.py')]
env={'PATH':'/usr/bin:/bin','HOME':str(stage/'build-home'),'PYTHONDONTWRITEBYTECODE':'1','LANG':'C.UTF-8'}
with (stage/'launcher.log').open('xb') as log:
 child=subprocess.Popen(args,cwd=stage,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':child.pid,'command':args,
         'files':{name:{k:v for k,v in row.items() if k!='base64'} for name,row in PAYLOAD.items()}}
(stage/'launch.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
''', 60)
        (B / 'linux-launch.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'resume-validation':
        rows = verified(('linux_verify.py',))
        result = context.run('PAYLOAD=' + repr(rows) + '\nS=' + repr(REMOTE) + r'''
import base64,datetime,hashlib,json,os,subprocess
from pathlib import Path
stage=Path(S)
state=json.loads((stage/'linux-build-state.json').read_text())
assert state['phase']=='FAILED' and state['error']=="'ruamel-yaml'"
assert not Path('/proc',str(state['pid'])).exists()
assert not (stage/'verification-launch.json').exists()
os.umask(0o077)
for name,row in PAYLOAD.items():
 raw=base64.b64decode(row['base64']);assert hashlib.sha256(raw).hexdigest()==row['sha256']
 with (stage/name).open('xb') as f:f.write(raw)
args=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','1000s',
      '/usr/bin/nice','-n','19','/usr/bin/ionice','-c','3','/usr/bin/taskset','-c',str(max(os.sched_getaffinity(0))),
      '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11',
      '-B',str(stage/'linux_verify.py')]
env={'PATH':'/usr/bin:/bin','HOME':str(stage/'build-home'),'PYTHONDONTWRITEBYTECODE':'1','LANG':'C.UTF-8'}
with (stage/'verification-launcher.log').open('xb') as log:
 child=subprocess.Popen(args,cwd=stage,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':child.pid,'command':args,
         'files':{name:{k:v for k,v in row.items() if k!='base64'} for name,row in PAYLOAD.items()}}
(stage/'verification-launch.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
''', 45)
        (B / 'linux-verification-launch.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'stage-main-inputs':
        names = ('LINUX-HANDOFF.md', 'DEPLOYMENT.md', 'DISPATCH.md', 'CLEANUP.md',
                 'transaction.py', 'retained_cutover_store.py', 'target_guard.py', 'paths.py',
                 'home-overlay.json', 'home-overlay/skills/productivity/google-workspace/SKILL.md',
                 'home-overlay/skills/productivity/google-workspace/scripts/google_api.py')
        rows = verified(names)
        result = context.run('PAYLOAD=' + repr(rows) + '\nS=' + repr(REMOTE) + r'''
import base64,datetime,hashlib,json,os
from pathlib import Path
stage=Path(S)
state=json.loads((stage/'linux-build-state.json').read_text())
assert state['phase']=='COMPLETE' and not Path('/proc',str(state['pid'])).exists()
result=json.loads((stage/'linux-build-result.json').read_text())
assert result['status']=='LINUX_CANDIDATE_READY'
os.umask(0o077)
out={}
for name,row in PAYLOAD.items():
 p=stage/name
 assert p.is_relative_to(stage) and '..' not in Path(name).parts and not p.is_symlink()
 raw=base64.b64decode(row['base64'])
 assert len(raw)==row['bytes'] and hashlib.sha256(raw).hexdigest()==row['sha256']
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==raw
 else:
  with p.open('xb') as f:f.write(raw)
 out[name]={'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':out,
         'staged_only':True,'migration_executed':False,'build_runner_exited':True}
with (stage/'main-inputs-receipt.json').open('x') as f:json.dump(receipt,f,indent=2)
print(json.dumps(receipt))
''', 45)
        (B / 'main-inputs-stage.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'status':
        result = context.run('S=' + repr(REMOTE) + r'''
import json,os
from pathlib import Path
p=Path(S);out={}
for name in ('linux-build-state.json','linux-build-result.json'):
 if (p/name).is_file():out[name]=json.loads((p/name).read_text())
state=out.get('linux-build-state.json',{})
pid=state.get('pid')
out['runner_alive']=bool(pid and Path('/proc',str(pid)).exists())
phase=state.get('phase','')
log=p/(phase+'.log') if phase not in ('FAILED','COMPLETE','TEST_FAILURE') else p/('verification-launcher.log' if (p/'verification-launcher.log').exists() else 'launcher.log')
if log.is_file():out['log_tail']=log.read_text(errors='replace')[-3500:]
print(json.dumps(out))
''', 30)
    elif action == 'collect':
        result = context.run('S=' + repr(REMOTE) + r'''
import base64,hashlib,json
from pathlib import Path
p=Path(S)
state=json.loads((p/'linux-build-state.json').read_text())
assert state['phase'] in ('FAILED','COMPLETE','TEST_FAILURE')
files=[f for f in p.iterdir() if f.is_file() and f.suffix in ('.json','.log') and f.name not in ('provenance.json','linux-preflight.json','staged-inputs.json')]
for name in ('07-native-tests-results','08-integration-tests-results'):
 d=p/name
 if d.exists():files.extend(f for f in d.iterdir() if f.is_file() and f.suffix in ('.json','.xml','.log'))
out={}
for f in files:
 raw=f.read_bytes();assert len(raw)<1_000_000
 out[str(f.relative_to(p))]={'base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest()}
assert sum(len(row['base64']) for row in out.values())<4_000_000
print(json.dumps(out))
''', 60)
        for name, row in result.items():
            raw = base64.b64decode(row['base64'])
            assert hashlib.sha256(raw).hexdigest() == row['sha256']
            path = B / 'remote-linux' / name
            assert '..' not in Path(name).parts
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        result = {'collected_files': len(result), 'path': str(B / 'remote-linux')}
    else:
        raise ValueError(action)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
