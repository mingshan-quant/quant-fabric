from pathlib import Path
import hashlib,json,shutil
B=Path(__file__).resolve().parents[2];M=B/'metadata/d-claimed-shared-preserving-r2';V=B/'verification/d-claimed-shared-preserving-r2';S=B/'verification/d-claimed-shared-preserving-source-snapshot-r2'
assert not S.exists();S.mkdir()
closure=json.loads((M/'INSTALL_CLOSURE.json').read_bytes());rows=[]
def add(p,target,role):
 raw=p.read_bytes();dest=S/target;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
 rows.append(dict(path=target,size_bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),git_blob_sha1=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest(),role=role))
for r in closure['members']:
 if r['source'] is not None:add(B/r['source'],'install/'+r['install_path'],'ORIGINAL180_PRESERVED' if r.get('action')=='PRESERVE_EXACT_MAIN180_SHARED_MEMBER' else 'INSTALL_SOURCE_OR_EXACT_ASSET')
for p in sorted(M.glob('*')):
 if p.is_file():add(p,'metadata/'+p.name,'ADOPTION_DEFINITION')
for name in ('run.py','RESULTS.json','unittest.txt'):add(V/name,'verification/'+name,'AUTHOR_TEST')
for p in [B/'candidate/tests/test_engine_consumer_pin_composition.py',B/'candidate/tests/test_D_ft2026_8_absence_preflight.py',B/'metadata/engine-consumer-pin-r2/qf_freqtrade_cost_consumer.before.py',B/'metadata/engine-consumer-pin-r2/qf_freqtrade_core_maintenance.before.py']:
 add(p,'evidence/'+str(p.relative_to(B)),'REVIEW_REFERENCE_NOT_INSTALL')
raw=(json.dumps(sorted(rows,key=lambda r:r['path']),indent=2)+'\n').encode();(S/'MANIFEST.json').write_bytes(raw)
print(json.dumps(dict(path=str(S.relative_to(B)),files=len(rows),payload_bytes=sum(r['size_bytes'] for r in rows),manifest_sha256=hashlib.sha256(raw).hexdigest(),manifest_bytes=len(raw))))
