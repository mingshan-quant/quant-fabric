"""Deploy a bounded negative disposition, with no task writer or quota edits."""
import base64
import hashlib
import json
import sys
import zlib
from pathlib import Path

W = Path(__file__).resolve().parent
sys.path.insert(0, str(W.parent))
from context import run, save, SSH, REMOTE
SSH.insert(1, '-C')
paths = {
    'research_development_supply.py': W/'dedup-delta/research_development_supply.py',
    'research_development_governance.py': W/'dedup-delta/research_development_governance.py',
    'research_proposal_rejection.py': W/'format-rejection/research_proposal_rejection.py',
}
tests = json.loads((W/'format-rejection/test-results.json').read_bytes())
if not tests['successful'] or tests['tests_run'] < 16:
    raise ValueError('classifier_tests_incomplete')
payload = {n: p.read_text() for n, p in paths.items()}
packed = base64.b64encode(zlib.compress(json.dumps(payload).encode())).decode()
v = run('BASE='+repr(REMOTE+'/r48-continuation')+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,datetime,fcntl,hashlib,importlib,json,sys,zlib
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'format-rejection-deployment'
sha=lambda b:hashlib.sha256(b).hexdigest()
sources={n:t.encode() for n,t in json.loads(zlib.decompress(base64.b64decode(PACKED))).items()}
pins={n:sha(b) for n,b in sources.items()}
expected={'research_development_supply.py':'07290b862a4c73279704b9ffa4839c8242014922310e960f669eade7beffc431',
 'research_development_governance.py':'a4f418c97e9394c9955076d8363a2d228575595de4c8dc82da259d9fd03a8a10',
 'research_proposal_rejection.py':None}
sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as S
import research_development_governance as G
def install(path,raw):
 if path.exists():S.replace_checked(path,path.read_bytes(),raw)
 else:S.frozen(path,raw)
def inspect():
 reg=S.load(R/S.REGISTRY);policy=S.load(S.checked(R,reg['development_supply']))
 rounds=S.rounds_at(R,policy)
 protected={str(row['directory']/'decision.json'):sha((row['directory']/'decision.json').read_bytes()) for row in rounds if row.get('decision')}
 planned=S.planning_rounds(R,policy,rounds) if hasattr(S,'planning_rounds') else rounds
 reconstructed=[]
 for p in sorted((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r10-child-*/requests/*/request.json')):
  q=S.load(p);pol=S.load(p.parent.parent.parent/'policy.json')
  task=S.model_request(pol,q['sequence'],q['context'],S.load(S.checked(R,pol['template']))['model_observations'])
  if task!=q['task']:raise ValueError('frozen_request_changed')
  G.validate_context(R,pol,q,reg,for_admission=False);reconstructed.append(task['task_id'])
 return {'policy':reg['development_supply'],'historical_last':rounds[-1]['decision'] if rounds else None,
  'planning_last':planned[-1]['decision'] if planned else None,'historical_hashes':protected,
  'frozen_requests_exact_and_valid':reconstructed}
with ExitStack() as stack:
 for path in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(path.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_format_deployment')
 originals={n:(R/'10_scripts'/n).read_bytes() if (R/'10_scripts'/n).exists() else None for n in sources}
 if {n:sha(b) if b is not None else None for n,b in originals.items()}!=expected:raise ValueError('runtime_drift')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
 registry=(R/'09_configs/research_programs_v1.json').read_bytes()
 before=inspect()
 for n,b in originals.items():
  if b is not None:S.frozen(D/'preimage'/n,b)
 for n,b in sources.items():
  compile(b,n,'exec');S.frozen(D/'candidate'/n,b)
 S.frozen(D/'registry-at-switch.json',registry)
 S.frozen(D/'before.json',S.encoded(before))
 S.frozen(D/'intent.json',S.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pins':pins,'preimage':expected}))
 try:
  for n in ('research_proposal_rejection.py','research_development_supply.py','research_development_governance.py'):
   install(R/'10_scripts'/n,sources[n])
  S=importlib.reload(S);G=importlib.reload(G)
  after=inspect()
  if before['historical_hashes']!=after['historical_hashes']:raise ValueError('historical_decision_changed')
  if before['historical_last'].get('status')=='EXECUTION_FAILURE' and after['planning_last'].get('status')!='PROPOSAL_REJECTED':
   raise ValueError('actual_negative_disposition_not_proven')
  if (R/'09_configs/research_programs_v1.json').read_bytes()!=registry:raise ValueError('unexpected_registry_write')
  reg=S.load(R/S.REGISTRY);gate=reg['development_governance'];ref={k:gate[k] for k in ('path','sha256')}
  value,base=G.envelope(R,ref,datetime.datetime.now(datetime.timezone.utc))
  current=S.load(S.checked(R,reg['development_supply']));binding=current['delegated_allocation']
  history=binding['prior_policies']+[G.ref_at(R,S.checked(R,reg['development_supply']))]
  child=G.make_bound_child(R,value,base,ref,binding['child_index']+1,history,gate.get('worker_binding_migration'))
  from research_program_controller import program_runtime
  active=next(x for x in reg['programs'] if x.get('enabled'))
  program=S.load(S.checked(R,active));selection,evidence=program_runtime(program,R)
  context=G.bind_context(R,child,S.compact_context(program,selection,evidence,[],R))
  prospective=S.model_request(child,1,context,S.load(S.checked(R,child['template']))['model_observations'])
  after['unpublished_next_request_probe']={'task_id':prospective['task_id'],'serialized_bytes':len(S.encoded(prospective)),
   'decision_feedback_carried':True,'created_or_admitted':False}
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'INSTALLED','pins':pins,
   'before':before,'after':after,'registry_unchanged':True,'task_created':False,'economic_attempts_created':0,
   'service_restart':False,'automatic_consumer':'existing research observer on next natural tick',
   'rollback':'Restore two preimage source files under same locks, retain every current registry/task/decision/reservation, remove only then unreferenced classifier; positive verification unchanged.'}
  S.frozen(D/'receipt.json',S.encoded(receipt))
 except BaseException as exc:
  for n,b in originals.items():
   if b is not None:install(R/'10_scripts'/n,b)
   elif (R/'10_scripts'/n).exists() and sha((R/'10_scripts'/n).read_bytes())==pins[n]:(R/'10_scripts'/n).unlink()
  S=importlib.reload(S);G=importlib.reload(G)
  restored=inspect()
  S.frozen(D/'rollback.json',S.encoded({'error':str(exc),'restored_behavior':restored,'source_restored':{n:(sha((R/'10_scripts'/n).read_bytes())==h if h else not (R/'10_scripts'/n).exists()) for n,h in expected.items()}}))
  raise
print(json.dumps(receipt))
''', 120)
save('r48-continuation/format-rejection/deploy-receipt.json', v)
print(json.dumps(v))
