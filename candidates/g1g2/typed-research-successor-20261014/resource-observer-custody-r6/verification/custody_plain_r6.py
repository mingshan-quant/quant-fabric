"""New R6 plain state/immutable values + AST. No original Worker/API/Thread run."""
import ast,hashlib,importlib.util,json,sys
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True
R=Path(__file__).resolve().parents[1]
p=R/'runtime/qf_resource_observer_custody_r6.py'
spec=importlib.util.spec_from_file_location('custody_plain_r6',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
cases=[]
w=SimpleNamespace(_running=True,_instance_lock_handle=SimpleNamespace(closed=False))
s=m.state(w);assert s.epoch==0 and not s.retiring
with m.publication(w):
 assert s.publishers==1 and s.epoch==1 and not m.generation_current(w,0)
 with m.publication(w):assert s.publishers==2 and not m.generation_current(w,0)
assert s.publishers==0 and s.epoch==4 and not m.generation_current(w,0)
cases.append('overlapping_publication_epoch_has_no_even_epoch_escape_or_ABA')
try:
 with m.publication(w):raise LookupError('synthetic')
except LookupError:pass
assert s.publishers==0 and s.epoch==6;cases.append('failed_original_publisher_still_invalidates_old_generation')
f=m.FrozenClient(('https://fixed','synthetic',None,15,'fixed-ca',None),())
assert f.base_url=='https://fixed' and f.default_timeout==15
for key in ('base_url','_fields','_methods','token'):
 try:setattr(f,key,'synthetic-drift')
 except ValueError:pass
 else:raise AssertionError(key)
assert not hasattr(f,'__dict__');cases.append('private_client_fields_are_immutable_not_exposed_as_worker_client')
s.readers=1;m.retire(w);assert not m.drained(w) and not m.generation_current(w,6)
try:
 with m.publication(w):pass
except ValueError as e:assert str(e)=='resource_observer_r6:RETIRING'
else:raise AssertionError('retired publication')
snap=m.Snapshot(w,6,f);m.close(snap);assert m.drained(w)
try:m.close(snap)
except ValueError:pass
else:raise AssertionError('double-close')
cases.append('retirement_requires_reader_drain_and_blocks_new_publication')
# Fresh data object: no original worker, native or client action is executed.
w2=SimpleNamespace(_running=True,_instance_lock_handle=SimpleNamespace(closed=False))
s2=m.state(w2);assert m.generation_current(w2,0)
w2._instance_lock_handle.closed=True;assert not m.generation_current(w2,0)
cases.append('closed_instance_cannot_publish_current_resources')
helper=p.read_text();hook=(R/'runtime/qf_typed_resource_heartbeat_r1.py').read_text();res=(R/'runtime/qf_typed_migration_r2/resources.py').read_text()
for file in (R/'runtime').rglob('*.py'):compile(file.read_bytes(),str(file),'exec')
assert hashlib.sha256((R/'integration/ApiClient.original.txt').read_bytes()).hexdigest()==m.CLIENT_SOURCE_SHA
assert "CLIENT_SOURCE_SHA='309283f" in helper and "WORKER_SOURCE_BOUND" in helper and '1048576' in helper and 'fn.__defaults__' in helper
cases.append('actual_source_class_hash_loaded_code_defaults_and_transport_globals_are_checked')
assert 'worker.client.post' not in res and 'transport.client.post' in res and "current(transport)" in res and 'acquire(worker, transport)' in res
cases.append('complete_original_acquisition_uses_one_private_transport_generation')
tree=ast.parse(hook);projection=next(n for n in tree.body if type(n) is ast.FunctionDef and n.name=='projection')
assert not any(type(n) is ast.Call and type(n.func) is ast.Attribute and n.func.attr in ('join','sleep') for n in ast.walk(projection))
assert 'MAX_READ_SECONDS=85' in hook and 'MAX_QUEUE=8' in hook and 'CUSTODY_SHA=' in hook
cases.append('heartbeat_no_wait_and_original_85s_8queue_bounds_retained')
assert hook.index('drain(bridge)',hook.index('def acquire'))<hook.index('close(transport)',hook.index('def acquire'))
assert 'heartbeat_alive=final' in hook and 'RETIRE_DRAIN_BOUND' in hook and 'RETIRE_CALLBACK_UNPROVEN' in hook
cases.append('reader_lifetime_extends_through_callback_drain_release_waits_heartbeat')
transforms={
 '_commit_secure_transport':lambda s:s.replace('        from qf_resource_observer_custody_r6 import publication\n        with publication(self):\n','',1),
}
# Mechanical inverse of each exact original method, with no function execution.
for name in ('_commit_secure_transport','_activate_random_node_credential'):
 old=(R/f'integration/{name}.original.txt').read_text();new=(R/f'integration/{name}.forward.txt').read_text()
 lines=new.splitlines(keepends=True);start=next(i for i,line in enumerate(lines) if 'from qf_resource_observer_custody_r6 import publication' in line);body=lines[start+2:];restored=''.join(lines[:start])+''.join(line[4:] if line.startswith('    ') else line for line in body)
 assert restored==old,(name,'inverse');ast.parse(new.lstrip())
for name in ('_perform_update_handoff_if_ready','_perform_supervisor_restart_if_ready','shutdown','_release_instance_lock'):
 old=(R/f'integration/{name}.original.txt').read_text();new=(R/f'integration/{name}.forward.txt').read_text()
 kept=[line for line in new.splitlines(keepends=True) if not line.strip().startswith(('from qf_resource_observer_custody_r6 import retire','from qf_typed_resource_heartbeat_r1 import retire_and_drain','retire(self)','retire_and_drain(self'))]
 assert ''.join(kept)==old,name;ast.parse(new.lstrip())
assert 'final=True' in (R/'integration/_release_instance_lock.forward.txt').read_text()
cases.append('six_actual_methods_exact_inverse_preserves_original_other_effects')
old=(R/'integration/heartbeat.original.py.source.txt').read_text();new=(R/'integration/heartbeat.forward.py.source.txt').read_text()
restore=new.replace('        from qf_typed_resource_heartbeat_r1 import projection, note_renewal\n        payload["deterministic_resources"] = projection(self)\n','').replace('note_renewal(self, io, resp, payload)','io.note_original_lease_renewal(resp, payload)').replace('note_renewal(self, io, fallback_reply, payload)','io.note_original_lease_renewal(fallback_reply, payload)')
assert restore==old;cases.append('original_heartbeat_three_callsite_delta_exact_inverse')
result=dict(schema='resource_observer_custody_author_plain_r6',tests=len(cases),cases=cases,original_worker=False,thread=False,Job=False,API=False,producer=False,network=False,RuleR2_replayed=False,source_only=True)
(R/'AUTHOR_RESULTS_R6.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
