"""Pure source-map tests; no vendor, Worker or native child execution."""
import hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent
sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import build_ft9_component_map as m
source=HERE.parent/'typed-ft9-memory-export-r1';raw=(source/'MANIFEST.json').read_bytes();manifest=json.loads(raw)
cases=[]
plan=m.source_map(raw,manifest,current_modules={});assert plan['stage_only'] and not plan['install_permitted'] and len(plan['members'])==5;cases.append('exact_five_source_names_and_sha_map')
old={'qf_native_execution_contract':m.OLD_EXECUTION}
plan=m.source_map(raw,manifest,current_modules=old)
assert len(plan['same_name_different_source'])==1 and not plan['current_namespace_installable'];cases.append('actual_R3_old_v1_name_collision_reported_no_overlay')
new={'qf_native_execution_contract':m.PINS['qf_native_execution_contract.py']}
plan=m.source_map(raw,manifest,current_modules=new);assert not plan['same_name_different_source'] and not plan['loaded_namespace_qualified'] and not plan['install_permitted'];cases.append('exact_source_reuse_not_loaded_or_install_qualification')
assert all(r['target_relative_to_isolated_child_graph']==r['source'].split('/')[-1] for r in plan['members']);cases.append('original_cost_names_preserved_not_renamed')
for name,wire,obj,current,code in (
 ('wrong_manifest_bytes',b'{}',manifest,{},'frozen_manifest_identity'),
 ('changed_manifest_object',raw,dict(manifest,unauthenticated_extra=True),{},'manifest_shape'),
 ('false_current_pin',raw,manifest,{'qf_native_execution_contract':False},'current_source_map'),
 ('null_current_map',raw,manifest,None,'current_source_map')):
 try:m.source_map(wire,obj,current_modules=current)
 except ValueError as e:assert code in str(e);cases.append(name)
 else:raise AssertionError(name)
print(json.dumps({'schema':'FT9_plain_install_map_tests_r1','tests':len(cases),'cases':cases,
 'vendor_or_Worker_imported':False,'runtime_namespace_replaced':False,'process_or_native':False,'production':False,'grant':False},indent=2))
