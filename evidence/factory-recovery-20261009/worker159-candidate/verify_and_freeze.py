"""Validate and index fixed159 candidate; never publish or issue qualification."""
import ast,hashlib,io,json,zipfile
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
b=json.loads((B/'build.json').read_bytes())
for name,key in [('local-worker-client_windows_v1.1.23.159.zip','package_sha256'),
 ('local-worker-client_windows_v1.1.23.159_manifest.json','manifest_sha256'),('publish_worker159.py','publisher_sha256')]:
 assert sha((B/name).read_bytes())==b[key]
m=json.loads((B/'local-worker-client_windows_v1.1.23.159_manifest.json').read_bytes())
with zipfile.ZipFile(B/'local-worker-client_windows_v1.1.23.159.zip') as z,zipfile.ZipFile(B.parent/'worker158/local-worker-client_windows_v1.1.23.158.zip') as old:
 assert len(z.namelist())==len(set(z.namelist()))==72
 changed=[]
 for e in m['files']:
  raw=z.read(e['path']);assert len(raw)==e['size_bytes'] and sha(raw)==e['sha256']
  if raw!=old.read(e['path']):changed.append(e['path'])
 assert sorted(changed)==b['changed'] and len(changed)==3
 helper=z.read('qf_windows_private_maintenance.py')
 expected=old.read('qf_windows_private_maintenance.py').replace(b'preflight-20261009-v5',b'preflight-20261009-v6').replace(b'private-preflight-005',b'private-preflight-006')
 assert helper==expected
 assert z.read('qf_system_executable_custody.py')==(B/'cloud/runtime/worker/qf_system_executable_custody.py').read_bytes()
 assert z.read('qf_factory_maintenance_snapshot.py')==old.read('qf_factory_maintenance_snapshot.py')
assert m['package_hash']==m['zip_sha256']==b['package_sha256']
assert sha((B/b['payload']['filename']).read_bytes())==b['payload']['sha256']
assert not (B/'review/results.json').exists() and not (B/'publication.json').exists()
assert not list(B.glob('ingest-*.json')) and not list(B.glob('*preflight-005.json'))
# Normalize only permitted publisher-generation constants and payload hashes.
old=(B.parent/'worker158/publish_worker158.py').read_text()
new=(B/'publish_worker159.py').read_text()
def normalize(text):
 tree=ast.parse(text)
 for node in ast.walk(tree):
  if isinstance(node,ast.Constant) and isinstance(node.value,str):
   s=node.value
   if len(s)==64 and all(c in '0123456789abcdef' for c in s):node.value='HASH';continue
   for a in ('155','156','157','158','159'):s=s.replace(a,'VERSION')
   if s.startswith('fixed_zero_model_readonly_private'):s='FIXED_DIAGNOSTIC_SCOPE'
   node.value=s
 return ast.dump(tree)
assert normalize(old)==normalize(new),'unexpected_publisher_logic_delta'
files=[{'path':str(p.relative_to(B)),'bytes':p.stat().st_size,'sha256':sha(p.read_bytes())}
 for p in sorted(B.rglob('*')) if p.is_file() and p.name!='DELIVERY_INDEX.json' and '__pycache__' not in p.parts]
result={'schema':'worker159_local_candidate_closure_v1','phase':'BUILT_TESTED_PENDING_INDEPENDENT_REVIEW_NOT_PUBLISHED',
 'package':b,'publisher_logic_unchanged_after_identity_normalization':True,'file_count':len(files),'files':files,
 'real_dispatches':0,'independent_signature':False,'native_qualification':False,
 'next_receivers':['Main integration','Heisenberg custody review','applicable independent package/006 reviewer']}
(B/'DELIVERY_INDEX.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({'index_sha256':sha((B/'DELIVERY_INDEX.json').read_bytes()),'files':len(files),
 'runner_sha256':sha((B/'run_maintenance006.py').read_bytes()),'collector_r2_sha256':sha((B/'collect_maintenance006_r2.py').read_bytes()),
 'common_sha256':sha((B/'maintenance006_common.py').read_bytes()),'builder_report_sha256':sha((B/'BUILD_RETURN.md').read_bytes())}))
