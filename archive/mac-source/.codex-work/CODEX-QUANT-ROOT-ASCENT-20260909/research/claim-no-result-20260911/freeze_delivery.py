"""Freeze same-Mission supporting delivery; never grant independent acceptance."""
from pathlib import Path
from datetime import datetime,timezone
import json
import os
import sqlite3
import stat
import sys
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
F=D/'research/claim-no-result-20260911'
sys.path.insert(0,str(D/'research'))
from deploy_api_pin_guard import host_identity,sha,services,health
from build_frozen_program import freeze
host=host_identity()
live=R/'06_services/cloud-hub-api'
assert sha((live/'main.py').read_bytes())=='820fcafae937d3388465a42e9360d615cb597d8906a504b6ba658cd4e7b88fab'
assert sha((live/'qf_claim_reply_cache.py').read_bytes())=='507ca3007ac18bed1a71a6cc7c2c2e7e2c71332bbcfa6cdd90f445571f7549df'
settlement=D/'research/calendar-control-20260911/settlement.json'
assert sha(settlement.read_bytes())=='4583431af98b64e2b028e6cffec62d996d365b740496e199cd0272de7c9b9588'
node=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
assert node['runtime_source_hash']=='c74ecba8e0fba02488c4735cb37966f4963519c766d097f71b122bb1a8b13f51'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
ids=['root-ascent-20260909-v10-calendar-control-001','root-ascent-20260909-v10-claim-transport-canary-001',
     'root-ascent-20260909-v10-claim-custody-readonly-001','root-ascent-20260909-v10-claim-custody-readonly-002',
     'root-ascent-20260909-v10-claim-reply-canary-001']
tasks=[]
for tid in ids:
    rows=c.execute("SELECT commit_seq,ledger_path,payload_json,payload_sha256 FROM outbox WHERE json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal",(tid,)).fetchall()
    states=[(seq,json.loads(raw),pin) for seq,p,raw,pin in rows if p.endswith('/tasks.jsonl')]
    seq,t,pin=states[-1]
    results=[(seq,json.loads(raw),pin) for seq,p,raw,pin in rows if p.endswith('/results.jsonl')]
    evidence=[(seq,json.loads(raw),pin) for seq,p,raw,pin in rows if p.endswith('/evidence_index.jsonl')]
    tasks.append({'task_id':tid,'status':t['status'],'latest_commit':seq,'latest_payload_sha256':pin,
                  'result_count':len(results),'evidence_count':len(evidence),
                  'result_fence_status':t.get('result_fence_status'),
                  'economic_evidence':False,'canonical_absorption_is_engineering_not_final_acceptance':tid!=ids[0]})
c.close()
assert tasks[0]['status']=='expired' and tasks[0]['result_count']==0 and tasks[0]['evidence_count']==0
assert all(t['status']=='completed' and t['result_count']==1 and t['evidence_count']==1 for t in tasks[1:])
cache=live/'.claim_reply_cache'
s=cache.lstat();assert stat.S_IMODE(s.st_mode)==0o700 and stat.S_ISDIR(s.st_mode)
cache_modes=[stat.S_IMODE(p.lstat().st_mode) for p in cache.iterdir()]
assert all(m==0o600 for m in cache_modes)
at=datetime.now(timezone.utc).isoformat()
freeze(F/'final_runtime_proof.json',{'at':at,'host':host,'tasks':tasks,
  'root_pointer_sha256':sha((R/'00_root_seed/current_root_package.json').read_bytes()),
  'services':services(),'health':health(),'worker':{k:node.get(k) for k in ('worker_version','runtime_source_hash','runtime_instance_id','timestamp','current_task','startup_owner')},
  'lease_cache':{'directory_mode':'0700','file_modes':cache_modes,'entry_count':len(cache_modes),'contents_read_or_exported':False},
  'original_settlement_sha256':sha(settlement.read_bytes()),'new_economic_evidence':0,'original_engine_execution':'UNKNOWN',
  'original_output_recovered':False,'root_cause_confidence':'HIGH_SUPPORTED_BY_TIMED_LOG_AND_CODE_REPRODUCTION_NOT_PACKET_CAPTURE',
  'native_acceptance':json.loads((D/'approval-20260910-055218/launch_end.json').read_bytes()),
  'google_unattended_publication':json.loads((D/'knowledge/native-publication/consumer-state.json').read_bytes()),
  'frozen_R2_R3_modified':False,'final_independent_acceptance':False})
files=[]
for p in sorted(F.rglob('*')):
    if not p.is_file() or p.is_symlink() or '__pycache__' in p.parts:continue
    rel=str(p.relative_to(F))
    if p.name in ('supporting_manifest.json','freeze_receipt.json') or rel.startswith('publication-sync/'):continue
    role='BUILDER_SOURCE_OR_PROOF'
    if rel.startswith('received/'):role='ORIGINAL_ENGINEERING_RETURN_COPY'
    elif rel.startswith('transaction-'):role='PREIMAGE_PUBLICATION_CUSTODY'
    elif rel.startswith('worker-v'):role='VERSIONED_WORKER_PACKAGE_DEPENDENCY'
    elif 'prepublication' in rel or rel=='Collect-ClaimCustody.ps1':role='UNPUBLISHED_OR_UNUSED_DRAFT'
    files.append({'path':rel,'bytes':p.stat().st_size,'sha256':sha(p.read_bytes()),'role':role})
manifest={'mission':D.name,'generated_at':at,'artifact_kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET',
   'registry_role':'PACKAGE_MANIFEST_DEPENDENCY','builder_only':True,'canonical_acceptance':False,
   'original_frozen_R2_R3_unchanged':True,'scope':'same-contract claim-no-result corrective obligation',
   'private_lease_cache_excluded':True,'files':files}
freeze(F/'supporting_manifest.json',manifest)
receipt={'at':at,'status':'BUILDER_DELIVERY_READY_NATIVE_INDEPENDENT_ACCEPTANCE_STOPPED',
         'manifest_sha256':sha((F/'supporting_manifest.json').read_bytes()),
         'runtime_proof_sha256':sha((F/'final_runtime_proof.json').read_bytes()),
         'source_sha256':sha((F/'source.txt').read_bytes()),'economic_delta':0,
         'independent_acceptance':False,'entry':str(F/'DELIVERY.md')}
freeze(F/'freeze_receipt.json',receipt)
print(json.dumps(receipt))
