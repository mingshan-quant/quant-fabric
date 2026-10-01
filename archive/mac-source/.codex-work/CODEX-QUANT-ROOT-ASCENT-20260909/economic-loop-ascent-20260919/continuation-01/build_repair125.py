"""Freeze the reviewed repair, retaining exact formal124 recovery bytes."""
import datetime,hashlib,io,json,zipfile
from pathlib import Path
B=Path(__file__).resolve().parent;S=B/'worker125-repair'
BASE=B/'worker-publication/targets/v125/base-v124';N='local-worker-client_windows_v1'
def sha(x):return hashlib.sha256(x).hexdigest()
def enc(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def freeze(p,b):
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():assert p.read_bytes()==b,p
 else:
  with p.open('xb') as f:f.write(b)
proof=json.loads((B/'worker125-closure-proof.json').read_bytes())
assert proof['passed'] is True and proof['helper_sha256']==sha((S/'deepseek_harness_canary.py').read_bytes())
assert proof['client_sha256']==sha((S/'local_worker_client.py').read_bytes())
old=(BASE/(N+'.zip')).read_bytes();oldraw=(BASE/(N+'_manifest.json')).read_bytes();manifest=json.loads(oldraw)
assert sha(old)=='7e7db12d3b23c9af3b49962c6e016cd4dbbce3ff4c75560121b74ee819dcd94b'
assert sha(oldraw)=='5b21ca07ffde28679bd5a0691469358da191c0d562e3879906ef6b3f0d190e7f'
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
base={'version':'1.1.23.124','archive':sha(old),'manifest':sha(oldraw),'source':manifest['source_hash']}
manifest.update(worker_version='V1.1.23.125',current_worker_version='V1.1.23.125',manifest_id=N+'_V1.1.23.125',
 generated_at=stamp,updated_at=stamp,source_hash=sha(members['local_worker_client.py']),package_hash=sha(archive),zip_sha256=sha(archive),
 package_size_bytes=len(archive),files=[{'path':n,'sha256':sha(b)} for n,b in sorted(members.items())],
 based_on_local_release=base,candidate_status='LOCAL_FROZEN_REPAIR_CANDIDATE',published=False,
 rollback={'scope':'coherent124 through native update only; no Windows reverse proof claimed','base':base})
manifest.pop('publication_artifact_provenance',None)
manifest['real_research_profile_guard']['helper_sha256']=sha(members['deepseek_harness_canary.py'])
manifest['notes']+='\nV1.1.23.125: REM annotation arrows and expansion-looking text are inert parser data, never passed to CMD; command chains, pipes and continuations still fail. Preserve implemented paired capability across version bumps. Existing124 identity/environment/guard protections and budgets unchanged. Actual Windows proof pending.'
raw=enc(manifest)+b'\n';pins={'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']}
receipt={'schema_version':'worker125_repair_frozen_receipt_v1','status':'LOCAL_FROZEN_REPAIR_CANDIDATE','base':base,
 'target_version':'1.1.23.125','target':pins,'manifest_identity_sha256':sha(enc(manifest)),
 'changed_members':changed,'added_members':[],'member_hashes':{n:sha(members[n]) for n in changed},
 'published':False,'dispatched':False,'runtime_transport_proved':False,'builder_tests':proof,
 'actual124_diagnostic_evidence_sha256':'a7d332487117c9c1cd347e915f492fc174075c9a27bbbe35c9ab436f2f1eb510'}
O=S/'release125';freeze(O/(N+'_v125.zip'),archive);freeze(O/(N+'_v125_manifest.json'),raw);freeze(O/'RECEIPT.json',enc(receipt)+b'\n')
print(json.dumps({'receipt_sha256':sha(enc(receipt)+b'\n'),'target':pins,'path':str(O)}))
