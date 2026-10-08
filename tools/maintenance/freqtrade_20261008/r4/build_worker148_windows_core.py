"""Immutable148 carries the reviewed complete R4 Windows engineering closure."""
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
BASE=Path(__file__).resolve().parent
REPO=Path(sys.argv[1]).resolve()
sha=lambda b:hashlib.sha256(b).hexdigest()
body=(BASE/'local-worker-client_windows_v1.1.23.147.zip').read_bytes()
mb=(BASE/'local-worker-client_windows_v1.1.23.147_manifest.json').read_bytes()
assert sha(body)=='8e66b4dc1d8ce26b15fa1218a351a82f2ab874bffb7223a759caa58f4cf4881d'
assert sha(mb)=='d0a4c8efa5384c1f2ff554f6576bb4ec7d33ce95ec8bcfca90834d16e7f8a106'
manifest=json.loads(mb)
with zipfile.ZipFile(io.BytesIO(body)) as z:
 infos=z.infolist();old={i.filename:z.read(i.filename) for i in infos}
assert len(old)==len(infos)==len(manifest['files'])==58
for row in manifest['files']:
 assert sha(old[row['path']])==row['sha256'] and len(old[row['path']])==row['size_bytes']
files={n:b for n,b in old.items() if not n.startswith('freqtrade-core-r2/')}
assert old['local_worker_client.py'].count(b'VERSION = "1.1.23.147"')==1
files['local_worker_client.py']=old['local_worker_client.py'].replace(b'VERSION = "1.1.23.147"',b'VERSION = "1.1.23.148"',1)
files['qf_freqtrade_core_maintenance.py']=(REPO/'runtime/worker/qf_freqtrade_core_maintenance.py').read_bytes()
assert sha(files['qf_freqtrade_core_maintenance.py'])=='340ca68310e91d8c1ce08e2178b371d6229c8fb1d4106be64d0cee6567afdc98'
descriptor=(BASE/'core-maintenance-abi-r1/cloud-r4-custody-r8/freqtrade-core-maintenance-delivery.json').read_bytes()
files['freqtrade-core-maintenance-delivery.json']=descriptor
policy=json.loads(descriptor)
root=BASE/'cloud-core-r4-0711d6a'/policy['namespace'].rstrip('/')
cm=(root/'delivery-manifest.json').read_bytes()
assert sha(cm)==policy['manifest_sha256']=='93b8428e1aae451bd10f6e9dc8104b64e50b75934597897b761b11851a1f0bc0'
decl=json.loads(cm);assert decl['commit']==policy['payload']=='2c3c897caf69ab82fc80f3a51110c4c53410c8fb'
assert decl['total_files']==len(decl['files'])==17
for row in decl['files']:
 assert row['path'].startswith(policy['namespace'])
 name=row['path'][len(policy['namespace']):]
 assert all(p not in ('','.','..') for p in name.split('/'))
 raw=(root/name).read_bytes();assert sha(raw)==row['sha256'] and len(raw)==row['size_bytes']
 files['freqtrade-core-r2/'+name]=raw
files['freqtrade-core-r2/delivery-manifest.json']=cm
assert sha(files[policy['outer_file']])==policy['outer_sha256']
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for info in infos:
  if info.filename in files:z.writestr(copy.copy(info),files[info.filename])
 for name in sorted(set(files)-set(old)):
  info=zipfile.ZipInfo(name,(2026,10,8,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16
  z.writestr(info,files[name])
package=buf.getvalue();prior=copy.deepcopy(manifest)
manifest.update(worker_version='V1.1.23.148',current_worker_version='V1.1.23.148',generated_at=datetime.now(timezone.utc).isoformat(),package_hash=sha(package),package_size_bytes=len(package),source_hash=sha(files['local_worker_client.py']),download_url='https://47.239.19.85:18080/api/package/local-worker-client_windows_v1.1.23.148.zip')
manifest['files']=[row for row in manifest['files'] if row['path'] in files]
for row in manifest['files']:row.update(sha256=sha(files[row['path']]),size_bytes=len(files[row['path']]))
for name in sorted(set(files)-{r['path'] for r in manifest['files']}):manifest['files'].append({'path':name,'sha256':sha(files[name]),'size_bytes':len(files[name])})
allowed={'worker_version','current_worker_version','generated_at','package_hash','package_size_bytes','source_hash','download_url','files'}
assert all(manifest[k]==v for k,v in prior.items() if k not in allowed)
raw_manifest=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
record={'schema':'qf_worker148_windows_core_build_v1','status':'BUILT_NOT_QUALIFIED_NOT_PUBLISHED','package_sha256':sha(package),'manifest_sha256':sha(raw_manifest),'source_hash':manifest['source_hash'],'module_sha256':sha(files['qf_freqtrade_core_maintenance.py']),'baseline_package_sha256':sha(body),'baseline_manifest_sha256':sha(mb),'files':len(files),'bytes':len(package),'changed_existing':sorted(n for n in old if n in files and old[n]!=files[n]),'added':sorted(set(files)-set(old)),'removed':sorted(set(old)-set(files)),'reason':'Whole R4 closure, scoped local-metadata Windows compatibility; never mix R1 manifest or close financial gate','old001002003':'PRESERVED_NOT_REPLAYED','old_removed_metadata_retained_in_147_original':True,'source_provider_and_nonCloud_runtime_unchanged':True,'FT_reinstalled':False,'new_paid_calls':0,'new_economic_results':0,'formal_acceptance':False}
outputs={'local-worker-client_windows_v1.1.23.148.zip':package,'local-worker-client_windows_v1.1.23.148_manifest.json':raw_manifest,'worker148-candidate-build.json':(json.dumps(record,indent=2)+'\n').encode()}
assert not any((BASE/n).exists() for n in outputs)
for name,raw in outputs.items():
 with (BASE/name).open('xb') as stream:stream.write(raw)
print(json.dumps(record))
