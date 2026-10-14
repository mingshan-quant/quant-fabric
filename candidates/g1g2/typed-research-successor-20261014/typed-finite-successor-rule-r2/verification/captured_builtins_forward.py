"""Affected loaded qualifier checks only, no grant/advance/native execution."""
import builtins,hashlib,json,sys,types
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
import qf_finite_successor_rule_r1 as rule
cases=[];raw=(HERE/'runtime/qf_finite_successor_rule_r1.py').read_bytes();path=HERE/'runtime/qf_finite_successor_rule_r1.py'
def reject(name,fn):
 try:fn()
 except ValueError as error:cases.append(dict(name=name,predicate=str(error)))
 else:raise AssertionError(name)
rule.qualify_self(raw,path);cases.append(dict(name='real_source_qualified',predicate='PASS'))
advance=rule.advance;namespace=vars(rule);prior=namespace['__builtins__'];fake=dict(vars(builtins));fake['sum']=lambda *a:0
try:
 namespace['__builtins__']=fake
 forged=types.FunctionType(advance.__code__,namespace,advance.__name__,advance.__defaults__,advance.__closure__)
 forged.__kwdefaults__=advance.__kwdefaults__
finally:namespace['__builtins__']=prior
assert forged.__builtins__ is fake and forged.__globals__ is namespace and forged.__code__ is advance.__code__
try:
 rule.advance=forged
 reject('same_code_same_globals_captured_fake_sum_refused',lambda:rule.qualify_self(raw,path))
finally:rule.advance=advance
namespace['sum']=lambda *a:0
try:reject('module_sum_shadow_refused',lambda:rule.qualify_self(raw,path))
finally:del namespace['sum']
need=rule.need
try:
 rule.need=lambda *a:None
 reject('loaded_guard_shadow_cannot_certify_itself',lambda:rule.qualify_self(raw,path))
finally:rule.need=need
namespace['len']=lambda *a:0
try:reject('nested_or_other_guard_builtin_shadow_refused',lambda:rule.qualify_self(raw,path))
finally:del namespace['len']
rule.qualify_self(raw,path);cases.append(dict(name='restored_actual_source_requalified',predicate='PASS'))
value=dict(schema='successor_rule_captured_builtins_forward_author_v2',tests=len(cases),cases=cases,
 actual_function_captured_pointer_checked=True,module_only_builtins_check=False,old_r1_NO_GO_preserved=True,
 full_advance_invoked=False,signature=False,grant=False,resource=False,native=False,production=False,Provider=False)
(HERE/'AUTHOR_CAPTURED_BUILTINS_FORWARD.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value))
