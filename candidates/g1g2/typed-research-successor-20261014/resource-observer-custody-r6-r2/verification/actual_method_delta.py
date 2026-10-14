"""Plain idle-state/AST delta only; no original Worker/IO/Thread imports."""
import ast,json
from pathlib import Path
from types import SimpleNamespace
root=Path(__file__).resolve().parents[1];source=(root/'runtime/qf_typed_resource_heartbeat_r1.py').read_text();tree=ast.parse(source)
fn=next(n for n in tree.body if type(n) is ast.FunctionDef and n.name=='idle')
ns={};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<idle-plain-delta>','exec'),ns)
worker=SimpleNamespace(_running=True,_instance_lock_handle=SimpleNamespace(closed=False),_research_d_io=SimpleNamespace(_task=None),config={},_current_claim_context={})
assert ns['idle'](worker) is True
worker._running=False;assert ns['idle'](worker) is False;worker._running=True
worker._instance_lock_handle.closed=True;assert ns['idle'](worker) is False;worker._instance_lock_handle.closed=False
worker._instance_lock_handle=None;assert ns['idle'](worker) is False;worker._instance_lock_handle=SimpleNamespace(closed=False)
worker._current_claim_context={'claim_id':'plain-fixture'};assert ns['idle'](worker) is False
note=next(n for n in tree.body if type(n) is ast.FunctionDef and n.name=='original_note');text=ast.unparse(note)
assert 'loaded.module(typed_module)' in text and "loaded.instance(io, typed_module, 'TypedResearchDIO')" in text and 'type(io) is typed_module.TypedResearchDIO' in text
assert 'bound.__func__ is expected' in text and 'current.original_io.ResearchDIO.note_original_lease_renewal' in text
print(json.dumps(dict(schema='resource_heartbeat_actual_method_delta_r5',checks=6,plain_fixture=True,actual_runtime_imported=False,Thread_or_producer_executed=False,production=False)))
