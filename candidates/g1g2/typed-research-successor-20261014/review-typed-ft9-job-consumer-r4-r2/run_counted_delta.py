"""Forward qualifier AST/immutable-data only. No wrapper or Job execution."""
import ast,hashlib,json,sys,types
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
sys.dont_write_bytecode=True
B=Path('/workspace/typed-research-successor-20261014');C=B/'typed-ft9-job-consumer-r4-r2';OLD=B/'typed-ft9-job-consumer-r4';OUT=B/'review-typed-ft9-job-consumer-r4-r2';OUT.mkdir(exist_ok=True)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def save(n,v):(OUT/n).write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def identity():
 raw=(C/'MANIFEST.json').read_bytes();assert sha(raw)=='040183572cecf654ad5c49ac1ab6d0206896ac1ab960d3b0a5cf2428df8de5c6'
 m=json.loads(raw);assert len(m['files'])==20 and sum(x['bytes'] for x in m['files'])==146667
 for r in m['files']:
  data=(C/r['path']).read_bytes();assert len(data)==r['bytes'] and sha(data)==r['sha256'];assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==r['gitblob']
 return m
manifest=identity();oldraw=(OLD/'runtime/qf_ft9_verifier_job_r4.py').read_bytes();newraw=(C/'runtime/qf_ft9_verifier_job_r4.py').read_bytes()
assert sha(oldraw)=='c1c3887965d983b325d0eb66bcf2869afd561555ed231d1a4ccda61f129dc2c5'
assert sha(newraw)=='afd9ab93a8a7be9375171df77388888d230ad6a8400c01de6c0483afb5d214ec'
old=ast.parse(oldraw);new=ast.parse(newraw)
olddefs={n.name:n for n in old.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))};newdefs={n.name:n for n in new.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
changed=[n for n in olddefs if ast.dump(olddefs[n],include_attributes=False)!=ast.dump(newdefs[n],include_attributes=False)]
assert changed==['modules','commit_marker'];assert set(newdefs)-set(olddefs)=={'counted_writers'}
oldmodules=olddefs['modules']
for n in oldmodules.body:
 if isinstance(n,ast.ImportFrom) and n.module=='qf_typed_engine_r1.source':n.names=[x for x in n.names if x.name!='checked_class']
assert ast.dump(oldmodules,include_attributes=False)==ast.dump(newdefs['modules'],include_attributes=False)
for r in json.loads((OLD/'MANIFEST.json').read_bytes())['files']:
 if r['path'].startswith('runtime/') and r['path']!='runtime/qf_ft9_verifier_job_r4.py':assert (OLD/r['path']).read_bytes()==(C/r['path']).read_bytes()
assert (C/'evidence/pre-repair-r1/MANIFEST.json').read_bytes()==(OLD/'MANIFEST.json').read_bytes()
assert (C/'evidence/pre-repair-r1/ORIGINAL_JOB_R4.py.source.txt').read_bytes()==oldraw
helper=newdefs['counted_writers'];guards=[n.value.args[0] for n in ast.walk(helper) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='need']
texts=[ast.unparse(n) for n in guards]
first=next(g for g,t in zip(guards,texts) if 'expected is not None' in t)
expr=ast.Expression(first);ast.fix_missing_locations(expr);cp=SimpleNamespace();cases=[]
for label,expected in [('missing',None),('False',False),('zero',0),('foreign_plain_object',object())]:
 result=eval(compile(expr,'fixed_counted_guard_data','eval'),{'expected':expected,'types':types,'cp':cp,'name':'commit'})
 assert result is False;cases.append({'case':label+'_not_counted_wrapper','status':'REFUSED_BY_EXACT_GUARD'})
required=['type(window.writer_hooks) is dict','type(window.original_writers) is dict','type(original) is types.MethodType','original.__self__ is cp','original.__func__ is original_fn','original_fn.__builtins__ is vars(builtins)','fn.__globals__ is vars(finite)','fn.__builtins__ is vars(builtins)',"nested(code, 'Window', 'bind_CP_writers', 'counted_' + name)",'fn.__defaults__ is None','fn.__kwdefaults__ is None','fn.__closure__ is not None',"set(cells) == {'cp', 'window', name}","cells['cp'] is cp","cells['window'] is window",'cells[name] is original']
joined='\n'.join(texts)
for text in required:assert text in joined,text
cases.append({'case':'source_qualifier_all_required_bindings_present','status':'PASS_STATIC'})
dependency=B/'typed-current-eligible-p-r8-r3/runtime/qf_typed_migration_r2/finite_execution.py';raw=dependency.read_bytes()
assert sha(raw)=='b84a6d6617dc979e47a071dd0ac3954b05d369d0f853864fbe40465550561c4c'
code=compile(raw,str(dependency),'exec',dont_inherit=True)
def nested(c,name):return next(x for x in c.co_consts if isinstance(x,types.CodeType) and x.co_name==name)
bind=nested(nested(code,'Window'),'bind_CP_writers')
for name,wanted in [('counted_commit',('commit','cp','window')),('counted_immutable',('cp','immutable','window'))]:
 assert nested(bind,name).co_freevars==wanted
cases.append({'case':'actual_Window_nested_wrapper_freevars_compile_only','status':'PASS_STATIC'})
commit=newdefs['commit_marker'];calls=[n for n in commit.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='counted_writers']
assert len(calls)==2 and calls[0].lineno<next(n for n in commit.body if isinstance(n,ast.With)).lineno<calls[1].lineno
cases.append({'case':'qualifier_before_and_after_original_CP_transaction','status':'PASS_STATIC'})
assert all(isinstance(n.value,ast.Call) and ast.unparse(n.value)=='counted_writers(prepared)' for n in calls)
cases.append({'case':'old_actual_Job_run_Prepared_command_pipe_lifecycle_AST_unchanged','status':'PASS_STATIC'})
identity();assert not list(C.rglob('__pycache__'))
save('STATIC_DATA_DELTA_RESULTS.json',dict(schema='FT9_counted_writer_forward_static_data_review_r2',status='PASS',actual_utc=datetime.now(timezone.utc).isoformat(),tests=len(cases),cases=cases,source_changed_functions=changed,source_new_functions=['counted_writers'],all_runtime_other_bytes_reused=True,old_evidence_exact=True,functions_qualified_or_replaced_dynamically=False,wrapper_body_executed=False,Job_created=False,CP_write=False,vendor_or_application=False,manifest_sha256=sha((C/'MANIFEST.json').read_bytes())))
print(json.dumps({'status':'PASS','tests':len(cases)}))
