import ast,hashlib,json
from pathlib import Path,PurePosixPath
from datetime import datetime,timezone
from importlib.machinery import ModuleSpec
O=Path(__file__).resolve().parent;B=O.parent;C=B/'operational-source-carrier-r7-r6';OLD=B/'operational-source-carrier-r7-r5'
M='a24eb1e8c24469710dae8530dcfc993a9517fab6b1782f4e6dddc1c02436b72c'
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
for r in rows:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1']
assert len(rows)==14 and sum(r['bytes'] for r in rows)==176094
p='runtime/qf_d_operational_source_carrier_v1.py';newraw=(C/p).read_bytes();oldraw=(OLD/p).read_bytes()
assert hashlib.sha256(newraw).hexdigest()=='66fcb33bf28f1ce2f649982a2048b7f49061667eaff512f0845bacd9ea35c0d0'
newtree,oldtree=ast.parse(newraw),ast.parse(oldraw)
def literal(tree,name):
 n=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)];assert len(n)==1;return ast.literal_eval(n[0].value)
np,op=literal(newtree,'SOURCE_IMPORT_PINS'),literal(oldtree,'SOURCE_IMPORT_PINS');targets=literal(newtree,'SOURCE_IMPORT_TARGETS');packages=literal(newtree,'SOURCE_IMPORT_PACKAGES')
renames={'__init__':'qf_d_storage','checkpoint':'qf_d_storage.checkpoint','consumer':'qf_d_storage.consumer','sampler':'qf_d_storage.sampler','shanghai_zone':'qf_d_storage.shanghai_zone','storage_v2':'qf_d_storage.storage_v2'}
assert len(np)==len(op)==63 and list(np)==[renames.get(n,n) for n in op] and list(np.values())==list(op.values())
assert packages==('qf_d_storage',) and set(np)==set(targets) and len(set(targets.values()))==63
for name in np:
 expected='qf_d_storage/__init__.py' if name=='qf_d_storage' else name.replace('.','/')+'.py'
 assert targets[name]==expected and not PurePosixPath(expected).is_absolute() and '..' not in PurePosixPath(expected).parts
index=json.loads((C/'metadata/LOADER_SOURCE_INDEX.json').read_bytes());priorindex=json.loads((OLD/'metadata/LOADER_SOURCE_INDEX.json').read_bytes())
assert len(index)==63
for i,r in enumerate(index):
 assert r['ordinal']==priorindex[i]['ordinal']==i and r['module']==list(np)[i] and r['target']==targets[r['module']] and r['sha256']==priorindex[i]['sha256']==np[r['module']] and r['is_package']==(r['module'] in packages)
dep=(C/'metadata/SOURCE_DEPENDENCIES.json').read_bytes();assert dep==(OLD/'metadata/SOURCE_DEPENDENCIES.json').read_bytes();assert len(json.loads(dep)['members'])==61
def bodies(t):return {n.name:ast.dump(n,include_attributes=False) for n in t.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
newb,oldb=bodies(newtree),bodies(oldtree);changed=sorted(k for k in oldb.keys()|newb.keys() if oldb.get(k)!=newb.get(k));assert changed==['FixedSourceFinder','fixed_import_classes','import_fixed_sources','qualify']
def assignment(tree,name):
 return next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
for n in ('MAX_FILE','MAX_READ','MAX_REPLY','MAX_SECONDS','PINS','PARAMS','CODES','STAGES','AUDIT_EVENTS','PATH_CLASSES'):
 assert ast.dump(assignment(newtree,n),include_attributes=False)==ast.dump(assignment(oldtree,n),include_attributes=False)
assert (C/'runtime/build_source_carrier_delta.py').read_bytes()==(OLD/'runtime/build_source_carrier_delta.py').read_bytes()
specs=[];root=PurePosixPath('/bounded/pinned/package')
for name in renames.values():
 source=root/targets[name];spec=ModuleSpec(name,None,origin=str(source),is_package=name in packages)
 if name in packages:spec.submodule_search_locations=[str(source.parent)]
 assert spec.name==name and spec.origin==str(source)
 if name in packages:assert spec.submodule_search_locations==['/bounded/pinned/package/qf_d_storage'] and spec.parent==name
 else:assert spec.submodule_search_locations is None and spec.parent=='qf_d_storage'
 specs.append(dict(name=spec.name,origin=spec.origin,parent=spec.parent,child_search_locations=spec.submodule_search_locations))
finder=next(n for n in newtree.body if isinstance(n,ast.ClassDef) and n.name=='FixedSourceFinder');find=next(n for n in finder.body if isinstance(n,ast.FunctionDef) and n.name=='find_spec');s=ast.unparse(find)
for exact in ("fullname in ('__init__', 'checkpoint', 'consumer', 'sampler', 'shanghai_zone', 'storage_v2')","parent in SOURCE_IMPORT_PACKAGES","len(path) == 1","path[0] == str(self.package / parent.replace('.', '/'))","type(loaded) is ModuleType","loaded.__path__ == list(path)","target is None","spec.submodule_search_locations = [str(source.parent)]"):
 assert exact in s,exact
ordinary=ast.unparse(next(n for n in newtree.body if isinstance(n,ast.FunctionDef) and n.name=='import_fixed_sources'))
for exact in ("spec.name == name","spec.origin == str(package / SOURCE_IMPORT_TARGETS[name])","loaded.__package__ == name","loaded.__package__ == name.rpartition('.')[0]"):
 assert exact in ordinary,exact
authorpath=C/'verification/AUTHOR_STATIC_RESULTS.json';author=json.loads(authorpath.read_bytes());assert author['count']==9 and author['carrier_sha256']==hashlib.sha256(newraw).hexdigest()
before_sha=hashlib.sha256(raw).hexdigest()
for r in rows:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256']
(O/'STATIC_RESULTS.json').write_text(json.dumps(dict(schema='independent_source_package_static_r7_r6',actual_utc=datetime.now(timezone.utc).isoformat(),status='STATIC_DATA_PASS',manifest_sha256=before_sha,files=14,bytes=176094,all_size_sha_gitblob_match=True,carrier_sha256=hashlib.sha256(newraw).hexdigest(),hash63_ordinal_sequence_unchanged=True,dependency_index61_byte_exact=True,changed_AST_bodies=changed,original_builder_byte_exact=True,package_specs_data=specs,author_result_identity=dict(bytes=len(authorpath.read_bytes()),sha256=hashlib.sha256(authorpath.read_bytes()).hexdigest()),carrier_imported=False,Finder_executed=False,source_graph_executed=False,hooks_installed=False,Worker_executed=False,app=False,process=False,native=False,dynamic_qualification=False),indent=2)+'\n')
print(json.dumps(dict(status='STATIC_DATA_PASS',qualified_package_targets=6)))
