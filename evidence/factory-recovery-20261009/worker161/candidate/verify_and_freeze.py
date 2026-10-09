"""Read and freeze161 candidate bytes; no candidate import or execution."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile

B=Path(__file__).resolve().parent
BASE=B.parent/'worker160-candidate'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
enc=lambda value:(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()
def read(p):
    s=p.lstat(); assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and not p.is_symlink()
    assert s.st_size<=2*1024*1024
    raw=p.read_bytes(); assert len(raw)==s.st_size
    return raw
def save(name,raw):
    p=B/name
    if p.exists():assert read(p)==raw, 'immutable_index_already_exists'
    else:
        with p.open('xb') as f:f.write(raw)
b=json.loads(read(B/'build.json')); oldb=json.loads(read(BASE/'build.json'))
for v,d,record in [('160',BASE,oldb),('161',B,b)]:
    for suffix,key in [('.zip','package_sha256'),('_manifest.json','manifest_sha256')]:
        assert sha(read(d/('local-worker-client_windows_v1.1.23.'+v+suffix)))==record[key]
    assert sha(read(d/('publish_worker'+v+'.py')))==record['publisher_sha256']
m=json.loads(read(B/'local-worker-client_windows_v1.1.23.161_manifest.json'))
om=json.loads(read(BASE/'local-worker-client_windows_v1.1.23.160_manifest.json'))
with zipfile.ZipFile(B/'local-worker-client_windows_v1.1.23.161.zip') as z, zipfile.ZipFile(BASE/'local-worker-client_windows_v1.1.23.160.zip') as old:
    assert len(z.namelist())==len(set(z.namelist()))==len(m['files'])==72
    assert set(z.namelist())==set(old.namelist())=={e['path'] for e in m['files']}
    changed=[]
    for e in m['files']:
        raw=z.read(e['path']); assert len(raw)==e['size_bytes'] and sha(raw)==e['sha256']
        if raw!=old.read(e['path']):changed.append(e['path'])
    assert sorted(changed)==b['changed'] and len(changed)==3
    for n in ['qf_windows_private_maintenance.py','local_worker_client.py']:
        expected=old.read(n).replace(b'preflight-20261009-v7',b'preflight-20261009-v8')
        if n=='local_worker_client.py':expected=expected.replace(b'VERSION = "1.1.23.160"',b'VERSION = "1.1.23.161"')
        else:expected=expected.replace(b'private-preflight-007',b'private-preflight-008')
        assert z.read(n)==expected
    assert z.read('qf_system_executable_custody.py')==read(B/'cloud/runtime/worker/qf_system_executable_custody.py')
    for p in (B/'runtime/worker').glob('*.py'):assert read(p)==z.read(p.name)
allowed={'worker_version','current_worker_version','generated_at','package_hash','zip_sha256','package_size_bytes','source_hash','download_url','files','windows_private_maintenance'}
assert all(m[k]==v for k,v in om.items() if k not in allowed)
for key in om['windows_private_maintenance']:
    if key not in ['contract','task_id']:assert m['windows_private_maintenance'][key]==om['windows_private_maintenance'][key]
assert m['package_hash']==m['zip_sha256']==b['package_sha256'] and m['source_hash']==b['source_hash']
assert sha(read(B/b['payload']['filename']))==b['payload']['sha256']
assert [p.name for p in B.glob('*preflight-*.json')]==[b['payload']['filename']]
assert sha(read(BASE/'NATIVE007-6644-6656.json'))==b['predecessor_capture_sha256']
predecessor=json.loads(read(B/'PREDECESSOR007_TO008.json'))
assert predecessor['predecessor_capture_sha256']==b['predecessor_capture_sha256'] and not predecessor['reuse_claim']
assert not (B/'publication.json').exists() and not (B/'review/results.json').exists() and not list(B.glob('ingest-*.json'))

def normalize(text):
    t=ast.parse(text)
    for n in ast.walk(t):
        if isinstance(n,ast.Constant) and isinstance(n.value,str):
            v=n.value
            if re.fullmatch('[0-9a-f]{64}',v):n.value='HASH';continue
            for s in ('159','160','161'):v=v.replace(s,'VERSION')
            if v.startswith('fixed_zero_model_readonly_private'):v='FIXED_DIAGNOSTIC_SCOPE'
            n.value=v
    return ast.dump(t)
assert normalize(read(BASE/'publish_worker160.py'))==normalize(read(B/'publish_worker161.py'))
adapt=json.loads(read(B/'ADAPTATION_SCOPE.json'))
for e in adapt['sources']:
    raw=read(B/e['source']); assert sha(raw)==e['source_sha256']
    target=read(B/e['target']); assert sha(target)==e['target_sha256']
    if e['target'] in ('maintenance008_common.py','run_maintenance008.py','collect_maintenance008_r2.py'):
        changes=e['literal_replacements']
        pattern=re.compile('|'.join(re.escape(k) for k in sorted(changes,key=len,reverse=True)))
        expected=pattern.sub(lambda match:changes[match[0]],raw.decode())
        assert target==expected.encode()
def assignments(raw):
    return {n.targets[0].id:n.value for n in ast.parse(raw).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
ca=assignments(read(B/'maintenance008_common.py')); oldca=assignments(read(BASE/'maintenance007_common.py'))
assert ast.literal_eval(ca['PINS'])==ast.literal_eval(oldca['PINS'])
for k in ['SCOPE','OWNER','BOOT','CLI','PYTHON']:assert ast.dump(ca[k])==ast.dump(oldca[k])
for key,expected in {'PACKAGE_SHA':b['package_sha256'],'MANIFEST_SHA':b['manifest_sha256'],'SOURCE_SHA':b['source_hash'],
                     'PUBLISHER_SHA':b['publisher_sha256'],'INPUT_SHA':b['payload']['sha256'],'BUILDER':b['builder_thread_id']}.items():
    assert ast.literal_eval(ca[key])==expected
for p in ['tests-evidence/test-summary.json','invocation-tests/summary.json','collector-r2-tests/summary.json']:
    r=json.loads(read(B/p));assert r.get('passed',r.get('all_assertions_pass')) is True

dependencies={'schema':'worker161_dependencies_v1','cloud_definition':'cloud/delivery-definition.json',
 'cloud_definition_sha256':b['cloud_definition_sha256'],'cloud_payload_commit':b['cloud_payload_commit'],
 'cloud_metadata_commit':b['cloud_metadata_commit'],'cloud_historical_private_helper_is_not_runtime':True,
 'full_runtime_closure':m['files'],'baseline160_zip_sha256':b['baseline_package_sha256'],
 'baseline160_manifest_sha256':b['baseline_manifest_sha256'],'bootstrap_pins':ast.literal_eval(ca['PINS']),
 'test_external_dependencies':[], 'state':'LOCAL_CANDIDATE_ONLY_NO_INSTALL_OR_NEW_DEPENDENCIES'}
for name in ['worker156/review/run_review.py','worker160-candidate/tests-evidence/reused160-simulate.py','worker158/collect_maintenance005_r2.py']:
    raw=read(B.parent/name);dependencies['test_external_dependencies'].append({'relative_to_run':name,'bytes':len(raw),'sha256':sha(raw)})
save('DEPENDENCIES.json',enc(dependencies))
files=[{'path':str(p.relative_to(B)),'bytes':p.stat().st_size,'sha256':sha(read(p))}
       for p in sorted(B.rglob('*')) if p.is_file() and p.name not in ['DELIVERY_INDEX.json','READBACK.json'] and '__pycache__' not in p.parts]
index={'schema':'worker161_fixed_local_delivery_v1','phase':'BUILT_TESTED_PENDING_INDEPENDENT_REVIEW_NOT_PUBLISHED',
       'package':b,'files':files,'file_count':len(files),'total_bytes':sum(e['bytes'] for e in files),
       'publisher_control_flow_preserved':True,'callers_identity_only':True,'old007_terminal_unchanged':True,
       'new_fees':0,'new_tasks':0,'research_grant':False,'native_windows_qualification':False,
       'independent_acceptance':False,'next_receivers':['Ampere independent package/input review','Main sole publisher']}
save('DELIVERY_INDEX.json',enc(index))
for e in files:assert sha(read(B/e['path']))==e['sha256']
readback={'index_sha256':sha(read(B/'DELIVERY_INDEX.json')),'files_read_back':len(files),'all_sha256_matched':True,
          'package_sha256':b['package_sha256'],'manifest_sha256':b['manifest_sha256'],'local_only':True}
save('READBACK.json',enc(readback));print(json.dumps(readback))
