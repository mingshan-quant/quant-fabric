"""Read only the bound task and evidence identities through the installed API."""
import hashlib
import json
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
OUT = B / "parent-r3-claim-diagnostic-r2"
OUT.mkdir(exist_ok=False)
PROBE = r'''
import hashlib,json,pathlib,sys,time
from datetime import datetime,timezone
root=pathlib.Path('/opt/quant-fabric')
base=root/'04_reports/governance-receiving-20261009-r1/budget100-20261009/parent-r3-installed'
sys.path.insert(0,str(root/'10_scripts'))
import research_program_controller as c
assert hashlib.sha256(pathlib.Path(c.__file__).read_bytes()).hexdigest()=='962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd'
desc=json.loads((base/'historical-parent-selection.json').read_bytes())
program=json.loads((root/desc['parent_program']['path']).read_bytes())
start=time.monotonic()
tasks,evidence=c.canonical_program_rows(program,root,deadline_monotonic=start+12)
selected=[r for r in tasks if r.get('task_id')==desc['task_id']]
received=[r for r in evidence if r.get('task_id')==desc['task_id']]
def clean_task(r):
 out={k:r.get(k) for k in ('task_id','claim_id','status','_v8_commit_seq','worker_id','generation','lease_id')}
 out['keys']=sorted(r)
 for k,v in r.items():
  if isinstance(v,dict) and ('claim' in k or 'lease' in k):
   out[k]={n:v.get(n) for n in ('claim_id','worker_id','generation','status') if n in v}
 return out
def clean_evidence(r):
 a=r.get('producer_attestation') or {}
 return {'task_id':r.get('task_id'),'evidence_id':r.get('evidence_id'),'kernel_commit_seq':r.get('kernel_commit_seq'),'attestation_status':a.get('attestation_status'),'runtime_identity_match':a.get('runtime_identity_match'),'lineage':{k:(a.get('lineage') or {}).get(k) for k in ('task_id','claim_id')},'keys':sorted(r)}
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.monotonic()-start,'task_rows':[clean_task(r) for r in selected],'evidence_rows':[clean_evidence(r) for r in received],'expected':{k:desc[k] for k in ('task_id','claim_id','claim_commit_seq','evidence_id','evidence_commit_seq')},'production_writes':False,'provider_calls':0},sort_keys=True))
'''
REMOTE = r'''
import hashlib,json,os,pathlib,resource,subprocess,sys
b=pathlib.Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/parent-r3-installed')
args_path=b/'bwrap-args.private'
raw=args_path.read_bytes()
args=[s.decode() for s in raw.split(b'\0') if s]
assert '--unshare-net' in args and '--cap-drop' in args
def limits():
 resource.setrlimit(resource.RLIMIT_CORE,(0,0))
 resource.setrlimit(resource.RLIMIT_CPU,(18,18))
 resource.setrlimit(resource.RLIMIT_AS,(768*1024*1024,768*1024*1024))
venv=pathlib.Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()/'venv/bin/python'
with args_path.open('rb') as f:
 p=subprocess.run(['bwrap','--args',str(f.fileno()),str(venv),'-I','-B','-c',PROBE],pass_fds=(f.fileno(),),env={'PATH':'/usr/bin:/bin','HOME':str(b/'isolated-state/home'),'TMPDIR':str(b/'isolated-state/tmp'),'PYTHONDONTWRITEBYTECODE':'1'},capture_output=True,timeout=22,preexec_fn=limits)
print(json.dumps({'exit_code':p.returncode,'mount_sha256':hashlib.sha256(raw).hexdigest(),'stdout':p.stdout.decode(),'stderr':p.stderr.decode()}))
raise SystemExit(p.returncode)
'''
script = "PROBE=" + repr(PROBE) + "\n" + REMOTE
p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "cloud-hub-01", "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python", "-"], input=script.encode(), capture_output=True, timeout=35)
for name, data in (("stdout.json", p.stdout), ("stderr.txt", p.stderr)):
    (OUT / name).write_bytes(data)
result = {"exit_code": p.returncode, "stdout_sha256": hashlib.sha256(p.stdout).hexdigest(), "stderr_sha256": hashlib.sha256(p.stderr).hexdigest(), "provider_calls": 0}
(OUT / "RESULT.json").write_text(json.dumps(result, indent=2) + "\n")
print(p.stdout.decode())
print(json.dumps(result))
raise SystemExit(p.returncode)
