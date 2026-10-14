"""Pure finite RUN/profile assembly; caller owns source-only staging writes.

No application, install, issuer/claim, signature, cost settlement or grant call.
The old v1 role inventory is copied with explicit reviewed substitutions;
private resource modules/assets are referenced by an immutable manifest.
"""
import ast,copy,hashlib,json
from pathlib import PurePosixPath

SCHEMA='deterministic_RUN_private_resource_bundle_profile_v2'
MANIFEST_SCHEMA='fixed_private_RUN_bundle_manifest_v2'
CONTROL_ADD='qf_finite_successor_rule_r1.py'
MATERIAL_ADD='qf_successor_stdlib_r1.py'

def need(ok,code):
 if not ok:raise ValueError('bundle_profile_builder:'+code)

def encode(value):return json.dumps(value,sort_keys=True,separators=(',',':')).encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()

def imported_sources(raw,pins):
 result=set()
 for node in ast.walk(ast.parse(raw)):
  names=([node.module] if isinstance(node,ast.ImportFrom) and node.module else
      [v.name for v in node.names] if isinstance(node,ast.Import) else [])
  for imported in names:
   parts=imported.split('.')
   for i in range(1,len(parts)+1):
    prefix='/'.join(parts[:i])
    for name in (prefix+'.py',prefix+'/__init__.py'):
     if name in pins:result.add(name)
 return sorted(result)


def assemble(base_core,base_sources,new_sources,bundle_files,bundle_modules):
 """All bytes explicit; no pathname fallback and no old pin alternatives."""
 need(type(base_core) is dict and base_core.get('schema_version')=='deterministic_RUN_role_source_profile_v1', 'fixed_base_core')
 core=copy.deepcopy(base_core);pins={n:s for members in core['profiles'].values() for n,s in members.items()}
 need(set(pins)==set(base_sources) and all(type(raw) is bytes and sha(raw)==pins[n] for n,raw in base_sources.items()), 'all_base_source_bytes_exact')
 need(set(new_sources)=={'research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py',CONTROL_ADD,MATERIAL_ADD},'five_reviewed_forward_sources')
 need(CONTROL_ADD not in pins and MATERIAL_ADD not in pins,'new_source_name_conflict')
 sources=dict(base_sources)
 for name in ('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py'):
  need(name in core['profiles']['control'] and type(new_sources[name]) is bytes,'existing_control_owner')
  core['profiles']['control'][name]=sha(new_sources[name]);sources[name]=new_sources[name]
 core['profiles']['control'][CONTROL_ADD]=sha(new_sources[CONTROL_ADD]);sources[CONTROL_ADD]=new_sources[CONTROL_ADD]
 core['profiles']['material'][MATERIAL_ADD]=sha(new_sources[MATERIAL_ADD]);sources[MATERIAL_ADD]=new_sources[MATERIAL_ADD]
 need(all(1<=len(members)<=32 for members in core['profiles'].values()),'original_role32_bound')
 corepins={n:s for members in core['profiles'].values() for n,s in members.items()}
 core['dependencies']={name:imported_sources(raw,corepins) for name,raw in sources.items()}
 identity=sha(encode({'profiles':core['profiles'],'dependencies':core['dependencies']}))
 core['source_directory']='11_packages/research_supply/run-source-'+identity+'/runtime'
 need(type(bundle_files) is dict and 1<=len(bundle_files)<=128 and type(bundle_modules) is list and
      1<=len(bundle_modules)<=64 and len(set(bundle_modules))==len(bundle_modules),'finite_bundle_inventory')
 rows=[];modules={};all_sources=dict(sources)
 for path,raw in sorted(bundle_files.items()):
  p=PurePosixPath(path)
  need(type(raw) is bytes and 0<len(raw)<=524288 and not p.is_absolute() and '..' not in p.parts and
       1<=len(p.parts)<=3,'private_source_path_and_bound')
  module_name=path[len('runtime/'):] if path.startswith('runtime/') else None
  kind='module' if module_name in bundle_modules else 'asset'
  if kind=='module':
   need(module_name not in corepins and module_name not in modules,'private_namespace_collision')
   modules[module_name]=sha(raw);all_sources[module_name]=raw
  rows.append(dict(path=path,bytes=len(raw),sha256=sha(raw),kind=kind))
 need(set(modules)==set(bundle_modules),'declared_modules_complete')
 manifest=dict(schema=MANIFEST_SCHEMA,files=rows);manifest_raw=encode(manifest)
 manifest_ref=dict(path='11_packages/research_supply/private-resource-'+sha(manifest_raw)+'/BUNDLE.json',sha256=sha(manifest_raw))
 allpins=dict(corepins,**modules)
 need(len({n[:-3].removesuffix('/__init__').replace('/','.') for n in allpins})==len(allpins),
      'canonical_module_namespace_collision')
 need(len(allpins)<=160 and sum(len(raw) for raw in all_sources.values())+
      sum(len(bundle_files[row['path']]) for row in rows if row['kind']=='asset')+len(manifest_raw)<=4194304,
      'original4MiB_aggregate_source_bound')
 profile=dict(schema_version=SCHEMA,mission=core['mission'],core_profile=core,private_bundles=[dict(manifest=manifest_ref,modules=modules)],
      dependencies={name:imported_sources(raw,allpins) for name,raw in all_sources.items()},source_directory=core['source_directory'])
 return dict(profile=profile,core_sources=sources,bundle_manifest=manifest,bundle_manifest_raw=manifest_raw,
      bundle_files=bundle_files,source_only=True,installed=False,actual_native_role=False)
