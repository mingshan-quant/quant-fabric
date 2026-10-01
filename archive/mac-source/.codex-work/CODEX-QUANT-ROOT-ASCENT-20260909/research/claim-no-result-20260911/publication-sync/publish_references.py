"""Bind this correction to the existing mission index; no new work queue."""
import base64,json,shlex,subprocess
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import base64,json,sys,hashlib
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
F=D/'research/claim-no-result-20260911';K=D/'knowledge-closure-20260911-claim-fault'
H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent))
from deploy_api_pin_guard import host_identity,sha,frozen,record,metadata,install,deployment_lock
host_identity()
payload=json.load(sys.stdin)
K.mkdir(exist_ok=True)
for name,encoded in payload.items():
    assert name in {'cloud-custody.json','delivery-entry.md','package-receipt.json','publish_references.py'}
    b=base64.b64decode(encoded,validate=True);assert len(b)<65536
    p=K/name
    if p.exists():assert p.read_bytes()==b
    else:frozen(p,b)
if (K/'reference_receipt.json').exists():
    print((K/'reference_receipt.json').read_text());sys.exit(0)
sys.path.insert(0,str(R/'10_scripts'));import observer_knowledge_projection as k
at=datetime.now(timezone.utc).isoformat()
freeze=json.loads((F/'freeze_receipt.json').read_bytes())
assert sha((F/'supporting_manifest.json').read_bytes())==freeze['manifest_sha256']=='afe502da2e97a83a1ed3da988838fed352f35b5ab0161514135ad23c1c45f311'
refs={
 'source_record':('source-reference.json',{'at':at,'source_path':str((F/'source.txt').relative_to(D)),'sha256':sha((F/'source.txt').read_bytes()),'source_url':'https://drive.google.com/file/d/1SNsE61rn_3VbAYRRZYASns11a2Lz-rtG/view','same_mission':True}),
 'coordination':('coordination.json',{'at':at,'role':'BUILDER_SUPPORTING_DELIVERY_NOT_ACCEPTANCE','delivery_path':str((F/'DELIVERY.md').relative_to(D)),'delivery_sha256':sha((F/'DELIVERY.md').read_bytes()),'manifest_path':str((F/'supporting_manifest.json').relative_to(D)),'manifest_sha256':freeze['manifest_sha256'],'independent_package_path':str((F/'independent_acceptance_package.json').relative_to(D)),'original_task':'root-ascent-20260909-v10-calendar-control-001','original_status':'SETTLED_EXPIRED_NOT_REOPENED','original_execution':'UNKNOWN','original_output_recovered':False,'new_economic_evidence':0,'budget_remaining':0,'repair':'LEASE_REPLY_REPLAY_BOUNDED_BY_ORIGINAL_AUTHORITY','builder_tests':64,'real_non_economic_canary':'root-ascent-20260909-v10-claim-reply-canary-001','canary_result_commit':2945,'native_review':'STOPPED_WAIT_OWNER_ATTENDANCE','canonical_accepted':False,'new_economic_attempts':0,'worker_manual_action_required':False}),
 'google_upload':('cloud-reference.json',json.loads((K/'cloud-custody.json').read_bytes()))}
for _,(name,data) in refs.items():record(K/name,data)
with deployment_lock(),k.writer(D/'knowledge'):
    index=D/'knowledge/delivery-checkpoint.json';old=index.read_bytes()
    assert sha(old)=='cc8ece3c3f7017b3b2bdf0166ba686d94b64f1a7e56bc9959f99eb01d7ab0f76','INDEX_CHANGED'
    frozen(K/'index.preimage.json',old);data=json.loads(old)
    for row in data['entries']:
        if row['role'] in refs:
            name,_=refs[row['role']];p=K/name
            row.update(path=str(p.relative_to(D)),sha256=sha(p.read_bytes()),recorded_at=at)
    new=(json.dumps(data,sort_keys=True,indent=2)+'\n').encode()
    frozen(K/'index.successor.json',new);install(index,new,metadata(index),expected_sha256=sha(old))
    projection=k.project_status(R)
    assert all(x['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE' for x in projection['payload']['runtime_facts']['knowledge_delivery']['records'])
receipt={'at':at,'status':'REFERENCES_INSTALLED_WAIT_NATURAL_CONSUMPTION','index_sha256':sha(new),'manifest_sha256':freeze['manifest_sha256'],'manual_projection_commit':False,'new_queue':False,'approval_started':False,'frozen_R2_R3_changed':False}
record(K/'reference_receipt.json',receipt);print(json.dumps(receipt))
'''
names=['cloud-custody.json','delivery-entry.md','package-receipt.json','publish_references.py']
cmd=['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)]
p=subprocess.run(cmd,input=json.dumps({n:base64.b64encode((A/n).read_bytes()).decode() for n in names}).encode(),capture_output=True,timeout=60)
(A/'references.stdout').write_bytes(p.stdout);(A/'references.stderr').write_bytes(p.stderr)
print(p.stdout.decode())
if p.returncode:raise SystemExit(p.stderr.decode())
