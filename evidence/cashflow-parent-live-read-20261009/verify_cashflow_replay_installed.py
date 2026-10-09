"""Fixed candidate tests and authenticated historical read in an OS-isolated venv."""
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
ROOT = Path('/opt/quant-fabric')
I = (ROOT / '06_services/hermes/hermes-agent').resolve()
R6 = ROOT / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/governance-installed-transport-review/R6'
os.umask(0o077)

def require(ok, message):
    if not ok:
        raise ValueError(message)

require(B.resolve() == B and B.name == 'cashflow-replay-r1-installed', 'run_path')
require(I.name == 'hermes-agent-v0.21.5-f97608f178d1-20260927-staged', 'venv_identity')
raw = (C / 'manifest.json').read_bytes()
require(hashlib.sha256(raw).hexdigest() == 'b17de74a05d830f483dd2450c6de821bc271baa5abc7900a7c1cc9a1fbd59fa2', 'manifest')
m = json.loads(raw)
for row in m['files']:
    p = C / Path(row['path']).relative_to(m['namespace'])
    data = p.read_bytes()
    require(len(data) == row['size_bytes'] and hashlib.sha256(data).hexdigest() == row['sha256'], 'payload:' + str(p))
mount_raw = (R6 / 'runs/default/bwrap-args.private').read_bytes()
require(hashlib.sha256(mount_raw).hexdigest() == '80f8baa45509dd711dc25a69076b4e90bc99e55e2e0532e2f765c62e26f1735b', 'R6_mounts')
old = [x.decode() for x in mount_raw.split(b'\0') if x]
run = B / 'isolated-state'
run.mkdir(mode=0o700)
for name in ('home', 'state', 'tmp'):
    (run / name).mkdir(mode=0o700)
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
for relative in ('10_scripts', '11_packages/research_programs', '03_evidence/inbox'):
    path = str(ROOT / relative)
    args += ['--ro-bind', path, path]
for suffix in ('', '-wal', '-shm'):
    path = ROOT / ('14_ledgers/v8_canonical_core.sqlite3' + suffix)
    if path.exists():
        args += ['--ro-bind', str(path), str(path)]
require(all(x in args for x in ('--unshare-net', '--unshare-pid', '--cap-drop')), 'isolation_missing')
arg_path = B / 'bwrap-args.private'
arg_path.write_bytes(b'\0'.join(x.encode() for x in args) + b'\0')
env = {'PATH': '/usr/bin:/bin', 'HOME': str(run/'home'), 'TMPDIR': str(run/'tmp'), 'PYTHONDONTWRITEBYTECODE': '1'}

def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (35, 35))
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024, 768*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024, 4*1024*1024))

probe = r'''import hashlib,json,os,pathlib,runpy,socket,sys,tempfile,time
from datetime import datetime,timezone
root=pathlib.Path('/opt/quant-fabric');source=pathlib.Path(sys.argv[1]);run=pathlib.Path(sys.argv[2]);mode=sys.argv[3]
isolation={'network_namespace':os.readlink('/proc/self/ns/net'),'temp_dir':tempfile.gettempdir(),'python':sys.executable}
s=socket.socket();s.settimeout(.2)
try:s.connect(('192.0.2.1',9));isolation['connect']='UNEXPECTED_SUCCESS'
except OSError as e:isolation['connect']='OSError:'+str(e.errno)
finally:s.close()
try:(source/'MUST_NOT_WRITE').write_text('no');isolation['source_write']='UNEXPECTED_SUCCESS'
except OSError as e:isolation['source_write']='OSError:'+str(e.errno)
assert isolation['connect']!='UNEXPECTED_SUCCESS' and isolation['source_write']!='UNEXPECTED_SUCCESS'
assert pathlib.Path(tempfile.gettempdir()).resolve()==(run/'tmp').resolve()
print(json.dumps({'isolation':isolation}),flush=True)
if mode=='tests':
 sys.argv=[str(source/'tests/test_historical_replay.py')]
 runpy.run_path(sys.argv[0],run_name='__main__')
else:
 sys.path[:0]=[str(source/'runtime'),str(root/'10_scripts')]
 program=root/'11_packages/research_programs/economic-loop-btc-turnover-20260919-r1/program.json'
 assert hashlib.sha256(program.read_bytes()).hexdigest()=='ac8ed56fc4312ba3d9ee24613d494a66a9cb4fd5edaa20401cd4ad7f89bb9ebc'
 def no_side_effect(event,a):
  if event.startswith(('socket.','subprocess.','os.system','os.spawn','os.exec')):raise RuntimeError('readonly:'+event)
  if event=='open':
   path,mode,flags=a
   if (isinstance(mode,str) and any(c in mode for c in 'wax+')) or (isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)):raise RuntimeError('readonly:write')
 sys.addaudithook(no_side_effect)
 import research_program_controller as controller
 import qf_research_cashflow as cash
 import qf_native_execution_contract as contract
 import qf_native_execution_artifact as artifact
 import native_execution_result_custody as custody
 pins={'research_program_controller.py':'962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd','qf_research_cashflow.py':'50fa8bb871dfa718e59c94245714e7e0b6392b4a0b276eff3b7d871ff98154e6','qf_native_execution_contract.py':'e7fa0d4f0558d92aacc8bc3ec9adf51e058c6c9f965646d9b17f88f29a936dac','qf_native_execution_artifact.py':'8651304c8cb57b61ed1d8ba7b03e3e064eeff988673e8bd7d86307887c0d56a4'}
 loaded=[{'path':x.__file__,'sha256':hashlib.sha256(pathlib.Path(x.__file__).read_bytes()).hexdigest()} for x in (controller,cash,contract,artifact,custody)]
 for x in loaded:
  if pathlib.Path(x['path']).name in pins:assert x['sha256']==pins[pathlib.Path(x['path']).name]
 start=time.monotonic();selection,evidence=controller.program_runtime(json.loads(program.read_bytes()),root,deadline_monotonic=time.monotonic()+20)
 ref=evidence.get('throttle12')
 assert ref is not None
 print(json.dumps({'schema':'qf_actual_parent_candidate_readonly_replay_v1','observed_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.monotonic()-start,'selection':selection,'parent_reference':{k:ref.get(k) for k in ('path','sha256','evidence_id','kernel_commit_seq')},'development_interpretation':ref.get('development_interpretation'),'loaded_sources':loaded,'production_writes':False,'provider_calls':0,'new_economic_execution':False,'production_adoption':False,'formal_acceptance':False}),flush=True)
'''
results = []
for mode in ('tests', 'actual-parent'):
    start = time.monotonic()
    with arg_path.open('rb') as af, (B/(mode+'.stdout')).open('xb') as out, (B/(mode+'.stderr')).open('xb') as err:
        p = subprocess.run(['bwrap','--args',str(af.fileno()),str(I/'venv/bin/python'),'-I','-B','-c',probe,str(C),str(run),mode],pass_fds=(af.fileno(),),env=env,stdout=out,stderr=err,timeout=45,preexec_fn=limits)
    results.append({'mode':mode,'exit_code':p.returncode,'seconds':time.monotonic()-start,'stdout_sha256':hashlib.sha256((B/(mode+'.stdout')).read_bytes()).hexdigest(),'stderr_sha256':hashlib.sha256((B/(mode+'.stderr')).read_bytes()).hexdigest()})
    if p.returncode:
        break
result = {'schema':'qf_historical_candidate_installed_test_v1','observed_utc':datetime.now(timezone.utc).isoformat(),'manifest_sha256':hashlib.sha256(raw).hexdigest(),'original_R6_mount_sha256':hashlib.sha256(mount_raw).hexdigest(),'parent_network_namespace':os.readlink('/proc/self/ns/net'),'runs':results,'production_adoption':False,'formal_acceptance':False,'provider_calls':0}
with (B/'RESULT.json').open('x') as f:
    json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result))
raise SystemExit(results[-1]['exit_code'])
