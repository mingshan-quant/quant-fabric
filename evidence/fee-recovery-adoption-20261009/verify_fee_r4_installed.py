"""Qualify R4 against installed Brotli in the reused zero-network sandbox."""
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
STATE = B.parent
I = Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
R6 = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/governance-installed-transport-review/R6')
os.umask(0o077)

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

require(B.resolve() == B and B.name == 'fee-r4-installed', 'run_path')
require(I.name == 'hermes-agent-v0.21.5-f97608f178d1-20260927-staged', 'interpreter')
manifest_raw = (C/'manifest.json').read_bytes()
require(hashlib.sha256(manifest_raw).hexdigest() == 'c84d3a6d29968c70f0690a2111ba6fe76cfe2293fa645090dc386c5402718599', 'manifest')
manifest = json.loads(manifest_raw)
for row in manifest['files']:
    p = C/Path(row['path']).relative_to(manifest['namespace'])
    raw = p.read_bytes()
    require(len(raw) == row['size_bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256'], 'payload')
raw_response = STATE/'governance-repair-02/provider-response.private'
require(hashlib.sha256(raw_response.read_bytes()).hexdigest() == '32c1005d0548bcd5d1899219870e3d2c98319f3233ec5a72fd15e9c2f108801c', 'original_response')
mount_raw = (R6/'runs/default/bwrap-args.private').read_bytes()
require(hashlib.sha256(mount_raw).hexdigest() == '80f8baa45509dd711dc25a69076b4e90bc99e55e2e0532e2f765c62e26f1735b', 'R6_mounts')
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
            require(src == str(R6/'runs/default'), 'unexpected_write_mount')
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
args += ['--ro-bind', str(C), str(C), '--ro-bind', str(raw_response), str(run/'original-response.private')]
require(all(x in args for x in ('--unshare-net', '--unshare-pid', '--cap-drop')), 'isolation')
arg_path = B/'bwrap-args.private'
with arg_path.open('xb') as f:
    f.write(b'\0'.join(x.encode() for x in args)+b'\0')
env = {'PATH':'/usr/bin:/bin', 'HOME':str(run/'home'), 'TMPDIR':str(run/'tmp'), 'PYTHONDONTWRITEBYTECODE':'1'}
def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    resource.setrlimit(resource.RLIMIT_CPU, (40,40))
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024,768*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (4*1024*1024,4*1024*1024))
probe = """import hashlib,json,os,pathlib,runpy,socket,sys,tempfile
run=pathlib.Path(sys.argv[1]); source=pathlib.Path(sys.argv[2]); result={}
result['network_namespace']=os.readlink('/proc/self/ns/net')
s=socket.socket(); s.settimeout(.2)
try:
 s.connect(('192.0.2.1',9)); result['network_connect']='UNEXPECTED_SUCCESS'
except OSError as e: result['network_connect']=type(e).__name__+':'+str(e.errno)
finally: s.close()
try:
 f=(source/'MUST_NOT_WRITE').open('xb'); f.close(); result['source_write']='UNEXPECTED_SUCCESS'
except OSError as e: result['source_write']=type(e).__name__+':'+str(e.errno)
assert result['network_connect']!='UNEXPECTED_SUCCESS' and result['source_write']!='UNEXPECTED_SUCCESS'
assert pathlib.Path(tempfile.gettempdir()).resolve()==(run/'tmp').resolve()
sys.path.insert(0,str(source/'runtime'))
import decoded_protocol as d
import brotlicffi._api as br
raw=(run/'original-response.private').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='32c1005d0548bcd5d1899219870e3d2c98319f3233ec5a72fd15e9c2f108801c'
body,metadata=d.decode(raw,{'content-encoding':'br'})
assert hashlib.sha256(body).hexdigest()=='14f11653ad52b3f14cd444a9c47a57166d7521e30c51ae60f46454356c6eb241'
v=json.loads(body);content=v['choices'][0]['message']['content'].encode()
assert hashlib.sha256(content).hexdigest()=='ea64ea49aa5852b01dc0060fc75b2431a8aafacb1e3ff40639bdc36cfb783b01'
negative={}
for name,data in [('truncated',raw[:-1]),('tail',raw+b'x')]:
 try: d.decode(data,{'content-encoding':'br'}); negative[name]=False
 except ValueError: negative[name]=True
assert all(negative.values())
try: d.brotli_bytes(raw,100); negative['bounded_expansion']=False
except ValueError: negative['bounded_expansion']=True
assert negative['bounded_expansion']
result.update(python=sys.executable,decoder_path=br.__file__,decoder_sha256=hashlib.sha256(pathlib.Path(br.__file__).read_bytes()).hexdigest(),metadata=metadata,original_encoding_header='NOT_RECORDED_LEGACY_INFERENCE_ONLY',negative=negative,private_body_exported=False)
print(json.dumps(result),flush=True)
sys.argv=[str(source/'tests/test_decoded_and_forward.py')]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
started = datetime.now(timezone.utc).isoformat()
t = time.monotonic()
with arg_path.open('rb') as af, (B/'stdout.txt').open('xb') as out, (B/'stderr.txt').open('xb') as err:
    p = subprocess.run(['bwrap','--args',str(af.fileno()),str(I/'venv/bin/python'),'-I','-B','-c',probe,str(run),str(C)],pass_fds=(af.fileno(),),env=env,stdout=out,stderr=err,timeout=55,preexec_fn=limits)
result = {'schema':'qf_fee_r4_installed_isolated_test_v1','started_utc':started,'finished_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.monotonic()-t,'exit_code':p.returncode,'interpreter':str(I/'venv/bin/python'),'manifest_sha256':hashlib.sha256(manifest_raw).hexdigest(),'R6_mount_definition_sha256':hashlib.sha256(mount_raw).hexdigest(),'parent_network_namespace':os.readlink('/proc/self/ns/net'),'production_write':False,'provider_calls':0,'economic_execution':False,'stdout_sha256':hashlib.sha256((B/'stdout.txt').read_bytes()).hexdigest(),'stderr_sha256':hashlib.sha256((B/'stderr.txt').read_bytes()).hexdigest()}
with (B/'RESULT.json').open('x') as f:
    json.dump(result,f,indent=2); f.write('\n')
print(json.dumps(result))
raise SystemExit(p.returncode)
