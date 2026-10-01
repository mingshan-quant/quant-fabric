"""Test, stage, and CAS the schema2 branch; no task or economic execution."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

X = Path(__file__).resolve().parent
C = X.parents[1]
sys.path.insert(0,str(C))
from context import run, save, stage_files, REMOTE

sha=lambda raw:hashlib.sha256(raw).hexdigest()
tests=[]
for flags in (['-B'],['-B','-O']):
 p=subprocess.run([sys.executable,*flags,str(X/'test_integration.py')],capture_output=True,text=True)
 tests.append({'argv':flags,'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
 if p.returncode:raise RuntimeError(p.stderr)
helper=X.parent/'export-recovery-analysis/candidate/qf_normal_run_source_recovery.py'
files=[X/'candidate/safe_task_ingestion.py',X/'candidate/normal_run_recovery_custody.py',helper]
pins={p.name:sha(p.read_bytes()) for p in files}
proof={'tests':tests,'pins':pins,'test_sha256':sha((X/'test_integration.py').read_bytes())}
save('resume-governance-r9/native-export-recovery/integration-tests.json',proof)
save('resume-governance-r9/native-export-recovery/custody-stage.json',stage_files(files))
mapping={p.name:REMOTE+'/'+str(p.relative_to(C)) for p in files}
out=run('MAPPING='+repr(mapping)+'\nPINS='+repr(pins)+'\nBASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\n'+r'''
import datetime,fcntl,hashlib,json,sys
from pathlib import Path
from contextlib import ExitStack
R=Path('/opt/quant-fabric');D=Path(BASE)/'deployment'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded
sha=lambda x:hashlib.sha256(x).hexdigest()
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_deployment')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_CAS')
 before={};after={}
 for name,source in MAPPING.items():
  target=R/'10_scripts'/name;raw=Path(source).read_bytes()
  if sha(raw)!=PINS[name]:raise ValueError('staged_CAS')
  compile(raw,name,'exec');after[name]=raw;before[name]=target.read_bytes() if target.exists() else None
  if name=='safe_task_ingestion.py':
   if sha(before[name])!='40d53e7040c20a4e6c6a5c57fffb036cdb73e6074e16614767d74d225c24ea55':raise ValueError('preimage_CAS')
  elif before[name] is not None:raise ValueError('new_path_already_exists')
 D.mkdir();frozen(D/'intent.json',encoded({'before':{k:sha(v) if v else None for k,v in before.items()},'after':PINS}))
 for name,raw in before.items():
  if raw is not None:frozen(D/'preimage'/name,raw)
 applied=[]
 try:
  for name in ('qf_normal_run_source_recovery.py','normal_run_recovery_custody.py','safe_task_ingestion.py'):
   target=R/'10_scripts'/name
   if before[name] is None:frozen(target,after[name])
   else:replace_checked(target,before[name],after[name])
   applied.append(name)
  import normal_run_recovery_custody as n
  request=n.request_for(R,'economic-loop-c01-governed-r9-child-01-run-01-trial-001','85248ced79b860ab9341da34c397b4354caab011ba81a2af3de513be221e9ba1')
  if request['original_claim']['commit_seq']!=4367:raise ValueError('actual_custody_smoke')
 except Exception:
  for name in reversed(applied):
   target=R/'10_scripts'/name
   if target.read_bytes()!=after[name]:raise ValueError('rollback_conflict')
   if before[name] is None:target.unlink()
   else:replace_checked(target,after[name],before[name])
  raise
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':PINS,'actual_original_custody_smoke':True,'original_claim_commit':4367,'new_tasks':0,'engine_runs':0,'source_only':True,'independent_acceptance':False,'rollback':'CAS to deployment/preimage; remove only these newly introduced modules if unused; never rewind ledgers'}
 frozen(D/'receipt.json',encoded(receipt));print(json.dumps(receipt))
''',55)
save('resume-governance-r9/native-export-recovery/custody-deployment.json',out)
print(json.dumps(out,indent=2))
