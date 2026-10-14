import ast,copy,hashlib,json,os,re,sys,tempfile,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;C=O.parent/'typed-successor-run-bundle-r2'
M='634f669054d9e2f95b028219f9ebc98b2d83f955fcee020a2d2c739e9c0efe5a'
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
for row in rows:
 z=(C/row['path']).read_bytes();assert len(z)==row['bytes'] and hashlib.sha256(z).hexdigest()==row['sha256'] and hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==row['git_blob_sha1']
assert len(rows)==96 and sum(r['bytes'] for r in rows)==1443644
source=C/'runtime/research_run_profile.py';tree=ast.parse(source.read_bytes());original=ast.parse((C/'upstream/research_run_profile.py').read_bytes())
new={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)};old={n.name:n for n in original.body if isinstance(n,ast.FunctionDef)}
assert ast.dump(new['read_source'],include_attributes=False)==ast.dump(old['read_source'],include_attributes=False)
core=copy.deepcopy(new['_core_contract']);core.name='contract';assert ast.dump(core,include_attributes=False)==ast.dump(old['contract'],include_attributes=False)
boot=ast.parse((C/'runtime/research_run_bootstrap.py').read_bytes());oldboot=ast.parse((C/'upstream/research_run_bootstrap.py').read_bytes())
bn={n.name:n for n in boot.body if isinstance(n,ast.FunctionDef)};bo={n.name:n for n in oldboot.body if isinstance(n,ast.FunctionDef)}
assert ast.dump(bn['checked'],include_attributes=False)==ast.dump(bo['checked'],include_attributes=False)
main=ast.unparse(bn['main']);assert "value['core_profile'] if value.get('schema_version') == 'deterministic_RUN_private_resource_bundle_profile_v2' else value" in main and "primary = core['profiles']['control']" in main
# Execute only pure profile validators and read-only file/hash functions.
# No Loader/Finder classes, install, app/issuer or dynamic replacement is used.
names={'source_name','module_name','import_sources','need','encoded','_core_contract','contract','read_source','verify','bundle_locations'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
env=dict(ast=ast,hashlib=hashlib,json=json,os=os,re=re,sys=sys,types=types,Path=Path,SCHEMA='deterministic_RUN_role_source_profile_v1',ROLES=('control','material','result'),SHA=re.compile('[0-9a-f]{64}'),MAX_SOURCE=524288,MAX_TOTAL=4194304,BUNDLE_SCHEMA='deterministic_RUN_private_resource_bundle_profile_v2',BUNDLE_MANIFEST_SCHEMA='fixed_private_RUN_bundle_manifest_v2')
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec',dont_inherit=True),env)
sourcebytes={'shared.py':b'VALUE=1\n','material.py':b'VALUE=2\n','result.py':b'VALUE=3\n'}
pins={n:hashlib.sha256(z).hexdigest() for n,z in sourcebytes.items()}
roles={'control':{'shared.py':pins['shared.py']},'material':{'material.py':pins['material.py']},'result':{'result.py':pins['result.py']}}
coreprofile=dict(schema_version=env['SCHEMA'],mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies={n:[] for n in pins})
coreprofile['source_directory']='11_packages/research_supply/run-source-'+hashlib.sha256(env['encoded']({'profiles':roles,'dependencies':coreprofile['dependencies']})).hexdigest()+'/runtime'
assert env['_core_contract'](coreprofile,roles['control'])==pins
module='shared/__init__.py';payload=b'PRIVATE=1\n';pin=hashlib.sha256(payload).hexdigest()
manifest={'schema':env['BUNDLE_MANIFEST_SCHEMA'],'files':[{'path':'runtime/'+module,'bytes':len(payload),'sha256':pin,'kind':'module'}]};manifestraw=env['encoded'](manifest);manifestsha=hashlib.sha256(manifestraw).hexdigest()
profile=dict(schema_version=env['BUNDLE_SCHEMA'],mission=coreprofile['mission'],core_profile=coreprofile,private_bundles=[{'manifest':{'path':'11_packages/research_supply/private-resource-'+manifestsha+'/BUNDLE.json','sha256':manifestsha},'modules':{module:pin}}],dependencies={n:[] for n in list(pins)+[module]},source_directory=coreprofile['source_directory'])
merged=env['contract'](profile,roles['control']);assert len(merged)==4
assert env['module_name']('shared.py')==env['module_name'](module)=='shared'
negative=[]
def refusal(label,value,primary):
 try:env['contract'](value,primary)
 except (ValueError,KeyError,TypeError):negative.append(label)
 else:raise AssertionError(label)
bad=copy.deepcopy(profile);bad['core_profile']['profiles']['control'].update({'control_'+str(i)+'.py':'a'*64 for i in range(32)})
refusal('original_control_role33_rejected',bad,bad['core_profile']['profiles']['control'])
bad=copy.deepcopy(profile);bad['private_bundles']*=3;refusal('bundle_count3_rejected',bad,roles['control'])
bad=copy.deepcopy(profile);bad['private_bundles'][0]['modules'].update({'private_'+str(i)+'.py':'a'*64 for i in range(64)})
refusal('private_module_count65_rejected',bad,roles['control'])
bad=copy.deepcopy(profile);bad['dependencies'].pop(module);refusal('missing_merged_dependency_inventory_rejected',bad,roles['control'])
with tempfile.TemporaryDirectory() as d:
 root=Path(d)
 for name,z in sourcebytes.items():
  path=root/coreprofile['source_directory']/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(z)
 manifestpath=root/profile['private_bundles'][0]['manifest']['path'];manifestpath.parent.mkdir(parents=True);manifestpath.write_bytes(manifestraw)
 path=manifestpath.parent/'runtime'/module;path.parent.mkdir(parents=True);path.write_bytes(payload)
 directory,verified=env['verify'](root,profile,roles['control'],loaded=False)
 assert verified==merged
 value=dict(schema='static_profile_module_alias_counterexample_r2',actual_utc=datetime.now(timezone.utc).isoformat(),status='COUNTEREXAMPLE_REPRODUCED_PURE_DATA',core_name='shared.py',bundle_name=module,Python_module_name='shared',distinct_file_pins=4,distinct_Python_module_names=3,contract_accepted=True,readonly_complete_verify_accepted=True,loaded=False,installed=False,actual87=False,application=False,issuer=False,key=False,signature=False,grant=False,production=False,dynamic_function_substitution=False)
(O/'MODULE_ALIAS_COUNTEREXAMPLE.json').write_text(json.dumps(value,indent=2)+'\n')
identity={}
for name in ('AUTHOR_BUNDLE_DATA.json','AUTHOR_SOURCE_STAGE.json','AUTHOR_RESULTS.json'):
 z=(C/name).read_bytes();identity[name]=dict(bytes=len(z),sha256=hashlib.sha256(z).hexdigest())
assert json.loads((C/'AUTHOR_BUNDLE_DATA.json').read_bytes())['tests']==13
for r in rows:
 z=(C/r['path']).read_bytes();assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256']
(O/'STATIC_READBACK.json').write_text(json.dumps(dict(manifest_sha256=M,files=96,bytes=1443644,all_size_sha_gitblob_match=True,read_source_AST_unchanged=True,original_v1_contract_AST_unchanged=True,bootstrap_checked_AST_unchanged=True,bootstrap_v2_primary_branch_present=True,existing_author_result_identity=identity,pure_data_refusals=negative,candidate_frozen_unchanged=True),indent=2)+'\n')
print(json.dumps(dict(status=value['status'],namespace_collision=True,install_called=False)))
