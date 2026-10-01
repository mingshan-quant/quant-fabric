"""Three-file CAS installation and release of Main's narrowly owned supply hold."""
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

q=json.loads((B/'r8-native-qualification-final.json').read_bytes())
if q['status']!='NATIVE_PASS':raise ValueError('native_qualification_required')
challenge=json.loads((B/'proposal-feasibility-r8-review/revision-01/RESULT-final.json').read_bytes())
if challenge['status']!='PASS' or challenge['high_findings'] or challenge['critical_findings']:raise ValueError('challenge_required')
pins=challenge['candidate_pins']
if json.loads((B/'r8-native-recovery-qualification.json').read_bytes())['status']!='NATIVE_PASS':raise ValueError('recovery_qualification_required')
for name,digest in pins.items():
    if hashlib.sha256((B/'proposal-feasibility-r8-final/candidate'/name).read_bytes()).hexdigest()!=digest:
        raise ValueError('challenged_candidate_changed')
result=run('BASE='+repr(REMOTE)+'\nPINS='+repr(pins)+'\n'+r'''
import datetime,fcntl,hashlib,json,os,subprocess,sys,tempfile
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'proposal-feasibility-r8-deployment'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def frozen(p,raw):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
def replace(p,raw,st=None):
 fd,name=tempfile.mkstemp(prefix='.'+p.name+'.r8.',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:
   f.write(raw);os.fchmod(f.fileno(),st.st_mode&0o777 if st else 0o644)
   if st:os.fchown(f.fileno(),st.st_uid,st.st_gid)
   f.flush();os.fsync(f.fileno())
  os.replace(name,p)
  fd=os.open(p.parent,os.O_RDONLY)
  try:os.fsync(fd)
  finally:os.close(fd)
 finally:
  if os.path.exists(name):os.unlink(name)
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_transaction')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_changed')
 qualification=B/'r8-native-final/qualification.json'
 if json.loads(qualification.read_bytes())['status']!='NATIVE_PASS':raise ValueError('qualification')
 inventory={x['path']:x for x in json.loads((B/'r8-native-final/input-manifest.json').read_bytes())['files']}
 old={'research_proposal_feasibility.py':None,'research_development_supply_contract.py':'75f9cbf4d71b0caee07e3d422ae84efedc18d003ee9ff054f7751077d410cb91',
      'research_development_supply.py':'a01459b571d18bd1f6e7d8d38dd53b4823d480a484aad6b8cb1e2dd63b40e627'}
 registry_path=R/'09_configs/research_programs_v1.json';registry_raw=registry_path.read_bytes();registry=json.loads(registry_raw)
 held=json.loads((B/'proposal-feasibility-hold/registry.preimage.json').read_bytes())['development_supply']
 ref=registry['development_supply']
 if ref.get('enabled') is not False or {**ref,'enabled':True}!=held:raise ValueError('hold_ownership_changed')
 policy=R/ref['path'];policy_raw=policy.read_bytes()
 if sha(policy_raw)!='ab68a0c58a96e1dbe33e6073a7b76ab13ebd2aa3c313684093fe4e047f91127e':raise ValueError('policy_changed')
 directory=policy.parent/'requests/002'
 if any((directory/name).exists() for name in ('decision.json','publication.json','publication-intent.json')):raise ValueError('existing_consumption_reconcile')
 pre={};stats={};new={}
 for name,expected in old.items():
  p=R/'10_scripts'/name
  if p.is_symlink():raise ValueError('symlink')
  pre[name]=p.read_bytes() if p.exists() else None;stats[name]=p.stat() if p.exists() else None
  if (sha(pre[name]) if pre[name] is not None else None)!=expected:raise ValueError('runtime_drift:'+name)
  raw=(B/'proposal-feasibility-r8-final/candidate'/name).read_bytes()
  if sha(raw)!=PINS[name] or inventory['continuation-01/proposal-feasibility-r8-final/candidate/'+name]['sha256']!=PINS[name]:raise ValueError('candidate_drift')
  compile(raw,name,'exec');new[name]=raw
 D.mkdir()
 for name,raw in pre.items():
  if raw is not None:frozen(D/'preimage'/name,raw)
 for name,raw in new.items():frozen(D/'candidate'/name,raw)
 frozen(D/'preimage/registry.json',registry_raw)
 frozen(D/'intent.json',(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'old':old,'new':PINS,'registry_sha256':sha(registry_raw)})+'\n').encode())
 applied=[];registry_after=None
 try:
  for name in old:
   replace(R/'10_scripts'/name,new[name],stats[name]);applied.append(name)
  sys.path.insert(0,str(R/'10_scripts'))
  import research_development_supply as supply
  from deterministic_hypothesis_dsl import validate_execution_contract
  from research_proposal_feasibility import ImpossibleEntries
  request=supply.load(directory/'request.json');pol=json.loads(policy_raw)
  history=supply.canonical_request(R,request['task']['task_id'],pol['canonical_floor'])
  received=supply.received_proposal(R,request,history)
  if received['status']!='RECEIVED' or received['reference']['sha256']!='b2f0d38477af5a73579b10aeeb8b1ecc572ace5d99a8ac2005f2d8c40d2ec7bc':raise ValueError('actual_raw_binding')
  try:supply.normalize_proposal(received['model'],prior_keys=set(),validate_dsl=validate_execution_contract)
  except ImpossibleEntries as exc:proof=exc.proof
  else:raise ValueError('actual_impossibility_not_rejected')
  if len(supply.rounds_at(R,pol))!=pol['budget']['max_proposals']:raise ValueError('budget_changed')
  # Exercise restored preimage normalization in an isolated process, not merely compile it.
  fixture=D/'restored-behavior';fixture.mkdir()
  for name,raw in pre.items():
   if raw is not None:frozen(fixture/name,raw)
  frozen(fixture/'deterministic_hypothesis_dsl.py',(R/'10_scripts/deterministic_hypothesis_dsl.py').read_bytes())
  frozen(fixture/'actual-model.json',supply.encoded(received['model']))
  code="import json;from pathlib import Path;from research_development_supply_contract import normalize_proposal;from deterministic_hypothesis_dsl import validate_execution_contract;p=normalize_proposal(json.loads(Path('actual-model.json').read_bytes()),prior_keys=set(),validate_dsl=validate_execution_contract);print(json.dumps(dict(restored_preimage_behavior=True,abstain=p['abstain'],execution_key=p['execution_key'])))"
  restored=subprocess.run([sys.executable,'-B','-c',code],cwd=fixture,capture_output=True,text=True,timeout=30)
  if restored.returncode:raise ValueError('restored_behavior_failed:'+restored.stderr[-300:])
  restored_result=json.loads(restored.stdout)
  if restored_result['abstain'] is not False:raise ValueError('preimage_behavior_changed')
  if registry_path.read_bytes()!=registry_raw or policy.read_bytes()!=policy_raw:raise ValueError('concurrent_state_change')
  registry['development_supply']['enabled']=True;registry_after=supply.encoded(registry)
  supply.replace_checked(registry_path,registry_raw,registry_after)
  receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'R8_INSTALLED_SCOPED_HOLD_RELEASED',
   'files':{'10_scripts/'+k:v for k,v in PINS.items()},'preimage':old,'qualification_sha256':sha(qualification.read_bytes()),
   'registry_before_sha256':sha(registry_raw),'registry_after_sha256':sha(registry_after),
   'registry_owned_mutation':'development_supply.enabled false to true; all other current fields preserved',
   'policy_sha256_unchanged':sha(policy_raw),'actual_source_reference':received['reference'],'actual_impossibility_proof':proof,
   'restored_behavior':restored_result,'restoration_scope':'isolated original normalization; no production history rollback',
   'next_consumer':'existing natural research observer; unchanged result consumption only; proposals exhausted',
   'direct_dispatch':False,'decision_written_by_builder':False,'model_calls':0,'economic_attempts':0,'service_restart':False}
  frozen(D/'receipt.json',supply.encoded(receipt))
 except BaseException:
  if registry_after is not None and registry_path.read_bytes()==registry_after:replace(registry_path,registry_raw,registry_path.stat())
  for name in reversed(applied):
   if pre[name] is None:(R/'10_scripts'/name).unlink()
   else:replace(R/'10_scripts'/name,pre[name],stats[name])
  raise
 print(json.dumps({'receipt':receipt,'receipt_sha256':sha((D/'receipt.json').read_bytes())}))
''',120)
save('proposal-feasibility-r8-install.json',result)
save('proposal-feasibility-r8-pins.json',{'files':result['receipt']['files'],'receipt_sha256':result['receipt_sha256']})
print(json.dumps({'at':result['receipt']['at'],'status':result['receipt']['status'],'receipt_sha256':result['receipt_sha256'],'files':result['receipt']['files']},indent=2))
