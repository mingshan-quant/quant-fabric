"""Read exact130 preflight and derive Main pins from a reviewed formal release."""
import argparse
import hashlib
import json
from context import B, run, save

p=argparse.ArgumentParser()
p.add_argument('--expected-release-sha256',required=True)
p.add_argument('--expected-publisher-delivery-sha256',required=True)
a=p.parse_args()
release=B/'completion-closure-r2/release130/RECEIPT.json'
assert hashlib.sha256(release.read_bytes()).hexdigest()==a.expected_release_sha256
rel=json.loads(release.read_bytes())
published=B/'worker-publication/targets/v130/delivery-staged-v130.json'
assert hashlib.sha256(published.read_bytes()).hexdigest()==a.expected_publisher_delivery_sha256
pub=json.loads(published.read_bytes())
assert pub['candidate']['sha256']==a.expected_release_sha256
formal=pub['preparation']
assert all(formal['target'][k]==rel['target'][k] for k in ('archive','source'))
out=run(r'''
import datetime,hashlib,json,sqlite3,time
from pathlib import Path
R=Path('/opt/quant-fabric');tid='economic-loop-supply-c01-preflight-v130-001'
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
deadline=time.monotonic()+10;c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
rows=[]
for seq,raw in c.execute("SELECT commit_seq,payload_json FROM outbox WHERE commit_seq>=4300 AND ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 30",(str(R/'14_ledgers/evidence_index.jsonl'),tid)):
 row=json.loads(raw)
 if row.get('evidence_type')!='deepseek_harness_attestation':continue
 name=row['stored_as']
 if Path(name).name!=name:raise ValueError('invalid_path')
 content=(R/'03_evidence/inbox'/name).read_bytes()
 if hashlib.sha256(content).hexdigest()!=row['content_sha256']:raise ValueError('raw_hash_mismatch')
 rows.append({'seq':seq,'index':row,'raw':json.loads(content)})
c.close()
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'rows':rows}))
''',40)
if out['rows']:
    save('preflight130-raw-inspection.json',out)
    assert len(out['rows'])==1
    row=out['rows'][0]
    policy={'contract':'qf_structured_completion_v130','reasoning_effort':'none','response_format':'json_object','thinking':'disabled'}
    trusted={'schema_version':'repair3_main_frozen_inputs_v1','issuer':'MAIN_REVIEWED_RELEASE',
        'review_reference':{'path':str(release),'sha256':a.expected_release_sha256,
            'publisher_delivery_path':str(published),'publisher_delivery_sha256':a.expected_publisher_delivery_sha256},
        'formal_manifest_sha256':formal['target']['manifest'],
        'worker_identity':{'version':'1.1.23.130','source_hash':rel['target']['source'],
            'package_hash':rel['target']['archive'],'manifest_identity_hash':formal['manifest_identity_sha256']},
        'helper_sha256':rel['members']['deepseek_harness_canary.py']['sha256'],
        'guard_sha256':rel['members']['qf_research_profile_guard.mjs']['sha256'],
        'pins_sha256':rel['members']['qf_research_profile_pins.json']['sha256'],
        'completion_policy':policy,
        'completion_policy_sha256':hashlib.sha256(json.dumps(policy,separators=(',',':')).encode()).hexdigest(),
        'preflight_task_id':'economic-loop-supply-c01-preflight-v130-001',
        'preflight_evidence_sha256':row['index']['content_sha256'],
        'preflight_evidence_commit_seq':row['seq'],
        'preflight_claim_id':row['index']['producer_attestation']['lineage']['claim_id']}
    save('main-trusted130.json',trusted)
    print(json.dumps({'trusted_sha256':hashlib.sha256((B/'main-trusted130.json').read_bytes()).hexdigest(),
        'preflight':{k:trusted[k] for k in trusted if k.startswith('preflight')},
        'actual_success_not_assumed':'repair3.prepare independently validates raw/authenticated completed preflight before activation'}))
else:
    print(json.dumps({'at':out['at'],'status':'PREFLIGHT_NOT_YET_OBSERVED'}))
