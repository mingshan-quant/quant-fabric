"""Exercise the installed historical-evidence API, not current dispatch permission."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import time

B=Path(__file__).resolve().parent
RUN=B/'cashflow-replay-r1-installed'
C=RUN/'closure'
I=Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()
assert I.name=='hermes-agent-v0.21.5-f97608f178d1-20260927-staged'
prior=json.loads((RUN/'RESULT.json').read_bytes())
assert prior['runs'][0]['exit_code']==0 and prior['runs'][1]['exit_code']==1
assert 'program_expired' in (RUN/'actual-parent.stderr').read_text()
probe=r'''import hashlib,json,pathlib,sys,time
from datetime import datetime,timezone
root=pathlib.Path('/opt/quant-fabric');c=pathlib.Path(sys.argv[1]);sys.path[:0]=[str(c/'runtime'),str(root/'10_scripts')]
import research_program_controller as controller
import qf_research_cashflow as cash
import qf_native_execution_contract as contract
import qf_native_execution_artifact as artifact
import native_execution_result_custody as custody
assert hashlib.sha256(pathlib.Path(controller.__file__).read_bytes()).hexdigest()=='962cb5231e36e5e5d8033b6e69458e401ea3796b63e83946cd3e3992d0dfcedd'
assert hashlib.sha256(pathlib.Path(cash.__file__).read_bytes()).hexdigest()=='50fa8bb871dfa718e59c94245714e7e0b6392b4a0b276eff3b7d871ff98154e6'
assert hashlib.sha256(pathlib.Path(contract.__file__).read_bytes()).hexdigest()=='e7fa0d4f0558d92aacc8bc3ec9adf51e058c6c9f965646d9b17f88f29a936dac'
p=root/'11_packages/research_programs/economic-loop-btc-turnover-20260919-r1/program.json'
raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='ac8ed56fc4312ba3d9ee24613d494a66a9cb4fd5edaa20401cd4ad7f89bb9ebc'
start=time.monotonic();refs=controller.observed_program_evidence(json.loads(raw),root,deadline_monotonic=time.monotonic()+20)
ref=refs['throttle12'];assert ref['sha256']=='dea57ab62f3648fc092c83c2e995ab0ebc18d591efe2b030823ac110a2100c69'
projection={k:ref.get(k) for k in ('path','sha256','evidence_id','kernel_commit_seq','development_interpretation')}
print(json.dumps({'schema':'actual_installed_historical_observation_v1','observed_utc':datetime.now(timezone.utc).isoformat(),'elapsed_seconds':time.monotonic()-start,'parent_reference':projection,'sources':[{'path':m.__file__,'sha256':hashlib.sha256(pathlib.Path(m.__file__).read_bytes()).hexdigest()} for m in (controller,cash,contract,artifact,custody)],'old_program_expiry_unchanged':hashlib.sha256(p.read_bytes()).hexdigest()==hashlib.sha256(raw).hexdigest(),'new_economic_execution':False,'grant_registered':False,'production_deployment':False,'formal_acceptance':False}))
'''
def limits():
    resource.setrlimit(resource.RLIMIT_CPU,(30,30))
    resource.setrlimit(resource.RLIMIT_AS,(768*1024*1024,768*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(4*1024*1024,4*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
started=datetime.now(timezone.utc).isoformat();t=time.monotonic()
with (RUN/'bwrap-args.private').open('rb') as af, (RUN/'observed-parent.stdout').open('xb') as out, (RUN/'observed-parent.stderr').open('xb') as err:
    p=subprocess.run(['bwrap','--args',str(af.fileno()),str(I/'venv/bin/python'),'-I','-B','-c',probe,str(C)],pass_fds=(af.fileno(),),env={'PATH':'/usr/bin:/bin','HOME':str(RUN/'isolated-state/home'),'TMPDIR':str(RUN/'isolated-state/tmp'),'PYTHONDONTWRITEBYTECODE':'1'},stdout=out,stderr=err,preexec_fn=limits,timeout=40)
result={'schema':'fixed_observed_parent_onsite_validation_v1','started_utc':started,'finished_utc':datetime.now(timezone.utc).isoformat(),'seconds':time.monotonic()-t,'exit_code':p.returncode,'reused_bwrap_args_sha256':hashlib.sha256((RUN/'bwrap-args.private').read_bytes()).hexdigest(),'stdout_sha256':hashlib.sha256((RUN/'observed-parent.stdout').read_bytes()).hexdigest(),'stderr_sha256':hashlib.sha256((RUN/'observed-parent.stderr').read_bytes()).hexdigest(),'Provider_calls':0,'production_deployment':False,'formal_acceptance':False}
with (RUN/'OBSERVED_RESULT.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps(result));raise SystemExit(p.returncode)
