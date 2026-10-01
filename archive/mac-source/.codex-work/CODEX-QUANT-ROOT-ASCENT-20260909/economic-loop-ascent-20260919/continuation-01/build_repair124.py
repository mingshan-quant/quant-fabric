"""Freeze the reviewed repair, retaining exact formal123 recovery bytes."""
import datetime,hashlib,io,json,zipfile
from pathlib import Path
B=Path(__file__).resolve().parent;S=B/'worker124-repair'
BASE=B/'worker-publication/targets/v124/base-v123';N='local-worker-client_windows_v1'
def sha(x):return hashlib.sha256(x).hexdigest()
def enc(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def freeze(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==b,p
 else:
  with p.open('xb') as f:f.write(b)
proof=json.loads((B/'worker124-closure-proof.json').read_bytes())
assert proof['passed'] is True and proof['helper_sha256']==sha((S/'deepseek_harness_canary.py').read_bytes())
assert proof['client_sha256']==sha((S/'local_worker_client.py').read_bytes())
old=(BASE/(N+'.zip')).read_bytes();oldraw=(BASE/(N+'_manifest.json')).read_bytes();manifest=json.loads(oldraw)
assert sha(old)=='b6f9766737aaa2c5c9326e98c770848fb4d48691cb78a08a4eb31f84761dd37d'
assert sha(oldraw)=='96a02c41115390de771b742a12c5d33a9c45afb771b6936c6ccdc118767657e1'
with zipfile.ZipFile(io.BytesIO(old)) as z:previous={n:z.read(n) for n in z.namelist()}
members={n:(S/n).read_bytes() for n in previous}
changed=sorted(n for n in members if members[n]!=previous[n]);assert changed==['deepseek_harness_canary.py','local_worker_client.py']
for n,b in members.items():
 if n.endswith('.py'):compile(b,n,'exec')
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
 for n,b in sorted(members.items()):
  zi=zipfile.ZipInfo(n,(2026,9,19,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o100644<<16;z.writestr(zi,b)
archive=buf.getvalue();stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
base={'version':'1.1.23.123','archive':sha(old),'manifest':sha(oldraw),'source':manifest['source_hash']}
manifest.update(worker_version='V1.1.23.124',current_worker_version='V1.1.23.124',manifest_id=N+'_V1.1.23.124',
 generated_at=stamp,updated_at=stamp,source_hash=sha(members['local_worker_client.py']),package_hash=sha(archive),zip_sha256=sha(archive),
 package_size_bytes=len(archive),files=[{'path':n,'sha256':sha(b)} for n,b in sorted(members.items())],
 based_on_local_release=base,candidate_status='LOCAL_FROZEN_REPAIR_CANDIDATE',published=False,
 rollback={'scope':'coherent123 through native update only; no Windows reverse proof claimed','base':base})
manifest.pop('publication_artifact_provenance',None)
manifest['real_research_profile_guard']['helper_sha256']=sha(members['deepseek_harness_canary.py'])
manifest['notes']+='\nV1.1.23.124: bounded full-file conditional-home relay to reviewed native Node/DSH, no shell; child-only home semantics; prelaunch immutable identity and injection checks; model-free source/composition preflight. Existing model/provider, tools/request/token/time budgets unchanged. Runtime proof pending.'
raw=enc(manifest)+b'\n';pins={'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']}
receipt={'schema_version':'worker124_repair_frozen_receipt_v1','status':'LOCAL_FROZEN_REPAIR_CANDIDATE','base':base,
 'target_version':'1.1.23.124','target':pins,'manifest_identity_sha256':sha(enc(manifest)),
 'changed_members':changed,'added_members':[],'member_hashes':{n:sha(members[n]) for n in changed},
 'published':False,'dispatched':False,'runtime_transport_proved':False,'builder_tests':proof,
 'actual123_diagnostic_evidence_sha256':'c6947a07e4cd37bdb0929da3f432641e5292d7fca8f4c95356a51dad87672158'}
O=S/'release124';freeze(O/(N+'_v124.zip'),archive);freeze(O/(N+'_v124_manifest.json'),raw);freeze(O/'RECEIPT.json',enc(receipt)+b'\n')
print(json.dumps({'receipt_sha256':sha(enc(receipt)+b'\n'),'target':pins,'path':str(O)}))
