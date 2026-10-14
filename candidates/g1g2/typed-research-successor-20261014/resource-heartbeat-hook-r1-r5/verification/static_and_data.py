"""Source+plain-data only. No worker, IO/CP, thread, network or producer run."""
import ast,hashlib,importlib.util,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
p=ROOT/'runtime/qf_typed_resource_heartbeat_r1.py'
spec=importlib.util.spec_from_file_location('resource_plain_r1',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
cases=[]
value={'lease_expires_at':'SYNTHETIC','claim_id':'SYNTHETIC','list':[None,True,1,1.5]}
copy=m.bounded_clone(value);assert copy==value and copy is not value and copy['list'] is not value['list'];cases.append('bounded_exact_reply_copy')
for label,value in (('unsupported_custom_object',object()),('nonfinite',float('nan')),('oversized_string','x'*(256*1024)),('cyclic_list',None),('many_large_ints',[(1<<4095)-1]*220),('JSON_string_escape','\0'*(45*1024))):
 if label=='cyclic_list':value=[];value.append(value)
 try:m.bounded_clone(value)
 except ValueError as exc:assert str(exc)=='resource_heartbeat_r1:RENEWAL_PAYLOAD_BOUND';cases.append(label)
 else:raise AssertionError(label)
old=(ROOT/'integration/heartbeat.original.py.source.txt').read_text();new=(ROOT/'integration/heartbeat.forward.py.source.txt').read_text()
restore=new.replace('        from qf_typed_resource_heartbeat_r1 import projection, note_renewal\n        payload["deterministic_resources"] = projection(self)\n','').replace('note_renewal(self, io, resp, payload)','io.note_original_lease_renewal(resp, payload)').replace('note_renewal(self, io, fallback_reply, payload)','io.note_original_lease_renewal(fallback_reply, payload)')
assert restore==old;cases.append('exact_three_heartbeat_callsite_delta_other_bytes_retained')
tree=ast.parse(p.read_bytes());code=p.read_text();compile(tree,str(p),'exec',dont_inherit=True)
projection=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='projection')
assert not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='join' for n in ast.walk(projection));cases.append('heartbeat_never_joins_producer')
assert 'lock.acquire(blocking=False)' in code and 'lock=worker._research_d_state_lock' in code and 'MAX_READ_SECONDS=85' in code;cases.append('original_85s_read_preserved_nonblocking_lock_handoff')
assert 'producer().produce(worker)' in code and "qf_typed_migration_r2.resources" in code and 'b6da0d25' in code;cases.append('exact_original_producer_no_measured_dict_input')
assert "max8" in code and 'MAX_QUEUE=8' in code and 'RENEWAL_QUEUE_BOUND' in code;cases.append('bounded_renewal_queue_overflow_not_success')
assert 'scope' not in [a.arg for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='projection' for a in n.args.args];cases.append('no_new_scope_or_grant_input')
result=dict(schema='resource_heartbeat_source_plain_author_r1',tests=len(cases),cases=cases,thread_started=False,worker_constructed=False,producer_executed=False,CP=False,API=False,grant=False,RuleR2_replayed=False)
(ROOT/'AUTHOR_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
