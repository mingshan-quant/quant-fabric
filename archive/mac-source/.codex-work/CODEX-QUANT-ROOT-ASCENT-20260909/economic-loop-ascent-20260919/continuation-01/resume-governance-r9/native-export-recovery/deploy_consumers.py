import hashlib,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
H=X.parent/'export-parser-analysis/recovered-consumer'
G=X/'upgrade-policy-analysis/candidate'
sources=[H/'normal_run_recovered_consumer.py',H/'research_program_controller.py',G/'research_development_governance.py']
pins={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
stage_files(sources)
mapping={p.name:REMOTE+'/'+str(p.relative_to(C)) for p in sources}
v=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\nSOURCES='+repr(mapping)+'\nPINS='+repr(pins)+'\n'+r'''
import datetime,fcntl,hashlib,json,sys,types,time
from contextlib import ExitStack
from pathlib import Path
R=Path('/opt/quant-fabric');D=Path(BASE)/'consumer-deployment';sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded
sha=lambda x:hashlib.sha256(x).hexdigest()
expected={'research_program_controller.py':'dae845b7fca6d12b93800cfe9dfef3ed0b6e6db82aab6b331bddb48cde2df3b9','research_development_governance.py':'f212ed7d98b1ace41eff14ae1d2378109fdc2f10d153dc2f2338af5053d03462','normal_run_recovered_consumer.py':None}
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_existing_consumer_deployment')
 old={};new={}
 for name,pin in expected.items():
  p=R/'10_scripts'/name;old[name]=p.read_bytes() if p.exists() else None
  if (sha(old[name]) if old[name] is not None else None)!=pin:raise ValueError('preimage_drift:'+name)
  new[name]=Path(SOURCES[name]).read_bytes()
  if sha(new[name])!=PINS[name]:raise ValueError('candidate_drift:'+name)
  compile(new[name],name,'exec')
 registry=R/'09_configs/research_programs_v1.json';rb=registry.read_bytes()
 if json.loads(rb)['development_governance'].get('worker_binding_migration'):raise ValueError('migration_must_remain_unactivated')
 if sha((R/'00_root_seed/current_root_package.json').read_bytes())!='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d':raise ValueError('root_drift')
 def load(name,code):
  m=types.ModuleType(name);sys.modules[name]=m;exec(compile(code,name,'exec'),m.__dict__);return m
 program=json.loads((R/'11_packages/research_programs/economic-loop-c01-governed-r9-child-01-run-01/active-program.json').read_bytes())
 before=load('research_program_controller',old['research_program_controller.py'])
 before_status=before.program_runtime(program,R,deadline_monotonic=time.monotonic()+25)[0]['status']
 load('normal_run_recovered_consumer',new['normal_run_recovered_consumer.py'])
 controller=load('research_program_controller',new['research_program_controller.py'])
 governance=load('research_development_governance',new['research_development_governance.py'])
 selection,refs=controller.program_runtime(program,R,deadline_monotonic=time.monotonic()+30)
 if selection['status']!='BUDGET_COMPLETE' or len(refs)!=1:raise ValueError('real_custody_projection')
 reference=next(iter(refs.values()));cash=reference['recovered_projection']['structured_projection']['trade_cashflow_evidence']
 if cash['canonical_sha256']!='a043ed713657c34736f4073ce08ae0b3c35b20c4667033ce229357e87654868d':raise ValueError('cashflow_replay')
 value,base=governance.envelope(R,{k:json.loads(rb)['development_governance'][k] for k in ('path','sha256')})
 if base['worker_identity']==governance.desired_worker_identity(R):raise ValueError('expected_unactivated_migration_guard')
 if list((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r9-child-0[23]')):raise ValueError('unexpected_future_child')
 restored=load('restored_controller',old['research_program_controller.py'])
 if restored.program_runtime(program,R,deadline_monotonic=time.monotonic()+25)[0]['status']!=before_status:raise ValueError('functional_restore')
 D.mkdir();frozen(D/'projection.json',encoded({'selection':selection,'evidence_refs':refs}))
 for name,raw in old.items():
  if raw is not None:frozen(D/'preimage'/name,raw)
 frozen(D/'intent.json',encoded({'before':expected,'after':PINS,'registry_sha256':sha(rb)}))
 changed=[]
 try:
  for name in ('normal_run_recovered_consumer.py','research_development_governance.py','research_program_controller.py'):
   target=R/'10_scripts'/name
   if old[name] is None:frozen(target,new[name])
   else:replace_checked(target,old[name],new[name])
   changed.append(name)
  if registry.read_bytes()!=rb:raise ValueError('registry_changed')
 except BaseException:
  for name in reversed(changed):
   target=R/'10_scripts'/name
   if old[name] is None:
    if target.read_bytes()==new[name]:target.unlink()
   else:replace_checked(target,new[name],old[name])
  raise
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':expected,'after':PINS,'before_selection':before_status,'after_selection':selection,'cashflow_sha256':cash['canonical_sha256'],'cashflow_totals':cash['totals'],'native_checks':reference['native_execution_conformance']['report']['checks'],'functional_isolated_restore':True,'old_history_unchanged':True,'registry_sha256':sha(rb),'migration_activated':False,'engine_reruns':0,'tasks_created':0,'independent_acceptance':False}
 frozen(D/'receipt.json',encoded(receipt));print(json.dumps(receipt))
''',140)
save('resume-governance-r9/native-export-recovery/consumer-deployment.json',v)
print(json.dumps(v,indent=2))
