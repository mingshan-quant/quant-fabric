"""Focused plain profile data; no staging, install, application or issuer."""
import ast,copy,hashlib,importlib.util,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent.parent

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
loader=load('namespace_profile',HERE/'runtime/research_run_profile.py')
builder=load('namespace_builder',HERE/'runtime/build_bundle_profile.py')
cases=[]
def reject(label,fn,code):
 try:fn()
 except ValueError as exc:
  assert code in str(exc),str(exc);cases.append(label)
 else:raise AssertionError(label)
def profile(core_names,bundle_groups):
 roles=dict(control={},material={'material.py':'b'*64},result={'result.py':'c'*64})
 roles['control']={n:'a'*64 for n in core_names}
 deps={n:[] for v in roles.values() for n in v}
 core=dict(schema_version=loader.SCHEMA,mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies=deps)
 core['source_directory']='11_packages/research_supply/run-source-'+builder.sha(builder.encode(dict(profiles=roles,dependencies=deps)))+'/runtime'
 bundles=[]
 for number,names in enumerate(bundle_groups):
  pin=str(number+1)*64
  bundles.append(dict(manifest=dict(path='11_packages/research_supply/private-resource-'+pin+'/BUNDLE.json',sha256=pin),modules={n:'d'*64 for n in names}))
 allnames=list(deps)+[n for group in bundle_groups for n in group]
 return dict(schema_version=loader.BUNDLE_SCHEMA,mission=core['mission'],core_profile=core,private_bundles=bundles,dependencies={n:[] for n in allnames},source_directory=core['source_directory'])
for label,core,bundles in (
 ('core_bundle_alias',['shared.py'],[['shared/__init__.py']]),
 ('within_bundle_alias',['main.py'],[['shared.py','shared/__init__.py']]),
 ('cross_bundle_alias',['main.py'],[['shared.py'],['shared/__init__.py']]),
 ('within_core_alias_v2',['shared.py','shared/__init__.py'],[['private.py']])):
 value=profile(core,bundles)
 reject(label,lambda:loader.contract(value,value['core_profile']['profiles']['control']),'bundle_canonical_module_namespace_collision')
for label,core,bundles in (
 ('package_and_child_distinct',['main.py'],[['shared/__init__.py','shared/child.py']]),
 ('different_roots_distinct',['shared.py'],[['private.py']])):
 value=profile(core,bundles);pins=loader.contract(value,value['core_profile']['profiles']['control'])
 assert len(pins)==len({loader.module_name(n) for n in pins});cases.append(label)
# Same namespace rule in pure builder runs before its caller can stage any files.
new={n:b'VALUE=1\n' for n in ('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py','qf_finite_successor_rule_r1.py','qf_successor_stdlib_r1.py')}
def assemble(core_extra,private_names):
 roles=dict(control={n:builder.sha(new[n]) for n in list(new)[:3]},material={'material.py':builder.sha(b'M=1\n')},result={'result.py':builder.sha(b'R=1\n')})
 for n in core_extra:roles['control'][n]=builder.sha(b'C=1\n')
 sources={n:new[n] for n in list(new)[:3]};sources.update({'material.py':b'M=1\n','result.py':b'R=1\n'});sources.update({n:b'C=1\n' for n in core_extra})
 core=dict(schema_version=loader.SCHEMA,mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=roles,dependencies={n:[] for n in sources},source_directory='not_used_before_builder_recomputes')
 return builder.assemble(core,sources,new,{'runtime/'+n:b'P=1\n' for n in private_names},private_names)
for label,core,private in (
 ('builder_core_bundle_alias',['shared.py'],['shared/__init__.py']),
 ('builder_internal_bundle_alias',[],['shared.py','shared/__init__.py']),
 ('builder_internal_core_alias',['shared.py','shared/__init__.py'],['private.py'])):
 reject(label,lambda:assemble(core,private),'canonical_module_namespace_collision')
value=assemble([],['shared/__init__.py','shared/child.py']);assert len(loader.contract(value['profile'],value['profile']['core_profile']['profiles']['control']))==9;cases.append('builder_package_and_child_distinct')
old=ast.parse((HERE/'upstream/research_run_profile.py').read_bytes());current=ast.parse((HERE/'runtime/research_run_profile.py').read_bytes())
original=next(n for n in old.body if isinstance(n,ast.FunctionDef) and n.name=='contract')
core=copy.deepcopy(next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=='_core_contract'));core.name='contract'
assert ast.dump(original,include_attributes=False)==ast.dump(core,include_attributes=False);cases.append('original_v1_contract_AST_exact')
result=dict(schema='private_RUN_namespace_forward_author_r3',tests=len(cases),cases=cases,plain_data=True,staging=False,installed=False,application=False,issuer=False,production=False,Provider=False,dynamic_function_substitution=False)
(HERE/'AUTHOR_NAMESPACE_FORWARD.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
