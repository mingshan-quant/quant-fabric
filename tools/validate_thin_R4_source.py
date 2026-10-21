"""Finite R4 default compatibility Source layer; no production import or action."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path

FORWARD='evidence/thin-R4-source-forward.json'
FORWARD_SHA='27909a5f7527ec3cb2b072c7ae1a4c27fb14f1e6479b0924c597d142c5068e10'

def need(value,code):
    if not value:
        raise ValueError('thin_R4_Source:' + code)

def validate(root):
    root=Path(root).resolve(strict=True)
    spec=importlib.util.spec_from_file_location('_R4_frozen_reader',root/'tools/validate_k_published_source.py')
    reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
    raw=reader.checked(root,FORWARD)
    need(hashlib.sha256(raw).hexdigest() == FORWARD_SHA,'FROZEN_FORWARD')
    forward=json.loads(raw)
    need(forward['schema'] == 'finite_thin_R4_Source_forward_v1' and forward['Source_only'] is True and
         all(forward[k] is False for k in ('runtime_GO','R3_history_modified','RUN_Native_changed')), 'SOURCE_ONLY_SCOPE')
    refs=forward['refs']
    bodies={n:reader.checked(root,r['path'],{k:r[k] for k in ('bytes','sha256')}) for n,r in refs.items()}
    manifest=json.loads(bodies['MANIFEST.json']);proof=json.loads(bodies['FIXED_PATH_DEFAULT_BUILD_PROOF.json'])
    need(manifest['runtime_or_live_authority_proven'] is False and manifest['RUN_or_Native_rebuilt'] is False and
         manifest['original_modules_modified'] is False and manifest['typed_evaluator_or_Source_cap_extended'] is False and
         manifest['R3_failure_and_spent_budget_preserved'] is True,'UNCHANGED_AUTHORITY_AND_CAPS')
    p1=json.loads(bodies['P1'])
    need(p1['decision'] == 'SOURCE_PASS_FOR_ONE_MAIN_BUDGETED_ACTUAL_SOURCECHECK_NOT_RUNTIME_OR_AUTHORITY_GO', 'NONAUTHOR_SOURCE_REVIEW_SCOPE')
    base='tools/root_ops/owned_governed_thin_bridge/'
    source=bodies['generated/observer_owned_governed_entry.Source.py']
    need(len(source) == manifest['entry']['bytes'] == 28902 and hashlib.sha256(source).hexdigest() ==
         manifest['entry']['sha256'] == '131c75b8b7acbd44c932b29ed08efaa0cb05893214fb5e192ea4efe614fe5580','CURRENT_R4_ENTRY_WHOLE')
    old=reader.checked(root,base+'r3/generated/observer_owned_governed_entry.Source.py',dict(bytes=25013,
         sha256='d0cb88c4eaa7026f11a0b036ff0a17d9214e694e72c46e097afe62296995ce7b'))
    def definitions(raw):
        return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(raw).body
                if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}
    before,after=definitions(old),definitions(source)
    changed={n for n in before if before[n] != after.get(n)}
    need(changed == {'qualified_sources'} and changed == set(proof['R3_functions_AST_changed_only']) and
         set(before)-changed == set(proof['all_other_original_functions_and_class_AST_unchanged']) and
         proof['helper_literal_unchanged'] is True,'NINE_BUSINESS_DEFINITIONS_UNCHANGED')
    literals={n.targets[0].id:n.value for n in ast.parse(source).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
    entry_rel=ast.literal_eval(literals['ENTRY_REL'])
    need(entry_rel == manifest['entry']['Root_relative_path'] and
         ast.literal_eval(literals['PROFILE_SHA']) == manifest['profile']['sha256'],'ENTRY_PROFILE_LITERAL_JOIN')
    owner=json.loads(bodies['generated/RUN-owner-scope.json'])
    need(owner == {'schema_version':'research_consumer_owner_scope_v1',
         'entrypoints':{'/opt/quant-fabric/'+entry_rel:manifest['entry']['sha256']},
         'import_modules':{'main':{'path':'/opt/quant-fabric/06_services/cloud-hub-api/main.py',
          'sha256':'f06595d25f3e1120297629bbae5d63cc1a992bfea1f3627f14aaeb8e210f2456'}}}, 'EXACT_R4_OWNER_NO_OTHER_IMPORT')
    ci=json.loads(bodies['CI-adapters'])
    need(ci['Root_config_copied'] is False and ci['only_controlled_path_and_Source_rebuild_adaptations'] is True and
         len(ci['adapters']) == 3,'CLOSED_CI_ADAPTERS')
    for row in ci['adapters']:
        text=reader.checked(root,row['original_path'],row['original']).decode()
        for change in row['replacements']:
            need(text.count(change['before']) == change['count'],'EXACT_CI_TRANSFORM')
            text=text.replace(change['before'],change['after'])
        need(text.encode() == reader.checked(root,row['adapter_path'],row['adapter']), 'NO_UNDECLARED_CI_EDIT')
    need(sum(r['methods_or_checks'] for r in ci['adapters']) == 35, '21_CONTROL_3_KERNEL_11_COMPLETE_SOURCE_CHECKS')
    rows=[dict(target=refs[name]['path'],**{k:refs[name][k] for k in ('bytes','sha256')}) for name in
          ('generated/observer_owned_governed_entry.Source.py','generated/RUN-owner-scope.json','fixed_path_default_qualification.fragment.Source.py')]
    return dict(Source_only=True,runtime_GO=False,rows=rows)

if __name__ == '__main__':
    value=validate(Path(__file__).resolve().parents[1])
    print(json.dumps(dict(Source_only=True,R4_sources=len(value['rows']),runtime_GO=False),sort_keys=True))
