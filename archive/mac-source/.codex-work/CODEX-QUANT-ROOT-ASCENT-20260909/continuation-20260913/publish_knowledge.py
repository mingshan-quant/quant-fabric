"""Advance existing source/coordination/publication references exactly once."""
from datetime import datetime,timezone
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import urllib.request
B=Path(__file__).resolve().parent;D=B.parent
K=D/'knowledge-closure-20260913-continuation'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):
 with p.open('x') as f:json.dump(d,f,ensure_ascii=False,indent=2)

def main():
 for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
  assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
 receipt=json.loads((B/'frozen-receipt.json').read_bytes());facts=json.loads((B/'delivery-facts.json').read_bytes())
 assert sha(Path(receipt['manifest']['path']))==receipt['manifest']['sha256']
 K.mkdir(exist_ok=False)
 at=datetime.now(timezone.utc).isoformat()
 source={'mission':D.name,'at':at,'received':json.loads((B/'receipt.json').read_bytes()),
  'source_path':str(B/'owner-continuation.txt'),'source_sha256':sha(B/'owner-continuation.txt'),
  'source_google_verified':{'file_id':'1TlhgONo-fsZk7xAs_N8fNC02BmFmH1-Q','sha256':sha(B/'owner-continuation.txt'),
   'full_utf8_readback':True,'evidence':str(B/'google-source-readback.json')},
  'no_recreated_mission':True,'no_new_budget_grant':True}
 save(K/'source-reference.json',source)
 cloud=json.loads((B/'google-package-receipt.json').read_bytes())
 cloud.update(mission=D.name,at=at,unattended_hub_publication=False,
  native_preflight_evidence=str(B/'interfaces.json'),
  native_gap='Selected existing publisher lacks its desktop client and offline refresh grant; connector is a distinct session path.',
  final_current_summary_and_mac_readbacks=str(B/'final-publication-receipt.json'))
 save(K/'cloud-reference.json',cloud)
 coordination={'mission':D.name,'at':at,'same_mission':True,'whole_mission_complete':False,
  'status':'SCOPED_ENGINEERING_DELTA_DEPLOYED_FORMAL_ACCEPTANCE_OPEN',
  'frozen_manifest':receipt['manifest'],'frozen_delivery':receipt['delivery'],
  'registry_discovery':receipt['registry_discovery'],'qualified_review_claimed':False,
  'next_receiver':'Existing Hermes qualified acceptance intake; discovery/notification is not review claim or signed decision',
  'next_research_receiver':'Hermes research governance and same-Mission engineering, using prepared exact public inputs and explicit remaining execution/reopen/allocation conditions',
  'economic_evidence_delta':0,'new_economic_budget_granted':False,
  'research_preparation':facts['research_preparation'],
  'Hub_Hermes':facts['hub_model_and_runtime'],
  'worker':facts['worker_observation'],
  'morning_schedule':'06:00 BJT seal / 06:05 same artifact delivery; unchanged',
  'cleanup_scoped_net_bytes_lower_bound':98328576,
  'whole_mission_net_disk_reduction_claimed':False,
  'google_session_originals':'CURRENT_SOURCE_REUSED_AFTER_FULL_READBACK; NEW_DELIVERY_UPLOAD_RECEIPT_BOUND',
  'google_unattended':'BLOCKED_SELECTED_PUBLISHER_OFFLINE_ACCOUNT_GRANT_NOT_PRESENT',
  'final_publication_receipt_location':str(B/'final-publication-receipt.json'),
  'old_approval_sessions':'remain stopped; no new native approval requested or answered',
  'canonical_acceptance':False,'remaining_obligations':facts['open_obligations']}
 save(K/'coordination.json',coordination)
 spec=importlib.util.spec_from_file_location('existing_writer',D/'offline-collaboration-20260911/existing_index_writer.py')
 w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
 with w.LOCK.open('a+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  before=w.INDEX.read_bytes();index=json.loads(before);existing={x['role']:x for x in index['entries']}
  assert existing['coordination']['path']=='knowledge-closure-20260912-received-publication/coordination-integrated-r1.json','OTHER_WRITER_ADVANCED_RECONCILE_FIRST'
  for role,name in [('source_record','source-reference.json'),('coordination','coordination.json'),('google_upload','cloud-reference.json')]:
   existing[role]={'role':role,'path':K.name+'/'+name,'sha256':sha(K/name),'recorded_at':at}
  index['entries']=[existing[x['role']] for x in index['entries']]
  for e in index['entries']:w.validate_entry(e)
  with (K/'index-preimage.json').open('xb') as f:f.write(before)
  w.atomic_json(w.INDEX,index)
 r=subprocess.run([sys.executable,'-B','/opt/quant-fabric/10_scripts/observer_knowledge_projection.py','--apply'],capture_output=True,text=True,timeout=30)
 assert r.returncode==0,r.stderr
 result={'at':at,'index_before_sha256':hashlib.sha256(before).hexdigest(),'index_after_sha256':sha(w.INDEX),
  'projection':json.loads(r.stdout),'coordination_path':str(K/'coordination.json'),
  'coordination_sha256':sha(K/'coordination.json'),'canonical_acceptance':False,'new_scheduler':False}
 save(B/'knowledge-index-receipt.json',result);print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
