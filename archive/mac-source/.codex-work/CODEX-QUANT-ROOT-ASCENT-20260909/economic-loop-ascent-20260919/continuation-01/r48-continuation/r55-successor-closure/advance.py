"""Repair opt-in on the existing supply pointer; never enqueue a task."""
import datetime
import json
from pathlib import Path
import sys
N=Path(__file__).resolve().parent
sys.path.insert(0,str(N.parent.parent))
from context import run,save,stage_files,REMOTE,SSH
if '-C' not in SSH:SSH.insert(1,'-C')
mode=sys.argv[1];revision=sys.argv[2]
assert mode in {'enable','material','observe'}
assert revision.startswith('build-') and Path(revision).name==revision
base=REMOTE+'/r48-continuation/r55-successor-closure'
v=run('BASE='+repr(base)+'\nMODE='+repr(mode)+'\nREVISION='+repr(revision)+'\n'+r'''
import copy,datetime,fcntl,hashlib,json,os,sqlite3,sys,urllib.request
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
import research_development_supply as S
import research_development_material_reopen as M
import research_material_projection as P
from research_program_controller import program_runtime
now=datetime.datetime.now(datetime.timezone.utc)
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def record(p,value):
 raw=S.encoded(value);S.frozen(p,raw)
 return {'path':str(p.relative_to(R)),'sha256':sha(raw)}
policy_path=R/'11_packages/research_supply/economic-loop-c01-governed-successor-01/policy.json'
policy=S.load(policy_path);registry_path=R/S.REGISTRY
out={'at':now.isoformat(),'mode':MODE,'revision':REVISION,'task_writer':'existing observer_candidate_bridge'}
if MODE!='observe':
 tests=S.load(B/REVISION/'hub-tests.json');assert tests['success']
 deployed=S.load(B/REVISION/'deployment/receipt.json')
 for name,pin in deployed['after'].items():assert sha((R/'10_scripts'/name).read_bytes())==pin,name
 receipt=S.load(B/'governance-receipt/decision.json')
 assert receipt['allocation_validation']['grant_valid']
 assert sha(policy_path.read_bytes())=='d9a6bd494a6032a2262cf50096af249bb3792620762a1ac93195dbf6acea5cba'
 assert S.timestamp(policy['not_before']) <= now < S.timestamp(policy['expires_at'])
 with (R/'14_ledgers/.research_development_supply.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  before=registry_path.read_bytes();registry=json.loads(before);pointer=registry['development_supply']
  assert pointer['path']==str(policy_path.relative_to(R)) and pointer['sha256']==sha(policy_path.read_bytes())
  if MODE=='enable':
   assert pointer['enabled'] is False,'reconcile_already_enabled'
   active=[x for x in registry['programs'] if x.get('enabled')];assert len(active)==1
   program=S.load(S.checked(R,active[0]))
   selection,refs=program_runtime(program,R)
   assert selection['status']=='BUDGET_COMPLETE' and selection.get('review_disposition')
   S.compact_context(program,selection,refs,[],R)
   assert not (policy_path.parent/'requests/002/request.json').exists()
   record(B/'activation/registry-before.json',json.loads(before))
   pointer.update(enabled=True,resumed_at=now.isoformat(),resume_reason='exact task custody repair; unchanged existing remaining allocation',
     repair_reference=str((B/REVISION/'deployment/receipt.json').relative_to(R)))
   S.replace_checked(registry_path,before,S.encoded(registry))
   out.update(selection=selection,dispatch=False,model_call=False)
  elif MODE=='material':
   assert pointer['enabled'] is True
   prior_dir=policy_path.parent/'requests/001';decision=S.load(prior_dir/'decision.json')
   assert decision['status']=='HONEST_ABSTAIN' and not (policy_path.parent/'requests/002/request.json').exists()
   source=S.load(B/'material-source.json')['descriptor']
   spec=M.json_reference(R,source['specification_reference'])
   spec['authority_reference']=copy.deepcopy(policy['mission_source'])
   projection=P.build_material_projection(*(M.read_reference(R,source['source_inputs'][k]) for k in ('bundle','manifest','task')),spec)
   D=B/'material-v1';spec_ref=record(D/'specification.json',spec);proj_ref=record(D/'projection.json',projection)
   correction_ref={'path':str((B/REVISION/'feedback-correction-r2.json').relative_to(R)),
                   'sha256':sha((B/REVISION/'feedback-correction-r2.json').read_bytes())}
   prior=S.load(prior_dir/'request.json')
   descriptor={'schema_version':M.METADATA_SCHEMA,'policy_reference':{'path':str(policy_path.relative_to(R)),'sha256':sha(policy_path.read_bytes())},
       'policy_sha256':S.digest(policy),'authority_reference':policy['mission_source'],'expires_at':policy['expires_at'],
       'max_new_requests':1,'source_sequence':1,'target_sequence':2,
       'prior_request':{'path':str((prior_dir/'request.json').relative_to(R)),'sha256':sha((prior_dir/'request.json').read_bytes())},
       'prior_decision':{'path':str((prior_dir/'decision.json').relative_to(R)),'sha256':sha((prior_dir/'decision.json').read_bytes())},
       'prior_evidence_sha256':decision['source_reference']['sha256'],
       'addressed_limitation_sha256':M.limitation_digest(decision['reopen_if'][0]),
       'relevance_basis':'NEW_MODEL_VISIBLE_PER_BAR_OHLCV','request_contract':M.REQUEST_CONTRACT,
       'source_inputs':source['source_inputs'],'specification_reference':spec_ref,'projection_reference':proj_ref,
       'material_fingerprint':P.material_fingerprint(projection),
       'previous_material_fingerprint':S.digest({'schema_version':'legacy_model_visible_observations_v1',
          'observations':prior['task']['params']['input_artifact']['observations']}),
       'feedback_correction_reference':correction_ref}
   descriptor_ref=record(D/'descriptor.json',descriptor)
   proof=M.resolve(R,policy,descriptor_ref)
   active=[x for x in registry['programs'] if x.get('enabled')];assert len(active)==1
   program=S.load(S.checked(R,active[0]));selection,refs=program_runtime(program,R)
   rounds=S.rounds_at(R,policy)
   context=S.compact_context(program,selection,refs,S.planning_rounds(R,policy,rounds),R)
   context.update(material_reopen=proof['context'],material_projection=proof['projection'],feedback_correction=proof['feedback_correction'])
   template=S.load(S.checked(R,policy['template']))
   task=S.model_request(policy,2,context,template['model_observations'])
   transport=P.request_transport_proof(task)
   record(D/'complete-request-preflight.json',{'hypothetical_task_not_enqueued':task,'transport':transport,
       'source_rows':len(projection['ohlcv']['rows']),'window_changed':False,'paid_call':False})
   pointer['material_reopen']=descriptor_ref
   S.replace_checked(registry_path,before,S.encoded(registry))
   out.update(material=descriptor_ref,transport=transport,dispatch=False,model_call=False)
  out['registry_after_sha256']=sha(registry_path.read_bytes())
  record(B/'activation'/(MODE+'-receipt.json'),out)
out['registry']=S.load(registry_path)['development_supply']
out['supply']=S.load(R/S.STATE)
out['requests']=[]
for d in sorted((policy_path.parent/'requests').glob('*')):
 row={'directory':str(d),'files':{}}
 for name in ('request.json','decision.json','program.json','allocation.json'):
  p=d/name
  if p.exists():
   value=S.load(p);row['files'][name]={'sha256':sha(p.read_bytes()),'data':value if name!='request.json' else
      {'task_id':value['task']['task_id'],'created_at':value.get('created_at'),'context_sha256':value.get('context_sha256')}}
 out['requests'].append(row)
out['canonical']={}
for seq in (1,2):
 task_id=policy['policy_id']+'-idea-'+str(seq).zfill(2)
 h=S.canonical_request(R,task_id,0)
 out['canonical'][task_id]={k:[{key:v.get(key) for key in ('task_id','status','claim_id','timestamp','_v8_commit_seq',
    'kernel_commit_seq','evidence_id','evidence_type','stored_as','content_sha256')} for v in values] for k,values in h.items()}
node=S.load(R/'14_ledgers/latest_node_state.json')['workers']['local-01']
out['worker']={k:node.get(k) for k in ('timestamp','worker_version','current_task','worker_generation','status')}
with urllib.request.urlopen('http://127.0.0.1:18081/health',timeout=10) as response:out['api_health']=json.load(response)
print(json.dumps(out))
''',120)
name='r48-continuation/r55-successor-closure/observations/'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+mode+'.json'
save(name,v)
print(json.dumps(v,ensure_ascii=False))
