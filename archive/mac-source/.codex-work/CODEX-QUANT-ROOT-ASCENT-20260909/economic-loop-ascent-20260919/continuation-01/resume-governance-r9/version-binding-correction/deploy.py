"""One-source CAS repair, preserving frozen research and existing allocations."""
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from context import B, REMOTE, run, save

N = B/'resume-governance-r9/version-binding-correction'
proof = json.loads((N/'qualification.json').read_bytes())
if proof['returncode'] or json.loads(proof['stdout'])['status'] != 'PASS':
    raise ValueError('qualification_required')
pin = hashlib.sha256((N/'candidate/research_program_controller.py').read_bytes()).hexdigest()
if pin != json.loads(proof['stdout'])['controller_sha256']:
    raise ValueError('post_test_drift')
tests = json.loads((N.parent/'version-binding-tests/results.json').read_bytes())
if not tests['passed'] or tests['candidate_sha256'] != pin:
    raise ValueError('negative_tests_required')
code = r'''
import datetime,fcntl,hashlib,json,sys
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');N=Path(BASE);D=N/'deployment'
sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded
sha=lambda x:hashlib.sha256(x).hexdigest()
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_deploy')
 target=R/'10_scripts/research_program_controller.py';before=target.read_bytes();after=(N/'candidate/research_program_controller.py').read_bytes()
 if sha(before)!='29087ad0bf499468f845f66d15b16a3f7a4a1ba42ac1c40baeacc5f7afb16f41':raise ValueError('source_drift')
 if sha(after)!=PIN:raise ValueError('candidate_drift')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
 directory=R/'11_packages/research_supply/economic-loop-c01-governed-r9-child-01/requests/001'
 refs={str(p.relative_to(R)):sha(p.read_bytes()) for p in (directory/'request.json',directory/'publication-intent.json',directory/'materialized/package-manifest.json',R/'09_configs/research_programs_v1.json')}
 compile(after,str(target),'exec');D.mkdir()
 frozen(D/'preimage.py',before)
 frozen(D/'intent.json',encoded({'before_sha256':sha(before),'after_sha256':PIN,'unchanged_research_refs':refs,'tests':TESTS}))
 replace_checked(target,before,after)
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'path':str(target),'before_sha256':sha(before),'after_sha256':sha(target.read_bytes()),'unchanged_research_refs':refs,'only_change':'one_optional_V_prefix_equivalence_after_full_frozen_task_equality','research_edits':False,'new_allocation':False,'model_calls':0,'tasks_dispatched':0,'service_restart':False,'next_consumer':'existing natural observer; same unpublished intent recovery','rollback':'CAS source to preimage only while serialized; no registry/history/task/allocation rewind','independent_acceptance':False}
 if any(sha((R/p).read_bytes())!=h for p,h in refs.items()):
  replace_checked(target,after,before);raise ValueError('research_changed_during_repair')
 frozen(D/'receipt.json',encoded(receipt))
 print(json.dumps(receipt))
'''
value=run('BASE='+repr(REMOTE+'/resume-governance-r9/version-binding-correction')+'\nPIN='+repr(pin)+'\nTESTS='+repr(tests)+'\n'+code,50)
save('resume-governance-r9/version-binding-correction/deployment-receipt.json',value)
print(json.dumps(value,indent=2))
