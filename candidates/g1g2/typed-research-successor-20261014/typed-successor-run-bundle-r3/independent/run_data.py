import ast,copy,hashlib,json,re
from pathlib import Path,PurePosixPath
from datetime import datetime,timezone
O=Path(__file__).resolve().parent;B=O.parent;C=B/'typed-successor-run-bundle-r3';R2=B/'typed-successor-run-bundle-r2'
M='4fd48362ef6c56ec2b08d414193de829f6906f3c9bb4c2cd83e653bcb9860cad'
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M;m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
for r in rows:
 z=(C/r['path']).read_bytes();assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==r['git_blob_sha1']
assert len(rows)==107 and sum(r['bytes'] for r in rows)==1521533
path=C/'runtime/research_run_profile.py';tree=ast.parse(path.read_bytes())
names={'source_name','module_name','need','encoded','_core_contract','contract'};nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
env=dict(hashlib=hashlib,json=json,re=re,SCHEMA='deterministic_RUN_role_source_profile_v1',ROLES=('control','material','result'),SHA=re.compile('[0-9a-f]{64}'),BUNDLE_SCHEMA='deterministic_RUN_private_resource_bundle_profile_v2')
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec',dont_inherit=True),env)
builderpath=C/'runtime/build_bundle_profile.py';bt=ast.parse(builderpath.read_bytes());bnodes=[n for n in bt.body if isinstance(n,ast.FunctionDef)]
benv=dict(ast=ast,copy=copy,hashlib=hashlib,json=json,PurePosixPath=PurePosixPath,SCHEMA=env['BUNDLE_SCHEMA'],MANIFEST_SCHEMA='fixed_private_RUN_bundle_manifest_v2',CONTROL_ADD='qf_finite_successor_rule_r1.py',MATERIAL_ADD='qf_successor_stdlib_r1.py')
exec(compile(ast.Module(body=bnodes,type_ignores=[]),str(builderpath),'exec',dont_inherit=True),benv)
cases=[]
def profile(core_names,groups):
 roles=dict(control={n:'a'*64 for n in core_names},material={'mat.py':'b'*64},result={'res.py':'c'*64});deps={n:[] for v in roles.values() for n in v};core=dict(schema_version=env['SCHEMA'],mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies=deps)
 core['source_directory']='11_packages/research_supply/run-source-'+hashlib.sha256(env['encoded']({'profiles':roles,'dependencies':deps})).hexdigest()+'/runtime'
 bundles=[]
 for i,group in enumerate(groups):
  pin=str(i+1)*64;bundles.append(dict(manifest=dict(path='11_packages/research_supply/private-resource-'+pin+'/BUNDLE.json',sha256=pin),modules={n:'d'*64 for n in group}))
 return dict(schema_version=env['BUNDLE_SCHEMA'],mission=core['mission'],core_profile=core,private_bundles=bundles,dependencies={n:[] for n in list(deps)+[n for g in groups for n in g]},source_directory=core['source_directory'])
for name,core,groups in [('old_core_private_CE',['shared.py'],[['shared/__init__.py']]),('internal_private_alias',['main.py'],[['shared.py','shared/__init__.py']]),('two_bundle_alias',['main.py'],[['shared.py'],['shared/__init__.py']]),('internal_core_v2_alias',['shared.py','shared/__init__.py'],[['private.py']])]:
 p=profile(core,groups)
 try:env['contract'](p,p['core_profile']['profiles']['control'])
 except ValueError as e:assert str(e)=='research_run_profile:bundle_canonical_module_namespace_collision'
 else:raise AssertionError(name)
 cases.append(dict(name=name,status='PASS_REFUSED_BEFORE_FILE_READ_OR_INSTALL'))
for name,core,groups in [('package_child',['main.py'],[['shared/__init__.py','shared/child.py']]),('two_distinct_bundles',['main.py'],[['a/__init__.py'],['b/__init__.py']])]:
 p=profile(core,groups);pins=env['contract'](p,p['core_profile']['profiles']['control']);assert len(pins)==len(set(env['module_name'](n) for n in pins));cases.append(dict(name=name,status='PASS'))
new={n:b'VALUE=1\n' for n in ('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py','qf_finite_successor_rule_r1.py','qf_successor_stdlib_r1.py')}
def assemble(core_extra,private):
 sources={n:new[n] for n in list(new)[:3]};sources.update({'mat.py':b'M=1\n','res.py':b'R=1\n'});sources.update({n:b'C=1\n' for n in core_extra});roles=dict(control={n:benv['sha'](sources[n]) for n in list(new)[:3]+core_extra},material={'mat.py':benv['sha'](sources['mat.py'])},result={'res.py':benv['sha'](sources['res.py'])})
 core=dict(schema_version=env['SCHEMA'],mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies={n:[] for n in sources},source_directory='recomputed')
 return benv['assemble'](core,sources,new,{'runtime/'+n:b'P=1\n' for n in private},private)
for core,private in [(['shared.py'],['shared/__init__.py']),([],['shared.py','shared/__init__.py']),(['shared.py','shared/__init__.py'],['private.py'])]:
 try:assemble(core,private)
 except ValueError as e:assert str(e)=='bundle_profile_builder:canonical_module_namespace_collision'
 else:raise AssertionError('builder_alias_accepted')
 cases.append(dict(name='builder_alias_'+str(len(cases)),status='PASS_NO_STAGING'))
result=assemble([],['shared/__init__.py','shared/child.py']);p=result['profile'];env['contract'](p,p['core_profile']['profiles']['control']);cases.append(dict(name='builder_valid_package_child',status='PASS'))
for n in ('_core_contract','read_source'):
 old=next(z for z in ast.parse((R2/'runtime/research_run_profile.py').read_bytes()).body if isinstance(z,ast.FunctionDef) and z.name==n);current=next(z for z in tree.body if isinstance(z,ast.FunctionDef) and z.name==n);assert ast.dump(old,include_attributes=False)==ast.dump(current,include_attributes=False)
assert (C/'runtime/research_run_bootstrap.py').read_bytes()==(R2/'runtime/research_run_bootstrap.py').read_bytes()
author={}
for name in ('AUTHOR_NAMESPACE_FORWARD.json','AUTHOR_BUNDLE_DATA.json','AUTHOR_SOURCE_STAGE.json'):
 z=(C/name).read_bytes();author[name]=dict(bytes=len(z),sha256=hashlib.sha256(z).hexdigest())
assert json.loads((C/'AUTHOR_NAMESPACE_FORWARD.json').read_bytes())['tests']==11
for r in rows:
 z=(C/r['path']).read_bytes();assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256']
(O/'DATA_RESULTS.json').write_text(json.dumps(dict(schema='independent_RUN_bundle_namespace_data_r3',actual_utc=datetime.now(timezone.utc).isoformat(),status='PASS',tests=len(cases),cases=cases,manifest_sha256=M,files=107,bytes=1521533,all_size_SHA_gitblob_match=True,existing_author_result_identity=author,old_v1_readsource_AST_exact=True,bootstrap_exact_R2=True,staging=False,installed=False,application=False,issuer=False,production=False,dynamic_replacement=False),indent=2)+'\n')
print(json.dumps(dict(status='PASS',checks=len(cases),installed=False)))
