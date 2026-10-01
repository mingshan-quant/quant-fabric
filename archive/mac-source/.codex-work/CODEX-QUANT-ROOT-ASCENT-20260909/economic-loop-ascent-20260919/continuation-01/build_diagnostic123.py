"""Freeze diagnostic-only successor from the coherently read formal122 base."""
import copy
import hashlib
import io
import json
from pathlib import Path
import zipfile

B=Path(__file__).resolve().parent
S=B/'worker123-diagnostic'
BASE=B/'worker-publication/targets/v123/base-v122'
N='local-worker-client_windows_v1'
def sha(x):return hashlib.sha256(x).hexdigest()
def enc(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def freeze(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():assert p.read_bytes()==b,p
    else:
        with p.open('xb') as f:f.write(b)

old=(BASE/(N+'.zip')).read_bytes();raw=(BASE/(N+'_manifest.json')).read_bytes()
assert sha(old)=='4fb6cb5d92cb938069e991625458dee5425856892afe54370962c9fb75dea933'
assert sha(raw)=='7618191f6fa40ce7b5ca33aea22f09e6c267d6b3d49af4634dd499711b99f938'
manifest=json.loads(raw)
with zipfile.ZipFile(io.BytesIO(old)) as z:previous={n:z.read(n) for n in z.namelist()}
members={n:(S/n).read_bytes() for n in previous}
changed=sorted(n for n in members if members[n]!=previous[n])
assert changed==['deepseek_harness_canary.py','local_worker_client.py']
for n,b in members.items():
    if n.endswith('.py'):compile(b,n,'exec')
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w') as z:
    for n,b in sorted(members.items()):
        zi=zipfile.ZipInfo(n,(2026,9,19,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;zi.external_attr=0o100644<<16
        z.writestr(zi,b)
archive=buf.getvalue()
base={'version':'1.1.23.122','archive':sha(old),'manifest':sha(raw),'source':manifest['source_hash']}
manifest.update(worker_version='V1.1.23.123',current_worker_version='V1.1.23.123',manifest_id=N+'_V1.1.23.123',
 generated_at='2026-09-19T21:20:00Z',updated_at='2026-09-19T21:20:00Z',source_hash=sha(members['local_worker_client.py']),
 package_hash=sha(archive),zip_sha256=sha(archive),package_size_bytes=len(archive),
 files=[{'path':n,'sha256':sha(b)} for n,b in sorted(members.items())],
 based_on_local_release=base,candidate_status='LOCAL_FROZEN_DIAGNOSTIC_ONLY',published=False,
 rollback={'scope':'formal native122 successor only after gate; no Windows rollback claimed','base':base})
manifest.pop('publication_artifact_provenance',None)
manifest['real_research_profile_guard']['helper_sha256']=sha(members['deepseek_harness_canary.py'])
manifest['notes']+='\nV1.1.23.123 adds bounded redacted lexical diagnostic facts only. Unknown launcher acceptance and execution permissions are unchanged. Not a launcher repair; research remains blocked pending fresh proof.'
raw=enc(manifest)+b'\n'
pins={'archive':sha(archive),'manifest':sha(raw),'source':manifest['source_hash']}
receipt={'schema_version':'worker123_diagnostic_frozen_receipt_v1','status':'LOCAL_FROZEN_DIAGNOSTIC_ONLY',
 'base':base,'target_version':'1.1.23.123','target':pins,'manifest_identity_sha256':sha(enc(manifest)),
 'changed_members':changed,'added_members':[],'member_hashes':{n:sha(members[n]) for n in changed},
 'published':False,'dispatched':False,'model_execution_permitted':False,'launcher_fix_claimed':False,
 'tests':{'diagnostic':{'passed':7,'total':7},'transport':{'passed':13,'expected_failure':3,'closure_claim':False},
 'manifest_sha256':'50cb6a4b13080b9b1e7c48472e744566df5ca7f5ebc8c9878649cc8ec8883c7b'}}
O=S/'release123'
freeze(O/(N+'_v123.zip'),archive);freeze(O/(N+'_v123_manifest.json'),raw);freeze(O/'RECEIPT.json',enc(receipt)+b'\n')
print(json.dumps({'receipt_sha256':sha(enc(receipt)+b'\n'),'target':pins,'path':str(O)}))
