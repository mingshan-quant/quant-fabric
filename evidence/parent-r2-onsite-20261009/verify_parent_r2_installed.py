"""Run only the frozen publication tests under reused zero-network mounts."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time

B = Path(__file__).resolve().parent
C = B / 'closure'
I = Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
R6 = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/governance-installed-transport-review/R6')
os.umask(0o077)

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

require(B.resolve() == B and '/budget100-20261009/parent-r2-installed/' in str(B) + '/', 'run_path')
require(I.name == 'hermes-agent-v0.21.5-f97608f178d1-20260927-staged', 'interpreter_owner')
raw = (C/'manifest.json').read_bytes()
require(hashlib.sha256(raw).hexdigest() == '08a72deb75c97fe452fb81c785abebcb179a4bdb17dab47ad9b39037b0e2cdb3', 'manifest')
m = json.loads(raw)
for row in m['files']:
    p = C/Path(row['path']).relative_to(m['namespace'])
    data = p.read_bytes()
    require(len(data) == row['size_bytes'] and hashlib.sha256(data).hexdigest() == row['sha256'], 'payload:'+str(p))
mount_raw = (R6/'runs/default/bwrap-args.private').read_bytes()
require(hashlib.sha256(mount_raw).hexdigest() == '80f8baa45509dd711dc25a69076b4e90bc99e55e2e0532e2f765c62e26f1735b', 'frozen_R6_mounts')
old = [x.decode() for x in mount_raw.split(b'\0') if x]
run = B/'isolated-state'
run.mkdir(mode=0o700)
for name in ('home', 'state', 'tmp'):
    (run/name).mkdir(mode=0o700)
args = []
i = 0
while i < len(old):
    token = old[i]
    if token in ('--ro-bind', '--bind'):
        src, dst = old[i+1:i+3]
        if token == '--ro-bind' and src in (str(R6/'fixtures'), str(R6/'closure'), str(R6/'installed_case.py')):
            pass
        elif token == '--bind':
            require(src == str(R6/'runs/default'), 'unexpected_writable_mount')
            args += ['--bind', str(run), str(run)]
        else:
            args += [token, src, dst]
        i += 3
    elif token == '--chdir':
        args += ['--chdir', str(run)]
        i += 2
    else:
        args.append(token)
        i += 1
args += ['--ro-bind', str(C), str(C)]
require(all(x in args for x in ('--unshare-net', '--unshare-pid', '--cap-drop')), 'isolation_missing')
arg_path = B/'bwrap-args.private'
with arg_path.open('xb') as f:
    f.write(b'\0'.join(x.encode() for x in args)+b'\0')
env = {'PATH':'/usr/bin:/bin', 'HOME':str(run/'home'), 'TMPDIR':str(run/'tmp'),
       'PYTHONDONTWRITEBYTECODE':'1'}
def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    resource.setrlimit(resource.RLIMIT_CPU, (35,35))
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024,768*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024,4*1024*1024))
probe = """import json,os,pathlib,runpy,socket,sys,tempfile
run=pathlib.Path(sys.argv[1]); source=pathlib.Path(sys.argv[2]); result={}
result['network_namespace']=os.readlink('/proc/self/ns/net')
result['interfaces']=sorted(p.name for p in pathlib.Path('/sys/class/net').iterdir()) if pathlib.Path('/sys/class/net').exists() else 'SYS_NOT_MOUNTED'
s=socket.socket(); s.settimeout(.2)
try:
 s.connect(('192.0.2.1',9)); result['network_connect']='UNEXPECTED_SUCCESS'
except OSError as e: result['network_connect']=type(e).__name__+':'+str(e.errno)
finally: s.close()
try:
 p=source/'MUST_NOT_WRITE'; f=p.open('xb'); f.close(); result['source_write']='UNEXPECTED_SUCCESS'
except OSError as e: result['source_write']=type(e).__name__+':'+str(e.errno)
result['temp_dir']=tempfile.gettempdir(); result['python']=sys.executable
assert result['network_connect']!='UNEXPECTED_SUCCESS' and result['source_write']!='UNEXPECTED_SUCCESS'
assert pathlib.Path(result['temp_dir']).resolve()==(run/'tmp').resolve()
print(json.dumps(result),flush=True)
sys.argv=[str(source/'tests/test_publication_parent.py')]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
started = datetime.now(timezone.utc).isoformat()
t = time.monotonic()
with arg_path.open('rb') as af, (B/'stdout.txt').open('xb') as out, (B/'stderr.txt').open('xb') as err:
    p = subprocess.run(['bwrap','--args',str(af.fileno()),str(I/'venv/bin/python'),'-I','-B','-c',probe,str(run),str(C)],
        pass_fds=(af.fileno(),),env=env,stdout=out,stderr=err,timeout=50,preexec_fn=limits)
result = {'schema':'qf_parent_r2_installed_isolated_test_v1','started_utc':started,
    'finished_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.monotonic()-t,
    'exit_code':p.returncode,'interpreter':str(I/'venv/bin/python'),
    'manifest_sha256':hashlib.sha256(raw).hexdigest(),'R6_mount_definition_sha256':hashlib.sha256(mount_raw).hexdigest(),
    'parent_network_namespace':os.readlink('/proc/self/ns/net'),
    'production_write':False,'provider_calls':0,'economic_execution':False,
    'stdout_sha256':hashlib.sha256((B/'stdout.txt').read_bytes()).hexdigest(),
    'stderr_sha256':hashlib.sha256((B/'stderr.txt').read_bytes()).hexdigest()}
with (B/'RESULT.json').open('x') as f:
    json.dump(result,f,indent=2); f.write('\n')
print(json.dumps(result))
raise SystemExit(p.returncode)
