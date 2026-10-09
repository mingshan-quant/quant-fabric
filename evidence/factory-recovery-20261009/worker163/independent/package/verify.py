"""Fixed163 artifact/identity differential verification; no candidate entrypoints."""
import ast,hashlib,json,re,zipfile
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent;RUN=HERE.parents[1]
NEW=RUN/'worker163-candidate';OLD=RUN/'worker162-candidate'
sha=lambda b:hashlib.sha256(b).hexdigest()
def constants(p):
    out={}
    for n in ast.parse(p.read_bytes()).body:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
            try:out[n.targets[0].id]=ast.literal_eval(n.value)
            except (ValueError,TypeError):pass
    return out
raw=(NEW/'DELIVERY_INDEX.json').read_bytes();idx=json.loads(raw)
assert sha(raw)=='19b4bdb6dae925e4f78bf2217fc9f9b9268f9da30b31717421e6eeb8b5f059dd'
assert len(idx['files'])==92
for r in idx['files']:
    rel=PurePosixPath(r['path']);assert not rel.is_absolute() and '..' not in rel.parts
    p=NEW/r['path'];assert not p.is_symlink()
    b=p.read_bytes();assert len(b)==r['bytes'] and sha(b)==r['sha256'],r['path']
assert sum(r['bytes'] for r in idx['files'])==3092071
build=json.loads((NEW/'build.json').read_bytes())
archives=[];attrs=[]
for root,v,pin in [(OLD,'162',build['baseline_package_sha256']),(NEW,'163',build['package_sha256'])]:
    path=root/f'local-worker-client_windows_v1.1.23.{v}.zip';assert sha(path.read_bytes())==pin
    with zipfile.ZipFile(path) as z:
        assert len(z.namelist())==len(set(z.namelist()))==72 and z.testzip() is None
        for i in z.infolist():
            p=PurePosixPath(i.filename);assert not p.is_absolute() and '..' not in p.parts and ((i.external_attr>>16)&0o170000)!=0o120000
        archives.append({n:z.read(n) for n in z.namelist()});attrs.append({i.filename:i.external_attr for i in z.infolist()})
a,b=archives;assert set(a)==set(b) and attrs[0]==attrs[1]
changed=sorted(n for n in a if a[n]!=b[n]);assert changed==['local_worker_client.py','qf_system_executable_custody.py','qf_windows_private_maintenance.py']
assert b['local_worker_client.py']==a['local_worker_client.py'].replace(b'1.1.23.162',b'1.1.23.163').replace(b'preflight-20261009-v9',b'preflight-20261009-v10')
assert b['qf_windows_private_maintenance.py']==a['qf_windows_private_maintenance.py'].replace(b'preflight-20261009-v9',b'preflight-20261009-v10').replace(b'preflight-009',b'preflight-010')
assert b['qf_system_executable_custody.py']==(HERE.parent/'source/inputs/runtime/worker/qf_system_executable_custody.py').read_bytes()
source_review=(HERE.parent/'source/RESULTS.json').read_bytes();assert sha(source_review)==build['source_review_sha256']=='df1fa3adec45759e6655326363f7b8c354d590771b243a6823289422d221be48'
for n,pin in build['source_pins'].items():assert sha(b[n])==pin and b[n]==(NEW/'runtime/worker'/n).read_bytes()
mr=(NEW/'local-worker-client_windows_v1.1.23.163_manifest.json').read_bytes();m=json.loads(mr)
oldm=json.loads((OLD/'local-worker-client_windows_v1.1.23.162_manifest.json').read_bytes())
fields=sorted(k for k in m.keys()|oldm.keys() if m.get(k)!=oldm.get(k))
assert fields==['current_worker_version','download_url','files','generated_at','package_hash','package_size_bytes','source_hash','windows_private_maintenance','worker_version','zip_sha256']
assert m['windows_private_maintenance']==dict(oldm['windows_private_maintenance'],contract='qf-windows-private-preflight-20261009-v10',task_id='qf-ft-upgrade-capacity-20261007-windows-private-preflight-010')
assert m['worker_version']==m['current_worker_version']=='V1.1.23.163'
assert m['download_url']==oldm['download_url'].replace('1.1.23.162','1.1.23.163')
assert sha(mr)==build['manifest_sha256'] and m['package_hash']==m['zip_sha256']==build['package_sha256']
assert m['source_hash']==sha(b['local_worker_client.py'])==build['source_hash']
assert m['package_size_bytes']==(NEW/'local-worker-client_windows_v1.1.23.163.zip').stat().st_size
assert len(m['files'])==72 and {r['path'] for r in m['files']}==set(b)
for r in m['files']:assert r['sha256']==sha(b[r['path']]) and r['size_bytes']==len(b[r['path']])
oc=constants(OLD/'maintenance009_common.py');nc=constants(NEW/'maintenance010_common.py')
assert nc['PINS']==oc['PINS']
for k,bk in [('PACKAGE_SHA','package_sha256'),('MANIFEST_SHA','manifest_sha256'),('SOURCE_SHA','source_hash'),('PUBLISHER_SHA','publisher_sha256')]:assert nc[k]==build[bk]
assert sha((NEW/'publish_worker163.py').read_bytes())==nc['PUBLISHER_SHA']
input_name=nc['TASK']+'.json';inp=(NEW/input_name).read_bytes();payload=json.loads(inp)
assert sha(inp)==nc['INPUT_SHA']==build['payload']['sha256']
assert payload=={'task_id':nc['TASK'],'task_type':'worker_system_observability','target_node':'local-01','priority':30,'require_worker_version':'1.1.23.163','params':{'maintenance_contract':nc['CONTRACT'],'read_only':True,'no_model_call':True,'research_only':True,'trading_forbidden':True,'live_forbidden':True,'deploy_forbidden':True}}
assert type(payload['priority']) is int and all(type(v) is bool for k,v in payload['params'].items() if k!='maintenance_contract')
assert len(list(NEW.glob('*preflight-*.json')))==1
def equivalent(old,new,publisher=False):
    text=old.read_text();ca,cb=constants(old),constants(new)
    names=('NEW_ZIP','NEW_MANIFEST','NEW_SOURCE','OLD_ZIP','OLD_MANIFEST','OLD_SOURCE') if publisher else ('INPUT_SHA','PACKAGE_SHA','MANIFEST_SHA','SOURCE_SHA','PUBLISHER_SHA','BUILDER')
    mp={ca[n]:cb[n] for n in names if n in ca and isinstance(ca[n],str)}
    mp.update({v:v for v in re.findall('[0-9a-f]{64}',text) if v not in mp})
    if publisher:
        mp.update({'1.1.23.161':'1.1.23.162','1.1.23.162':'1.1.23.163','read-only162':'read-only163','worker_not_fresh_idle161':'worker_not_fresh_idle162','worker161-preimage':'worker162-preimage','qf162-r1-next':'qf163-r1-next','fixed_zero_model_readonly_private009_exact_catroot_cryptsvc_writer_only_snapshot003_and003_to008_preserved_no_redispatch':'fixed_zero_model_readonly_private010_native_selected_three_object_catalog_chain_snapshot003_and003_to009_preserved_no_redispatch'})
    else:mp.update({'162':'163','009':'010','-v9':'-v10'})
    mp.update({'20261009':'20261009','20261007':'20261007'})
    mapped=re.sub('|'.join(re.escape(k) for k in sorted(mp,key=len,reverse=True)),lambda x:mp[x[0]],text)
    return ast.dump(ast.parse(mapped))==ast.dump(ast.parse(new.read_text()))
eq={}
for old,new in [('maintenance009_common.py','maintenance010_common.py'),('pool009.py','pool010.py'),('collect_maintenance009_r2.py','collect_maintenance010_r2.py'),('caller-r2/run_maintenance009.py','caller-r2/run_maintenance010.py'),('publish_worker162.py','publish_worker163.py')]:
    eq[new]=equivalent(OLD/old,NEW/new,new.startswith('publish'))
assert all(eq.values()),eq
names=['maintenance010_common.py','pool010.py','collect_maintenance010_r2.py','caller-r2/run_maintenance010.py','test_maintenance010.py','tests-fixtures/worker_dispatch_gate.py','test_collector010_r2.py',input_name,'local-worker-client_windows_v1.1.23.163_manifest.json']
for name in names:
    p=HERE/'inputs'/name;p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write((NEW/name).read_bytes())
# The unchanged fixture expects a root alias; only this own test-input copy supplies it.
with (HERE/'inputs/run_maintenance010.py').open('xb') as f:f.write((NEW/'caller-r2/run_maintenance010.py').read_bytes())
out={'delivery_index_sha256':sha(raw),'indexed_files':92,'indexed_bytes':3092071,'package':build,'zip_members':72,'unchanged_members':69,'changed_members':changed,'zip_attributes_preserved':True,'client_zip_mode':oct((attrs[1]['local_worker_client.py']>>16)&0o777),'manifest_changed_fields':fields,'identity_normalized_AST_equivalence':eq,'pins':nc['PINS'],'input_sha256':nc['INPUT_SHA'],'source_review_sha256':sha(source_review),'native_execution':False}
with (HERE/'PACKAGE_VERIFICATION.json').open('x') as f:f.write(json.dumps(out,indent=2)+'\n')
print(json.dumps({'all92_match':True,'zip_members':72,'unchanged':69,'equivalence':eq,'source_reused':True}))
