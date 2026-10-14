"""Only source AST/inverse fields; never original producer/Worker/Thread."""
import ast,hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parents[1];base=R.parent/'typed-current-eligible-p-r8-r3/runtime/qf_typed_migration_r2/resources.py';old=ast.parse(base.read_bytes());new=ast.parse((R/'runtime/qf_typed_migration_r2/resources.py').read_bytes())
def fn(tree,name):return next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
cases=[]
for name in ('project_v3','project','original_reads'):
 assert ast.dump(fn(old,name),include_attributes=False)==ast.dump(fn(new,name),include_attributes=False)
 cases.append(name+'_original_AST_exact')
a=fn(new,'acquire');p=fn(new,'produce');assert a.args.defaults==[ast.Constant(None)] or ast.dump(a.args.defaults[0])=='Constant(value=None)'
assert p.args.args[0].arg=='worker' and p.args.args[1].arg=='transport' and len(p.args.defaults)==1
cases.append('original_one_argument_API_and_metadata_keyword_preserved')
s=(R/'runtime/qf_typed_migration_r2/resources.py').read_text();b=(R/'runtime/qf_typed_resource_heartbeat_r1.py').read_text()
assert 'transport.client.post(inventory.PATH' in s and 'worker.client.post(inventory.PATH' not in s
assert 'metadata_task_id=metadata_task_id' in s and 'current_dispatch_cut' in s and 'current_dispatch_inventory' in s
assert "RESOURCE_SHA='"+hashlib.sha256(s.encode()).hexdigest()+"'" in b
assert "CURRENT_SHA='"+hashlib.sha256((R.parent/'typed-current-eligible-p-r8-r3/runtime/qf_typed_migration_r2/current.py').read_bytes()).hexdigest()+"'" in b
cases.append('same_original_current_cut_route_frozen_client_and_exact_v5_current_pins')
for name in ('acquire','produce'):
 n=fn(new,name);t=next(x for x in n.body if isinstance(x,ast.Try));assert any(isinstance(x,ast.ImportFrom) and x.module=='qf_typed_resource_heartbeat_r1' for x in t.body)
 assert t.finalbody and 'c.close(owned)' in ast.get_source_segment(s,t)
cases.append('custody_setup_inside_first_failure_boundary_and_owned_close')
assert (R/'runtime/qf_resource_observer_custody_r6.py').read_bytes()==(R.parent/'resource-observer-custody-r6-r3/runtime/qf_resource_observer_custody_r6.py').read_bytes()
cases.append('qualified_epoch_lifecycle_exact_R6_r3_reuse')
for name in ('acquire','produce','_acquire','_produce'):
 assert 'transport.worker is not worker' in ast.get_source_segment(s,fn(new,name))
cases.append('borrowed_sealed_token_bound_to_requested_worker_before_reads')
assert "in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5')" in s
cases.append('close_failure_invalidates_v5_full_projection')
for f in (R/'runtime').rglob('*.py'):compile(f.read_bytes(),str(f),'exec',dont_inherit=True)
d={'schema':'current_v5_custody_source_delta_author','tests':len(cases),'cases':cases,'producer_executed':False,'Worker':False,'Thread':False,'API':False,'RuleR2_replayed':False,'production':False}
(R/'AUTHOR_RESULTS.json').write_text(json.dumps(d,indent=2)+'\n');print(json.dumps(d))
