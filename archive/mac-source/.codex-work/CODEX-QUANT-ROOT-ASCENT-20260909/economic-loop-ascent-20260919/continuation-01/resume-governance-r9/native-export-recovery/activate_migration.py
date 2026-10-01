import json,sys
from pathlib import Path
X=Path(__file__).resolve().parent;C=X.parents[1];sys.path.insert(0,str(C))
from context import run,save,REMOTE
v=run('BASE='+repr(REMOTE+'/resume-governance-r9/native-export-recovery')+'\n'+r'''
import copy,datetime,fcntl,hashlib,json,sys,time
from pathlib import Path
from contextlib import ExitStack
R=Path('/opt/quant-fabric');X=Path(BASE);D=X/'migration/activation';sys.path.insert(0,str(R/'10_scripts'))
from research_development_supply import frozen,replace_checked,encoded,checked,rounds_at,decision
from research_development_governance import envelope,ref_at,make_bound_child,verify_child,desired_worker_identity,inherited_feedback,material_context
from research_program_controller import program_runtime
sha=lambda x:hashlib.sha256(x).hexdigest()
I='b64df7784586ace89d5443b7e16bb5c9dd229d0a864caeb3d48ed47e4e2f3870'
with ExitStack() as stack:
 for p in (Path('/run/lock/quant-fabric-research-observer.lock'),R/'14_ledgers/.research_program_admission.lock',R/'14_ledgers/.research_development_supply.lock'):
  f=stack.enter_context(p.open('r+'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if D.exists():raise ValueError('reconcile_activation_exists')
 accepted=[]
 with (R/'14_ledgers/canonical_delivery_registry.jsonl').open() as f:
  for line in f:
   row=json.loads(line)
   if row.get('delivery_identity')==I:accepted.append(row)
 if not accepted or accepted[-1].get('event_type')!='CANONICAL_ACCEPTED' or accepted[-1].get('canonical_revalidation_required'):raise ValueError('independent_consumption_missing')
 event=accepted[-1];ap=Path(event['acceptance_evidence_path']);ab=ap.read_bytes();a=json.loads(ab)
 if sha(ab)!='50a0330456fca28b9e5b9d714f8584110e8333f05235917667739b47c0751547' or sha(ab)!=event['acceptance_evidence_sha256'] or a['decision']!='ACCEPTED_WITH_NOTES':raise ValueError('acceptance_identity')
 manifest=json.loads((X/'frozen/delivery-manifest.json').read_bytes())
 if sha((X/'frozen/delivery-manifest.json').read_bytes())!=event['manifest_sha256']:raise ValueError('manifest_changed')
 for ref in manifest['deployed_runtime']:
  if sha(Path(ref['path']).read_bytes())!=ref['sha256']:raise ValueError('accepted_runtime_drift')
 registry=R/'09_configs/research_programs_v1.json';before=registry.read_bytes();r=json.loads(before)
 if r['development_governance'].get('worker_binding_migration'):raise ValueError('migration_already_registered')
 er={k:r['development_governance'][k] for k in ('path','sha256')};env,base=envelope(R,er,datetime.datetime.now(datetime.timezone.utc))
 prior=json.loads(checked(R,r['development_supply']).read_bytes());verify_child(R,prior)
 if prior['delegated_allocation']['child_index']!=1:raise ValueError('predecessor_changed')
 prefix=[ref_at(R,checked(R,r['development_supply']))]
 if list((R/'11_packages/research_supply').glob('economic-loop-c01-governed-r9-child-0[23]')):raise ValueError('future_reservation_exists')
 request=json.loads((X/'migration/request.json').read_bytes());dp=X/'migration/governance-session/decision.json'
 if sha(dp.read_bytes())!='434cd8440f9ac1b2d96b71a526fa17bc669d01d5f2ca90afa857e3b1c54d8f6b':raise ValueError('operational_decision_changed')
 if prefix!=request['preserved_child_prefix']:raise ValueError('reserved_prefix_changed')
 now=datetime.datetime.now(datetime.timezone.utc);node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
 if (now-datetime.datetime.fromisoformat(node['timestamp'].replace('Z','+00:00'))).total_seconds()>180:raise ValueError('worker_stale')
 target=request['target_worker_identity']
 actual={'version':node['worker_version'].lstrip('Vv'),'source_hash':node['runtime_source_hash'],'package_hash':node['package_hash'],'manifest_identity_hash':node['manifest_identity_hash']}
 if actual!=target or desired_worker_identity(R)!=target or node.get('current_task'):raise ValueError('worker_binding_or_busy')
 active=[p for p in r['programs'] if p.get('enabled')]
 if len(active)!=1:raise ValueError('program_owner')
 selection,evidence=program_runtime(json.loads(checked(R,active[0]).read_bytes()),R,deadline_monotonic=time.monotonic()+25)
 if selection['status']!='BUDGET_COMPLETE' or len(evidence)!=1:raise ValueError('repaired_terminal_required')
 rows=rounds_at(R,prior)
 if any(not q.get('decision') for q in rows):raise ValueError('unresolved_request')
 if decision(prior,rows,selection['status'],now)['status']!='WAIT_BOUNDED_ALLOCATION_REVIEW':raise ValueError('ordinary_terminal_gate')
 wrapper={'request':request,'request_sha256':'e26559671baf752adb2abc0defeb9bf3d39a7b76f545309201579e3412404b5e','decision_reference':ref_at(R,dp)}
 D.mkdir();wp=D/'approved-migration.json';frozen(wp,encoded(wrapper));mr=ref_at(R,wp)
 history=prior['delegated_allocation']['prior_policies']+prefix
 preview=make_bound_child(R,env,base,er,2,history,mr);inherited_feedback(R,preview);material_context(R,preview)
 if preview['worker_identity']!=target:raise ValueError('preview_target')
 after=copy.deepcopy(r);after['development_governance']['worker_binding_migration']=mr
 frozen(D/'registry-before.json',before);frozen(D/'registry-after.json',encoded(after))
 frozen(D/'intent.json',encoded({'acceptance_event':event,'operational_decision':ref_at(R,dp),'preview':preview,'no_new_budget':True}))
 replace_checked(registry,before,encoded(after))
 receipt={'at':now.isoformat(),'status':'APPROVED_FUTURE_WORKER_BINDING_REGISTERED','migration':mr,'acceptance_event':event['event_id'],'independent_signed_sha256':sha(ab),'operational_decision_sha256':sha(dp.read_bytes()),'registry_before_sha256':sha(before),'registry_after_sha256':sha(registry.read_bytes()),'original_child_preserved':prefix,'target_worker':actual,'original_program':selection,'tasks_created':0,'new_budget':0,'refund':0,'next_consumer':'existing observer_candidate_bridge natural schedule','remaining_max_proposals':4,'remaining_max_economic_runs':2,'remaining_reserved_worker_seconds':4800,'expires_at':env['expires_at']}
 frozen(D/'receipt.json',encoded(receipt));print(json.dumps(receipt))
''',80)
save('resume-governance-r9/native-export-recovery/migration-activation.json',v);print(json.dumps(v,indent=2))
