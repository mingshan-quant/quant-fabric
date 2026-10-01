"""Freeze supporting same-Mission proof, no acceptance registration or execution."""
import base64,json,shlex,subprocess
from pathlib import Path
A=Path(__file__).resolve().parent
REMOTE=r'''
import base64,hashlib,json,sys
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';A=D/'sop-closure-20260910T141900Z'
sys.path.insert(0,str(D/'research'));from deploy_api_pin_guard import host_identity,sha,frozen,record
host=host_identity()
for name,encoded in json.load(sys.stdin).items():
    assert '/' not in name and not name.startswith('.')
    raw=base64.b64decode(encoded,validate=True);assert len(raw)<100000
    p=A/name
    if p.exists():assert p.read_bytes()==raw,name
    else:frozen(p,raw)
reg=R/'14_ledgers/canonical_delivery_registry_state.json';data=json.loads(reg.read_bytes())
ids={'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd','4afded678f8adebcd1586e79d679118cb3f2e5f1795a4656eb5c1ba02c05be0f'}
rows=[{k:x.get(k) for k in ['delivery_identity','manifest_sha256','status','canonical_accepted','acceptance_evidence_sha256','notification_ack']} for x in data.get('deliveries',[]) if x.get('delivery_identity') in ids]
record(A/'registry_observation.json',{'at':datetime.now(timezone.utc).isoformat(),'source':str(reg),'source_sha256':sha(reg.read_bytes()),'rows':rows,'not_independent_acceptance':True})
proof=json.loads((A/'observation-final.json').read_bytes())
assert proof['same_snapshot'] and proof['hub_has_sop_reference'] and proof['mac_has_sop_reference']
events=proof['hub']['natural_observer_events'];assert events and events[-1]['cloud']['attempts']==0
assert events[-1]['local']['revision']==95
live={}
for name in ['observer_candidate_bridge.py','qf_knowledge_publication/consumer.py','qf_knowledge_publication/publisher.py','qf_knowledge_publication/native_backend.py','qf_knowledge_publication/contract.py','qf_knowledge_publication/reader.py','observer_knowledge_projection.py','mission_live_facts.py']:
    p=R/'10_scripts'/name;live[str(p)]={'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size}
record(A/'runtime_bindings.json',{'at':datetime.now(timezone.utc).isoformat(),'files':live,'no_hermes_agent_or_native_review_started':True})
files=[]
for p in sorted(A.rglob('*')):
    if p.is_file() and not p.is_symlink() and p.name not in {'supporting_manifest.json','freeze_receipt.json'}:
        raw=p.read_bytes();files.append({'path':str(p.relative_to(A)),'sha256':sha(raw),'bytes':len(raw)})
manifest={'mission':D.name,'artifact_kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET',
    'registry_role':'PACKAGE_MANIFEST_DEPENDENCY','builder_only':True,'canonical_acceptance':False,
    'independent_acceptor':'existing qualified Hermes path, stopped pending explicit Owner attendance',
    'source_sha256':'b13cb174f9a7d2f4ede41d17bf8d8fd7aadea1cbf3fe5d46a50f7c0cffcfb081',
    'original_frozen_R2_R3_unchanged_by_this_increment':True,'files':files}
record(A/'supporting_manifest.json',manifest)
out={'at':datetime.now(timezone.utc).isoformat(),'host':host,'manifest_sha256':sha((A/'supporting_manifest.json').read_bytes()),
    'status':'BUILDER_INCREMENT_WITH_OWNER_AUTH_BUDGET_AND_ACCEPTANCE_GAPS','natural_local_publication_revision':95,
    'natural_cloud_consumer':'WAIT_GOOGLE_OFFLINE_GRANT_ZERO_NETWORK_ATTEMPTS','natural_mac_revision':95,
    'drive_revision':95,'drive_initiator':'CURRENT_CODEX_SESSION','new_economic_evidence':0,
    'raw_observer_object_sha256':events[-1]['raw_object_sha256'],'independent_acceptance':False,'registry_rows':rows}
record(A/'freeze_receipt.json',out);print(json.dumps(out))
'''
names=['AUTH_OPERATOR.md','observe.py','observation-before.json','observation-natural.json','observation-final.json',
       'handoff-before.md','handoff-natural.md','handoff-final.md','handoff_drive_receipt.json','handoff_drive_metadata.json','freeze.py']
p=subprocess.run(['ssh','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','ConnectTimeout=10','root@47.239.19.85',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -c '+shlex.quote(REMOTE)],
    input=json.dumps({n:base64.b64encode((A/n).read_bytes()).decode() for n in names}).encode(),capture_output=True,timeout=40)
(A/'freeze.stdout').write_bytes(p.stdout);(A/'freeze.stderr').write_bytes(p.stderr)
print(p.stdout.decode())
if p.returncode:raise SystemExit(p.stderr.decode())
