import ast,builtins,hashlib,json,sys,types
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).resolve().parent;B=O.parent;C=B/'typed-finite-successor-rule-r2';sys.path.insert(0,str(C/'runtime'))
import qf_finite_successor_rule_r1 as rule
M='c4da0a5ed389ba0b39d563391597074d108dee6d1b2f8bcd5d61a690b2e80974'
def verify():
 raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==M
 m=json.loads(raw);rows=m['members'] if isinstance(m.get('members'),list) else m['files']
 for r in rows:
  z=(C/r['path']).read_bytes();assert len(z)==r['bytes'] and hashlib.sha256(z).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(z)).encode()+b'\0'+z).hexdigest()==r['git_blob_sha1']
 assert len(rows)==97 and sum(r['bytes'] for r in rows)==1461774
 return dict(manifest_sha256=M,files=97,bytes=1461774,all_size_sha_gitblob_match=True)
before=verify();raw=(C/'runtime/qf_finite_successor_rule_r1.py').read_bytes();path=C/'runtime/qf_finite_successor_rule_r1.py';cases=[];events=[]
def passed(n):cases.append(dict(name=n,status='PASS'))
def reject(n,fn):
 try:fn()
 except ValueError as e:
  assert str(e).startswith('finite_successor_rule:');passed(n)
 else:raise AssertionError(n)
rule.qualify_self(raw,path);passed('actual_rule_namespace_and_functions_qualify')
for name in ('advance','qualify_self','qualify_globals','need'):
 exact=getattr(rule,name);previous=rule.__builtins__;fake=dict(vars(builtins));fake['sum']=lambda *a:events.append('FOREIGN_SUM') or 0
 rule.__builtins__=fake
 forged=types.FunctionType(exact.__code__,vars(rule),exact.__name__,exact.__defaults__,exact.__closure__);forged.__kwdefaults__=exact.__kwdefaults__
 rule.__builtins__=previous;setattr(rule,name,forged)
 try:reject('captured_builtin_'+name+'_refused_before_foreign_callback',lambda:rule.qualify_self(raw,path))
 finally:setattr(rule,name,exact)
assert not events
for name in ('sum','len','set'):
 assert name not in vars(rule);vars(rule)[name]=lambda *a:events.append('FOREIGN_BUILTIN') or 0
 try:reject('declared_algorithm_'+name+'_module_shadow_rejected',lambda:rule.qualify_self(raw,path))
 finally:del vars(rule)[name]
exact=rule.need;rule.need=lambda *a:events.append('UNQUALIFIED_GUARD')
try:reject('fresh_source_guard_rejects_loaded_guard_replacement',lambda:rule.qualify_self(raw,path))
finally:rule.need=exact
exact=rule.qualify_globals;rule.qualify_globals=lambda *a:events.append('UNQUALIFIED_CHECKER')
try:reject('fresh_source_checker_rejects_loaded_checker_replacement',lambda:rule.qualify_self(raw,path))
finally:rule.qualify_globals=exact
assert not events;passed('no_foreign_guard_checker_or_builtin_dispatched')
rule.qualify_stdlib_module((C/'runtime/qf_successor_stdlib_r1.py').read_bytes(),C/'runtime/qf_successor_stdlib_r1.py');passed('actual_stdlib_qualifier_real_bindings_preserved')
stdlib=rule.stdlib_binding;name='contextmanager_source';exact=getattr(stdlib,name);previous=stdlib.__builtins__;stdlib.__builtins__=dict(vars(builtins))
forged=types.FunctionType(exact.__code__,vars(stdlib),exact.__name__,exact.__defaults__,exact.__closure__);forged.__kwdefaults__=exact.__kwdefaults__;stdlib.__builtins__=previous;setattr(stdlib,name,forged)
try:reject('stdlib_qualifier_same_code_captured_pointer_refused',lambda:rule.qualify_stdlib_module((C/'runtime/qf_successor_stdlib_r1.py').read_bytes(),C/'runtime/qf_successor_stdlib_r1.py'))
finally:setattr(stdlib,name,exact)
old=B/'typed-finite-successor-rule-r1'
def funcs(p):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(p.read_bytes()).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
a=funcs(old/'runtime/qf_finite_successor_rule_r1.py');z=funcs(path)
changed=sorted(k for k in a.keys()|z.keys() if a.get(k)!=z.get(k));assert changed==['qualify_globals','qualify_issuer','qualify_self','qualify_stdlib_module'];passed('all_algorithms_windows_caps_effect_order_AST_unchanged')
assert (old/'runtime/research_deterministic_grant.py').read_bytes()==(C/'runtime/research_deterministic_grant.py').read_bytes();passed('six_issuer_branches_and_39_original_methods_exact_R1_reuse')
rule.qualify_self(raw,path);passed('final_real_loaded_source_qualified_after_restoration')
after=verify();assert before==after
(O/'INDEPENDENT_RESULTS.json').write_text(json.dumps(dict(schema='independent_rule_captured_builtin_forward_r2',actual_utc=datetime.now(timezone.utc).isoformat(),status='PASS',tests=len(cases),cases=cases,events=events,changed_AST_functions=changed,full_advance_invoked=False,actual_authority=False,native=False,issue_called=False,register_called=False,production=False),indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(before=before,after=after),indent=2)+'\n')
print(json.dumps(dict(status='PASS',tests=len(cases))))
