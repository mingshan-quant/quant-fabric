"""Pure source mapping for a separate FT9 child graph, never an installer.

No sys.path/sys.modules changes, process launch, signature or effects permission.
"""
import hashlib
import json

MEMORY_MANIFEST='6db41f0944ae54a223613de29ae4cb14428dd734fbd4f90a2a54ca9931380fcd'
OLD_EXECUTION='765ea4a24297f2337ecc8178439c94ebc8369621c785eeaefa1264f73dfee673'
PINS={
 'qf_native_cashflow_v2.py':'bbcbf592c293724ced013d6cbce243e949ec30c61d61959e24da6939eabe4603',
 'qf_native_execution_contract.py':'bb584ea7505a29cb6429768f7f41c285b841c94c9f97cc49beeee5d16cbd558b',
 'qf_research_cashflow.py':'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b',
}
MAX_MEMBERS=64
MAX_COMPONENT_BYTES=2*1024*1024

def need(value,code):
 if not value:raise ValueError('ft9_component_map:'+code)

def source_map(manifest_bytes,manifest,*,current_modules):
 """Plain original manifest data only. Reports collision; never renames source.

 current_modules is the caller's source-only name->SHA mapping, not proof of a
 live namespace. Root/physical/loaded resolver binding remains a separate gate.
 """
 need(type(manifest_bytes) is bytes and hashlib.sha256(manifest_bytes).hexdigest()==MEMORY_MANIFEST,'frozen_manifest_identity')
 need(type(manifest) is dict and type(manifest.get('files')) is list
  and json.loads(manifest_bytes)==manifest,'manifest_shape')
 need(type(current_modules) is dict and all(type(k) is str and type(v) is str and len(v)==64
  and all(c in '0123456789abcdef' for c in v) for k,v in current_modules.items()),'current_source_map')
 rows=manifest['files'];selected=[r for r in rows if type(r) is dict and type(r.get('path')) is str and r['path'].startswith('runtime/')]
 need(len(rows)==31 and len(selected)==5 and len(selected)<=MAX_MEMBERS,'fixed_member_count')
 names=[];total=0;mapped=[];collisions=[]
 for r in selected:
  need(set(r)>={'path','bytes','sha256','git_blob_sha1'},'member_shape')
  target=r['path'].removeprefix('runtime/')
  need(target.endswith('.py') and '/' not in target and '\\' not in target and target!='__init__.py','original_flat_module')
  module=target[:-3]
  need(module.isidentifier() and module not in names,'module_collision');names.append(module)
  need(type(r['bytes']) is int and 0<r['bytes']<=MAX_COMPONENT_BYTES,'member_bound')
  pin=r['sha256'];need(type(pin) is str and len(pin)==64 and all(c in '0123456789abcdef' for c in pin),'member_pin')
  if target in PINS:need(pin==PINS[target],'original_cost_pin')
  total+=r['bytes'];need(total<=MAX_COMPONENT_BYTES,'aggregate_bound')
  prior=current_modules.get(module)
  if prior is not None and prior!=pin:
   collisions.append({'module':module,'current_source_sha256':prior,'candidate_sha256':pin})
  mapped.append({'source':r['path'],'target_relative_to_isolated_child_graph':target,
   'original_module':module,'bytes':r['bytes'],'sha256':pin,
   'current_graph_action':'EXACT_REUSE' if prior==pin else 'NO_OVERLAY',
   'deployment_action':'STAGE_SEPARATE_IMMUTABLE_CHILD_SOURCE_GRAPH'})
 need(set(PINS)<=set(x['target_relative_to_isolated_child_graph'] for x in mapped),'original_cost_closure')
 return {'schema':'FT9_component_original_source_map_r1','members':mapped,'component_bytes':total,
  'same_name_different_source':collisions,'current_namespace_installable':not collisions,
  'loaded_namespace_qualified':False,'stage_only':True,'install_permitted':False,
  'child_or_Job_implemented':False,'grant':False,
  'vendor_source_action':'VERIFY original package_root/relative source inventory; do not install source witnesses as a vendor distribution',
  'binding':'Original resolver and actual READY must select this isolated graph. No task-selected path, import alias, sys.path/sys.modules mutation or current Worker overlay.'}
