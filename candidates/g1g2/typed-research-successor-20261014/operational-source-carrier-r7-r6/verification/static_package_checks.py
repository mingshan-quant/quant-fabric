"""Static source qualification and pure spec data; no original module execution."""
import ast
import hashlib
import importlib.machinery
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent.parent
OLD=HERE.parent/'operational-source-carrier-r7-r5'

def constants(tree):
 return {t.id:ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
  for t in n.targets if isinstance(t,ast.Name) and t.id.startswith('SOURCE_IMPORT_')}

def dump(node):return ast.dump(node,include_attributes=False)
def main():
 raw=(HERE/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes()
 previous=(OLD/'runtime/qf_d_operational_source_carrier_v1.py').read_bytes()
 tree=ast.parse(raw);oldtree=ast.parse(previous)
 compile(raw,'<unexecuted-carrier>','exec',dont_inherit=True)
 current=constants(tree);old=constants(oldtree)
 pins=current['SOURCE_IMPORT_PINS'];targets=current['SOURCE_IMPORT_TARGETS'];packages=current['SOURCE_IMPORT_PACKAGES']
 cases=[]
 assert len(pins)==63 and tuple(pins.values())==tuple(old['SOURCE_IMPORT_PINS'].values())
 cases.append('63_SAME_PIN_VALUES_AND_ORDINALS')
 mapping={'__init__':'qf_d_storage','checkpoint':'qf_d_storage.checkpoint','consumer':'qf_d_storage.consumer',
  'sampler':'qf_d_storage.sampler','shanghai_zone':'qf_d_storage.shanghai_zone','storage_v2':'qf_d_storage.storage_v2'}
 assert list(pins)==[mapping.get(k,k) for k in old['SOURCE_IMPORT_PINS']]
 assert packages==('qf_d_storage',) and set(targets)==set(pins)
 assert len(set(targets.values()))==63
 cases.append('ONLY_SIX_ORIGINAL_PACKAGE_NAMES_CHANGED_NO_ALIAS')
 index=json.loads((HERE/'metadata/LOADER_SOURCE_INDEX.json').read_bytes())
 assert index==[{'ordinal':i,'module':n,'target':targets[n],'sha256':s,'is_package':n in packages} for i,(n,s) in enumerate(pins.items())]
 deps=json.loads((HERE/'metadata/SOURCE_DEPENDENCIES.json').read_bytes())['members']
 assert (HERE/'metadata/SOURCE_DEPENDENCIES.json').read_bytes()==(OLD/'metadata/SOURCE_DEPENDENCIES.json').read_bytes()
 assert len(deps)==61 and all(pins[next(n for n,t in targets.items() if t==r['target'])]==r['sha256'] for r in deps)
 for r in deps:
  source=HERE.parent/'frozen/runtime277'/r['source']
  b=source.read_bytes();assert len(b)==r['size_bytes'] and hashlib.sha256(b).hexdigest()==r['sha256']
 cases.append('61_ORIGINAL_DEPENDENCIES_EXACT_PATH_SIZE_SHA')
 root=Path('/fixed-original-package')
 package_spec=importlib.machinery.ModuleSpec('qf_d_storage',None,origin=str(root/targets['qf_d_storage']),is_package=True)
 package_spec.submodule_search_locations=[str(root/'qf_d_storage')]
 assert package_spec.parent=='qf_d_storage' and package_spec.submodule_search_locations==[str(root/'qf_d_storage')]
 for name in mapping.values():
  target=targets[name];assert target==('qf_d_storage/__init__.py' if name=='qf_d_storage' else name.replace('.','/')+'.py')
  if name!='qf_d_storage':
   spec=importlib.machinery.ModuleSpec(name,None,origin=str(root/target),is_package=False)
   assert spec.parent=='qf_d_storage' and spec.submodule_search_locations is None
 cases.append('PURE_STDLIB_MODULESPEC_PACKAGE_AND_FIVE_CHILD_DATA')
 # Do not run Finder or graph bodies. Check exact source branches and compare all unrelated AST bodies.
 classes={n.name:n for n in tree.body if isinstance(n,ast.ClassDef)}
 finder=ast.unparse(classes['FixedSourceFinder'])
 for expression in ("target is None", "parent in SOURCE_IMPORT_PACKAGES", "type(path) in (list, tuple)",
  "len(path) == 1", "type(path[0]) is str", "path[0] == str(self.package / parent.replace('.', '/'))",
  "path is None", "fullname.startswith('qf_')", "fullname in ('__init__', 'checkpoint', 'consumer', 'sampler', 'shanghai_zone', 'storage_v2')", "SOURCE_IMPORT_TARGETS[fullname]", "is_package=is_package"):
  assert expression in finder,expression
 cases.append('STATIC_DENY_RELOAD_FOREIGN_PATH_EXTRA_PATH_NONSTRING_UNKNOWN_QF_AND_FLAT_ALIAS')
 oldnodes={n.name:n for n in oldtree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 newnodes={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 changed=[n for n in oldnodes if dump(oldnodes[n])!=dump(newnodes[n])]
 assert set(changed)=={'qualify','fixed_import_classes','FixedSourceFinder','import_fixed_sources'}
 assert dump(classes['FixedSourceLoader'])==dump(oldnodes['FixedSourceLoader'])
 for name in ('audit','run','claim_fields','capture_claim','custody','safe_audit_context','read'):
  assert dump(oldnodes[name])==dump(newnodes[name])
 cases.append('ALL_CLAIM_AUDIT_READ_REPLAY_LOADER_EXEC_AND_FINITE_OUTLET_AST_UNCHANGED')
 for name in ('build_source_carrier_delta.py','qf_d_finite_positive_operational_config_v6.py','qf_d_operational_diagnostic_v1.py'):
  assert (HERE/'runtime'/name).read_bytes()==(OLD/'runtime'/name).read_bytes()
 cases.append('EXACT_REAL189_THREE_PIN_BUILDER_AND_TWO_RUNTIME_BYTES_REUSED')
 fixed=ast.unparse(newnodes['fixed_import_classes']);qualification=ast.unparse(newnodes['qualify'])
 for name in ('SOURCE_IMPORT_TARGETS','SOURCE_IMPORT_PACKAGES'):
  assert name in fixed and name in qualification
 for fragment in ('spec.origin', 'spec.submodule_search_locations', 'loaded.__path__', 'loaded.__package__'):
  assert fragment in ast.unparse(newnodes['import_fixed_sources'])
 cases.append('STATIC_TARGET_TABLE_REQUALIFICATION_AND_WARM_PACKAGE_SPEC_IDENTITY')
 ce=(HERE/'metadata/CE_190_SOURCE_GRAPH_PACKAGE_NAMESPACE_01.json').read_bytes()
 assert len(ce)==4693 and hashlib.sha256(ce).hexdigest()=='c7bbb0a1d9f976a7776e2d3c13d2f6e401783c0a24f37f18f75347938e95f2fd'
 cases.append('MAIN_CE_EXACT_RECEIVED_BYTES')
 result={'schema':'static_package_namespace_delta_checks_v1','cases':cases,'count':len(cases),'carrier_sha256':hashlib.sha256(raw).hexdigest(),
  'changed_ast_bodies':changed,'source_body_or_Finder_executed':False,'platform_stopped_dynamic_review_retried':False,
  'application_imported':False,'audit_installed':False,'meta_path_changed':False,'native_or_production':False,
  'qualification':'STATIC_SOURCE_AND_PURE_METADATA_ONLY_NOT_DYNAMIC_NATIVE_OR_GRANT'}
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
