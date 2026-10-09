"""Read only the final installed kwargs filters; preserve independent receipt."""
import hashlib,json,os,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
REMOTE=r'''
import ast,hashlib,json
from pathlib import Path
root=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
out=[]
for name,names in {'agent/transports/chat_completions.py':{'_finish_kwargs'},
                   'agent/opencode_affinity.py':{'merge_session_affinity_headers'}}.items():
 p=root/name
 assert p.resolve()==p and p.is_file()
 with p.open('rb') as f:raw=f.read(524289)
 assert len(raw)<=524288
 lines=raw.decode().splitlines();pieces=[]
 for n in ast.walk(ast.parse(raw)):
  if isinstance(n,ast.FunctionDef) and n.name in names:
   assert n.end_lineno-n.lineno<180
   pieces.append({'function':n.name,'first_line':n.lineno,'last_line':n.end_lineno,
       'source':'\n'.join(lines[n.lineno-1:n.end_lineno])+'\n'})
 out.append({'file':name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'functions':pieces})
print(json.dumps({'sources':out,'remote_writes':0,'Provider_calls':0,'SDK_constructs':0},indent=2))
'''
target=B/'REMOTE_FINISH.json'
assert not target.exists()
proc=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -'],
    input=REMOTE.encode(),capture_output=True,timeout=30)
assert len(proc.stdout)<=65536 and len(proc.stderr)<=8192
value=json.loads(proc.stdout) if proc.returncode==0 else {'status':'PROBE_FAILED',
    'returncode':proc.returncode,'stderr_sha256':hashlib.sha256(proc.stderr).hexdigest()}
raw=(json.dumps(value,indent=2)+'\n').encode()
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:f.write(raw)
print(json.dumps({'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'returncode':proc.returncode}))
raise SystemExit(proc.returncode)
