"""One evidence-gated same-allocation repair successor; existing observer owns dispatch."""
import json
from context import B,REMOTE,run,save,stage_files
save('repair-allocation-stage.json',stage_files([B/'repair_allocation125.py',B/'test_repair_allocation125.py']))
code='BASE='+repr(REMOTE)+r'''
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'));sys.path.insert(0,str(B))
from repair_allocation125 import successor
from research_development_supply import canonical_request,rounds_at
from research_development_supply_contract import digest,validate_policy
from worker_dispatch_gate import evaluate_worker_dispatch
s=importlib.util.spec_from_file_location('prior_cas',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
reg=R/'09_configs/research_programs_v1.json';outdir=B/'same-allocation-repair1'
assert hashlib.sha256((R/'00_root_seed/current_root_package.json').read_bytes()).hexdigest()=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
tid='economic-loop-supply-c01-preflight-v125-001'
with io.lock(Path('/run/lock/quant-fabric-research-observer.lock')),io.lock(R/'14_ledgers/.research_program_admission.lock'):
 before=reg.read_bytes();registry=json.loads(before);ref=registry['development_supply']
 oldpath=R/'11_packages/research_supply/economic-loop-supply-c01-20260919/policy.json'
 oldraw=oldpath.read_bytes();old=json.loads(oldraw)
 assert ref=={'enabled':True,'path':str(oldpath.relative_to(R)),'sha256':io.sha(oldraw)}
 assert io.sha(oldraw)=='7a3252b14039df30736b202fabe6acca587a77106bad989341b59caefed3d6f2'
 rounds=rounds_at(R,old)
 for row in rounds:
  p=row['directory']/'request.json';row['request_reference']={'path':str(p),'sha256':io.sha(p.read_bytes())}
 gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,task_risk_class='PACKAGE_ATTESTATION',task_type='worker_package_attestation')
 assert gate['dispatch_eligible'] is True,gate
 manifest=json.loads((R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
 identity={'version':'1.1.23.125','source_hash':manifest['source_hash'],'package_hash':manifest['package_hash'],
  'manifest_identity_hash':hashlib.sha256(json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()}
 assert identity=={'version':'1.1.23.125','source_hash':'ab831fa78451bd32ad348d53dd7b6354b8eeadb384915776d748f6fff13ae49b',
 'package_hash':'95735d8e632b1ddf7aca39cf579a048efc9f0b6807bb1bb330159d24682703c0',
 'manifest_identity_hash':'89311384138c2628a8734e8b896abcdbce9b96aedc37879942941046926d6485'}
 history=canonical_request(R,tid,3991);assert history['tasks'] and history['tasks'][-1]['status']=='completed'
 indexes=[x for x in history['evidence_index'] if x.get('evidence_type')=='deepseek_harness_attestation']
 assert indexes and len({x['content_sha256'] for x in indexes})==1
 index=indexes[-1];assert Path(index['stored_as']).name==index['stored_as']
 p=R/'03_evidence/inbox'/index['stored_as'];raw=p.read_bytes();assert io.sha(raw)==index['content_sha256']
 ev=json.loads(raw);ev=ev.get('evidence',ev);proof=ev['attestation']
 a=index['producer_attestation'];lineage=a['lineage'];runtime=a['runtime_identity']
 assert a['attestation_status']=='VERIFIED' and a['runtime_identity_match'] is True and a['authenticated_scope']=='node_bound' and not a.get('conflicts')
 assert lineage['task_id']==tid and lineage['claim_id']==history['tasks'][-1]['claim_id']
 assert ev['task_id']==tid and ev['node_id']=='local-01' and ev['status_ok'] is True and ev['attestation_scope']=='research_profile_v1'
 assert runtime['worker_version'].lstrip('Vv')==identity['version'] and all(runtime[k]==identity[k] for k in ('source_hash','package_hash','manifest_identity_hash'))
 assert proof['status_ok'] is True and proof['model_calls']==0 and proof['no_model_call'] is True
 assert proof['temporary_files_cleaned'] is True and proof['persistent_config_changed'] is False
 assert proof['helper_sha256']=='4c5af208d81de523ccf7b10fa75685b1c6718188561cab36ffb8cf363be54b42'
 assert all(proof['profile_identity'][k]==old['research_profile'][k] for k in ('guard_sha256','pins_sha256','contract','policy'))
 repair_proof={'status_ok':True,'scope':'research_profile_v1','no_model_call':True,'worker_identity':identity,'task_id':tid,
  'evidence':{'path':str(p),'sha256':io.sha(raw),'commit_seq':index['_v8_commit_seq'],'claim_id':lineage['claim_id']}}
 new=successor(old,rounds,identity,repair_proof);validate_policy(new,datetime.datetime.now(datetime.timezone.utc))
 newraw=io.encoded(new);path=R/'11_packages/research_supply'/new['policy_id']/'policy.json'
 io.frozen(path,newraw);io.frozen(outdir/'registry.preimage.json',before)
 registry['development_supply']={'enabled':True,'path':str(path.relative_to(R)),'sha256':io.sha(newraw)}
 after=io.encoded(registry);io.frozen(outdir/'registry.successor.json',after);io.replace_checked(reg,before,after)
 receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'SAME_ALLOCATION_REPAIR_ACTIVE',
  'old_policy':ref,'new_policy':registry['development_supply'],'new_policy_identity':digest(new),
  'registry_before':io.sha(before),'registry_after':io.sha(after),'preflight':repair_proof,
  'budget_old':old['budget'],'budget_remaining':new['budget'],'reservation_refunded':False,
  'expiry_unchanged':new['expires_at'],'old_request_and_decision_preserved':True,
  'dispatch_owner':'existing observer_candidate_bridge','direct_task_write':False,'economic_acceptance':False}
 io.frozen(outdir/'receipt.json',io.encoded(receipt))
print(json.dumps(receipt))
'''
out=run(code,90);save('same-allocation-repair1.json',out);print(json.dumps(out))
