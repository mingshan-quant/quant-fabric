"""One same-Mission delta: custody registration only, not acceptance or budget."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import sys
import urllib.request

B=Path(__file__).resolve().parent;D=B.parent;R=Path('/opt/quant-fabric');F=B/'frozen'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,value):
 with p.open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n')
def ref(p,role):
 assert p.is_file() and not p.is_symlink(),str(p)
 return {'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size,'role':role}

def main():
 for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
  assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
 assert sha(R/'00_root_seed/current_root_package.json')=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
 old=D/'integrated-20260912/frozen/delivery-manifest.json'
 assert sha(old)=='7d06d9cc7150ea4d83405df7d3cea0a1efb0807a5d5c3c053df24853ed75664e'
 facts=json.loads((B/'delivery-facts.json').read_bytes())
 assert not facts['independent_acceptance'] and not facts['whole_mission_complete']
 runtime=json.loads((B/'runtime-final.json').read_bytes())
 evidence=[]
 for entry in json.loads((B/'freeze-inputs.json').read_bytes()):
  p=Path(entry['path']);assert p.is_relative_to(D) or p==R/'04_reports/integrated_ascent_accept_capacity_20260912_R1.json'
  assert sha(p)==entry['sha256'],str(p)
  evidence.append(ref(p,entry['role']))
 F.mkdir(exist_ok=False);(F/'sources').mkdir()
 deployed=[]
 for rel in ('10_scripts/v81_information_gain_controller.py',
             '11_packages/local-worker-client_windows_v1/local_worker_client.py',
             '11_packages/local-worker-client_windows_v1/deepseek_harness_canary.py',
             '11_packages/local-worker-client_windows_v1_manifest.json'):
  p=R/rel;target=F/'sources'/p.name;shutil.copyfile(p,target)
  deployed.append({**ref(p,'DEPLOYED_RUNTIME_SHA256'),'frozen_path':str(target)})
 assert deployed[0]['sha256']==facts['sign_runtime_sha256']
 assert deployed[1]['sha256']==runtime['worker']['runtime_source_hash']
 assert deployed[3]['sha256']==runtime['manifest_file_sha256']
 for name in ('DELIVERY.md','ACCEPTANCE-DELTA.md','delivery-facts.json','runtime-final.json'):
  shutil.copyfile(B/name,F/name)
 files=[ref(p,'FROZEN_BUILDER_ARTIFACT') for p in sorted(F.rglob('*')) if p.is_file()]
 manifest={'manifest_id':'QF-20260913-INTEGRATED-R1-VERIFICATION-CAPACITY-CONTINUATION',
  'task_id':D.name,'builder':'OpenAI Codex','registry_role':'CURRENT_FROZEN_DELIVERY',
  'immutable_delivery_manifest':True,'created_at':datetime.now(timezone.utc).isoformat(),
  'status':'BUILDER_DELTA_READY_REVIEW_PENDING_OTHER_OBLIGATIONS_OPEN',
  'active_root_sha256':'30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619',
  'independent_acceptance':False,'parent_delivery':ref(old,'PRESERVED_ORIGINAL_FROZEN_SCOPE'),
  'supersede_semantics':'Correct only the identified producer/helper and diagnostic claims; preserve original freeze, all old results and independent applicable sub-conclusions. Not a whole-scope acceptance or research reopen.',
  'criteria_authority':'Original Owner Mission/SOP and frozen ACCEPTANCE.md; delta is evidence navigation only',
  'files':files,'deployed_runtime':deployed,'evidence_references':evidence}
 save(F/'delivery-manifest.json',manifest)
 for p in F.rglob('*'):
  if p.is_file():p.chmod(0o444)
 sys.path.insert(0,str(R/'10_scripts'));import canonical_delivery_registry as registry
 with registry.LOCK.open('a+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  rows=registry.read_jsonl(registry.LEDGER);known={str(x.get('event_id') or '') for x in rows}
  changes=registry.discover_new(known,rows)
  state=registry.project(registry.read_jsonl(registry.LEDGER),changes)
  registry.atomic_json(registry.STATE,state);registry.atomic_json(registry.REPORT,state)
 matches=[x for x in state['deliveries'] if x.get('manifest_path')==str(F/'delivery-manifest.json')]
 assert len(matches)==1 and matches[0]['canonical_accepted'] is False
 receipt={'at':datetime.now(timezone.utc).isoformat(),'manifest':ref(F/'delivery-manifest.json','FROZEN_DELIVERY_MANIFEST'),
  'delivery':ref(F/'delivery-facts.json','BUILDER_FACTS'),'registry_discovery':matches[0],
  'qualified_review_claimed':False,'acceptance_consumed':False,'acceptance_key_accessed':False,
  'original_frozen_manifest_unchanged':sha(old)}
 save(B/'frozen-receipt.json',receipt);print(json.dumps(receipt,ensure_ascii=False))

if __name__=='__main__':main()
