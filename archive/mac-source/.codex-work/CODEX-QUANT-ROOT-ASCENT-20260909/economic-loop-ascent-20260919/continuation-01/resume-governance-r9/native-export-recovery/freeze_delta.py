import datetime,hashlib,json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,stage_files,REMOTE
sha=lambda b:hashlib.sha256(b).hexdigest()
if (X/'frozen/identity.json').exists():raise ValueError('already_frozen')
files=[X/n for n in ('DELIVERY.md','source-receipt.json','authenticated-recovered.json','exact-parser-root.json','integration-tests.json','test_integration.py','test_parser_fix.py','parser-tests.json','parser-deployment.json','consumer-deployment.json','custody-deployment.json','deploy_consumers.py','migration/request.json','migration/intake.json','migration/readback-0623.json')]
for folder in (X/'candidate',X.parent/'export-parser-analysis/recovered-consumer',X/'upgrade-policy-analysis/candidate'):
 files.extend(p for p in folder.iterdir() if p.is_file() and p.suffix in ('.py','.md','.json'))
files.extend((X/'upgrade-policy-analysis/candidate/runs').glob('*/results.json'))
files.extend((X/'upgrade-policy-analysis/candidate/runs').glob('*/migration-results.json'))
for release in ('131','132'):
 p=X/('package'+release)
 files.extend(f for f in p.iterdir() if f.is_file() and f.suffix in ('.json','.py','.md'))
files=list(dict.fromkeys(files));stage_files(files)
localrefs=[{'path':REMOTE+'/'+str(p.relative_to(C)),'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size} for p in files]
extra=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\n'+r'''
import hashlib,json
from pathlib import Path
R=Path('/opt/quant-fabric');X=Path(BASE)
def ref(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
live=[ref(R/'10_scripts'/n) for n in ('safe_task_ingestion.py','normal_run_recovery_custody.py','qf_research_cashflow.py','normal_run_recovered_consumer.py','research_program_controller.py','research_development_governance.py')]
paths=[X/'consumer-deployment/projection.json',X/'consumer-deployment/receipt.json',X/'parser-deployment/recovered-cashflows.json',X/'migration/governance-session/decision.json',X/'migration/governance-session/exit.json']
paths.extend((X/'consumer-deployment/preimage').glob('*.py'));paths += [X/'parser-deployment/preimage.py',X/'deployment/preimage/safe_task_ingestion.py']
for n in ('131','132'):
 p=X/('package'+n)/('stage-v'+n)
 paths += [p/'local_worker_client.py',p/'qf_normal_run_source_recovery.py',p/'qf_native_execution_artifact.py',p/'qf_research_cashflow.py',p/('local-worker-client_windows_v1_v'+n+'_manifest.json')]
print(json.dumps({'live':live,'references':[ref(p) for p in paths]}))
''',40)
old=json.loads((X.parent/'frozen/delivery-manifest.json').read_bytes())
manifest={**{k:old[k] for k in ('task_id','batch_id','active_root_sha256','criteria_authority','limits')},'manifest_id':old['manifest_id']+'-NATIVE-CUSTODY-SUCCESSOR-REPAIR','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY','immutable_delivery_manifest':True,'status':'DELIVERY_READY_FOR_INDEPENDENT_ACCEPTANCE','independent_acceptance':False,'whole_mission_complete':False,'predecessor':json.loads((X.parent/'version-binding-correction/frozen/identity.json').read_bytes()),'scope':['source-only authenticated original export recovery','bounded analytic parser separate from unchanged money validator','read-only same-trial recovered development result consumption','future-only explicit Worker binding migration inside same finite envelope','Worker131 source-first retention and Worker132 parser parity'],'files':localrefs+extra['references'],'deployed_runtime':extra['live'],'supersede_semantics':'Append-only correction; original partial record and all old child/hypothesis/cost/charge identities unchanged. No new economic execution from recovery.','excluded':['economic_promotion','real_orders','independent_OOS','budget_refill','whole_mission_completion','forced_Windows_postactivation_downgrade']}
save('resume-governance-r9/native-export-recovery/frozen/delivery-manifest.json',manifest)
identity={'manifest_id':manifest['manifest_id'],'manifest_sha256':sha((X/'frozen/delivery-manifest.json').read_bytes()),'active_root_sha256':manifest['active_root_sha256']}
identity['delivery_identity']=sha(json.dumps(identity,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode());identity['manifest_path']=REMOTE+'/resume-governance-r9/native-export-recovery/frozen/delivery-manifest.json'
save('resume-governance-r9/native-export-recovery/frozen/identity.json',identity);stage_files([X/'frozen/delivery-manifest.json',X/'frozen/identity.json']);print(json.dumps(identity,indent=2))
