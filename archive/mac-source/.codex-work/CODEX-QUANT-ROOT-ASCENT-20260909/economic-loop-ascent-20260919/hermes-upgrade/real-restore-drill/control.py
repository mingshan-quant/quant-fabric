"""Guarded transport for the separately authorized private restore drill."""
import importlib.util
import ast
import base64
import hashlib
import json
from pathlib import Path
import sys

B = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('batch_context', B.parent.parent / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
REMOTE = context.REMOTE + '/hermes-upgrade/real-restore-drill'

CHECK = r'''
import datetime,hashlib,json,os,time
from pathlib import Path
S=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/hermes-upgrade')
run=S/'main-cutover-attempt1';tx=S/'main-upgrade-attempt1'
deadline=time.monotonic()+60
while True:
 phase=json.loads((run/'receipt.json').read_text()).get('phase') if (run/'receipt.json').exists() else None
 rc=(run/'exit').read_text().strip() if (run/'exit').exists() else None
 if phase=='complete' and rc=='0':break
 if rc is not None or time.monotonic()>=deadline:
  print(json.dumps({'eligible':False,'phase':phase,'exit':rc,'no_restore_paths_touched':True}));raise SystemExit(0)
 time.sleep(10)
pre=tx/'preimage';raw=(pre/'manifest.private.json').read_bytes();manifest=json.loads(raw)
state=json.loads((tx/'state.json').read_text());digest=hashlib.sha256(raw).hexdigest()
assert digest==state['preimage_sha256']
assert manifest['home']=='/opt/quant-fabric/09_configs/hermes'
counts={k:0 for k in ('jobs','memory','config','skills')}
for row in manifest['rows']:
 p=row['path']
 if p=='cron/jobs.json':counts['jobs']+=1
 if p.startswith('memories/'):counts['memory']+=1
 if p=='config.yaml':counts['config']+=1
 if p.startswith('skills/'):counts['skills']+=1
fs=os.statvfs(S)
out={'eligible':True,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'phase':phase,'exit':rc,
 'preimage_manifest_sha256':digest,'rows':len(manifest['rows']),
 'expanded_bytes':sum(r['bytes'] for r in manifest['rows']),'groups':counts,
 'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail,
 'scratch_limit_bytes':int(1.8*1024**3),'free_floor_bytes':6*1024**3,
 'store_source_sha256':hashlib.sha256((S/'retained_cutover_store.py').read_bytes()).hexdigest(),
 'host_mount_ns':os.readlink('/proc/self/ns/mnt'),'host_net_ns':os.readlink('/proc/self/ns/net'),
 'target_exists':(S/'real-restore-drill').exists(),
 'tools':{name:__import__('shutil').which(name) for name in ('unshare','mount','nice','ionice','taskset','timeout')},
 'cpus_allowed':sorted(os.sched_getaffinity(0))}
out['capacity_ok']=out['available_bytes']>out['free_floor_bytes']+out['expanded_bytes']+256*1024**2 and out['expanded_bytes']+128*1024**2<out['scratch_limit_bytes']
print(json.dumps(out))
'''

def main():
    action = sys.argv[1] if len(sys.argv) > 1 else 'preflight'
    if action == 'preflight':
        result = context.run(CHECK, 85)
        path = B / 'preflight.json'
        assert not path.exists()
        path.write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'seal':
        for path in B.glob('*.py'):
            ast.parse(path.read_text(), filename=str(path))
        result = {name: hashlib.sha256((B / name).read_bytes()).hexdigest()
                  for name in ('worker.py', 'supervisor.py', 'preflight.json')}
        (B / 'INPUTS.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action == 'launch':
        inputs = json.loads((B / 'INPUTS.json').read_text())
        files = {}
        for name in (*inputs, 'INPUTS.json'):
            raw = (B / name).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            assert len(raw) < 100000
            if name in inputs:
                assert digest == inputs[name]
            files[name] = {'base64': base64.b64encode(raw).decode(), 'sha256': digest}
        result = context.run('S=' + repr(REMOTE) + '\nFILES=' + repr(files) + r'''
import base64,datetime,hashlib,json,os,subprocess
from pathlib import Path
B=Path(S);run=B.parent/'main-cutover-attempt1'
assert json.loads((run/'receipt.json').read_text())['phase']=='complete'
assert (run/'exit').read_text().strip()=='0'
assert not B.exists()
os.umask(0o077);B.mkdir(mode=0o700)
for name,row in FILES.items():
 assert '/' not in name
 raw=base64.b64decode(row['base64']);assert hashlib.sha256(raw).hexdigest()==row['sha256']
 with (B/name).open('xb') as stream:stream.write(raw)
old='/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912/venv/bin/python'
args=['/usr/bin/timeout','--signal=TERM','--kill-after=30s','1300s','/usr/bin/nice','-n','19',
      '/usr/bin/ionice','-c','3','/usr/bin/taskset','-c',str(max(os.sched_getaffinity(0))),old,'-B',str(B/'supervisor.py')]
env={'PATH':'/usr/bin:/bin','HOME':str(B),'PYTHONDONTWRITEBYTECODE':'1','LANG':'C.UTF-8'}
with (B/'launcher.private.log').open('xb') as log:
 child=subprocess.Popen(args,cwd=B,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':child.pid,
         'command':args,'inputs':{name:row['sha256'] for name,row in FILES.items()}}
(B/'launch.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt))
''', 45)
        (B / 'launch.json').write_text(json.dumps(result, indent=2) + '\n')
    elif action in ('status', 'collect'):
        result = context.run('S=' + repr(REMOTE) + r'''
import json
from pathlib import Path
B=Path(S);out={}
for name in ('status.json','progress.json','worker-failure.json','worker-result.json','result.json','restoration-integrity.json'):
 p=B/name
 if p.is_file():
  assert p.stat().st_size<100000
  out[name]=json.loads(p.read_text())
pid=out.get('status.json',{}).get('pid')
out['supervisor_alive']=bool(pid and Path('/proc',str(pid)).exists())
print(json.dumps(out))
''', 30)
        if action == 'collect':
            assert result.get('status.json', {}).get('phase') in ('PASS_CLEANED', 'FAILED_SCRATCH_RETAINED')
            (B / 'remote-evidence.json').write_text(json.dumps(result, indent=2) + '\n')
    else:
        raise ValueError(action)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
