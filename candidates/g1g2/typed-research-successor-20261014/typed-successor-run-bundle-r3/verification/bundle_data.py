"""Pure data/readonly scratch source manifest tests; no module install or app."""
import ast,copy,hashlib,importlib.util,json,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location('local_bundle_profile_parser',HERE/'runtime/research_run_profile.py')
loader=importlib.util.module_from_spec(spec);spec.loader.exec_module(loader)
spec=importlib.util.spec_from_file_location('local_bundle_profile_builder',HERE/'runtime/build_bundle_profile.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
cases=[]
def passed(name):cases.append(name)
def reject(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError):passed(name)
 else:raise AssertionError(name)
roles=dict(control={},material={},result={});sources={}
for role,count in (('control',31),('material',24),('result',32)):
 for number in range(count):
  name=role+'_'+str(number)+'.py';raw=('VALUE='+str(number)+'\n').encode();sources[name]=raw;roles[role][name]=builder.sha(raw)
for index,name in enumerate(('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py')):
 del sources['control_'+str(index)+'.py'];del roles['control']['control_'+str(index)+'.py']
 raw=b'VALUE=10\n';sources[name]=raw;roles['control'][name]=builder.sha(raw)
core=dict(schema_version=loader.SCHEMA,mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies={name:[] for name in sources})
core['source_directory']='11_packages/research_supply/run-source-'+builder.sha(builder.encode({'profiles':roles,'dependencies':core['dependencies']}))+'/runtime'
new={'research_run_bootstrap.py':b'VALUE=21\n','research_deterministic_grant.py':b'import qf_finite_successor_rule_r1\n','research_run_profile.py':b'VALUE=20\n','qf_finite_successor_rule_r1.py':b'import qf_successor_stdlib_r1\n','qf_successor_stdlib_r1.py':b'VALUE=30\n'}
files={'runtime/private_resource.py':b'VALUE=40\n','INDEX.json':b'{"SOURCE_ONLY":true}\n'}
result=builder.assemble(core,sources,new,files,['private_resource.py']);profile=result['profile'];primary=profile['core_profile']['profiles']['control']
assert len(primary)==32 and len(profile['core_profile']['profiles']['material'])==25 and len(profile['core_profile']['profiles']['result'])==32
assert len(loader.contract(profile,primary))==90;passed('original_role32_caps_plus_explicit_bounded_bundle')
assert profile['dependencies']['research_deterministic_grant.py']==['qf_finite_successor_rule_r1.py'];passed('exact_combined_dependency_source_inventory')
assert loader._core_contract(core,roles['control'])=={n:p for v in roles.values() for n,p in v.items()};passed('old_v1_core_contract_remains_accepted')
bad=copy.deepcopy(profile);bad['private_bundles'][0]['modules']['research_deterministic_grant.py']='a'*64
reject('core_namespace_override_refused',lambda:loader.contract(bad,primary))
bad=copy.deepcopy(profile);bad['core_profile']['profiles']['control']['extra.py']='a'*64
reject('control_role33_still_refused',lambda:loader.contract(bad,bad['core_profile']['profiles']['control']))
bad=copy.deepcopy(profile);bad['private_bundles']*=3
reject('three_private_bundles_refused',lambda:loader.contract(bad,primary))
bad=copy.deepcopy(profile);bad['dependencies'].pop('private_resource.py')
reject('incomplete_combined_dependency_inventory_refused',lambda:loader.contract(bad,primary))
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory)
 for name,raw in result['core_sources'].items():
  path=root/profile['source_directory']/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
 base=root/profile['private_bundles'][0]['manifest']['path'];base.parent.mkdir(parents=True);base.write_bytes(result['bundle_manifest_raw'])
 for name,raw in files.items():
  path=base.parent/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
 core_dir,pins=loader.verify(root,profile,primary,loaded=False)
 assert len(pins)==90 and core_dir==root/profile['source_directory'];passed('actual_readonly_source_and_asset_full_hash_dependency_verification')
 locations,assets=loader.bundle_locations(root,profile,pins)
 assert locations['private_resource.py']==base.parent/'runtime/private_resource.py' and len(assets)==2;passed('private_module_exact_physical_origin_and_manifest_asset_binding')
 target=locations['private_resource.py'];old=target.read_bytes();target.write_bytes(b'VALUE=41\n')
 reject('private_source_byte_drift_refused',lambda:loader.verify(root,profile,primary,loaded=False));target.write_bytes(old)
 old=(base.parent/'INDEX.json').read_bytes();(base.parent/'INDEX.json').write_bytes(b'{}\n')
 reject('private_index_asset_byte_drift_refused',lambda:loader.verify(root,profile,primary,loaded=False));(base.parent/'INDEX.json').write_bytes(old)
 bad=copy.deepcopy(profile);bad['dependencies']['private_resource.py']=['qf_finite_successor_rule_r1.py']
 reject('declared_dependency_different_from_AST_refused',lambda:loader.verify(root,bad,primary,loaded=False))
 bad=copy.deepcopy(profile);bad['private_bundles'][0]['modules']['other.py']=builder.sha(b'VALUE=40\n');bad['dependencies']['other.py']=[]
 reject('declared_module_missing_from_exact_manifest_refused',lambda:loader.verify(root,bad,primary,loaded=False))
value=dict(schema='RUN_private_bundle_pure_source_data_author_r2',tests=len(cases),cases=cases,fixture='synthetic31/24/32 role source strings and tiny private manifest scratch files',source_files_read=True,loaded=False,installed=False,application=False,issuer=False,signature=False,grant=False,production=False,Provider=False)
(HERE/'AUTHOR_BUNDLE_DATA.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value))
