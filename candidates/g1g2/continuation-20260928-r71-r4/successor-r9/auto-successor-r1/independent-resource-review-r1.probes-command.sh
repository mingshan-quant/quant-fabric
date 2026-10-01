/usr/bin/python3 -B - <<'PY'
import ast,hashlib,json
from pathlib import Path
from types import SimpleNamespace
base=Path('.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/resource-revision-r1')
data=(base/'native_resource_extension.py').read_bytes();sha=hashlib.sha256(data).hexdigest();assert sha=='78af6e57b0ae74573e1c38f3524802c0352b8524622c21b5ba06304caa3315d8'
t=ast.parse(data);run=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=='run')
root=Path('/virtual');files={}
def put(p,v):files[str(p)]=v if isinstance(v,bytes) else json.dumps(v).encode()
def checked(p,pin=None):
    b=files[str(p)]
    if pin is not None and hashlib.sha256(b).hexdigest()!=pin:raise ValueError('input_identity')
    return b
def reference(p):return {'path':str(p.relative_to(root)),'sha256':hashlib.sha256(checked(p)).hexdigest()}
runtime=next(n for n in run.body if isinstance(n,ast.If) and "phase == 'runtime'" in ast.unparse(n.test))
start=next(i for i,n in enumerate(runtime.body) if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='envelope' for x in n.targets))
stop=next(i for i,n in enumerate(runtime.body) if isinstance(n,ast.Expr) and 'research_settlement_receiver.json' in ast.unparse(n))
block=compile(ast.Module(body=runtime.body[start:stop],type_ignores=[]),'actual_envelope_resolution','exec')
env=root/'acceptance.json';sig=root/'signature.json';identity='a'*64
put(sig,{'delivery_identity':identity});put(env,{'schema_version':'research_supply_migration_acceptance_v1','signature':reference(sig),'registry_readback':{}})
for label in ('p0','p1','p2'):put(root/'15_hub_acceptance/review_snapshots'/f'{identity}.{label}.json',{})
ns={'ROOT':root,'json':json,'checked':checked,'accepted':reference(env),'phase_pins':[]}
exec(block,ns)
assert str(env) in ns['protected'] and str(sig) in ns['protected'] and len(ns['protected'])==5 and ns['identity']==identity
print('PASS exact runtime code follows envelope signature pin and protects envelope, actual signature, and three snapshots')
saved=checked(sig);put(sig,b'MUTATED')
try:exec(block,{'ROOT':root,'json':json,'checked':checked,'accepted':reference(env),'phase_pins':[]})
except ValueError as e:assert str(e)=='input_identity';print('PASS mutated signature rejected by checked envelope reference')
else:raise AssertionError('mutated signature accepted')
put(sig,saved)
config=root/'09_configs/research_settlement_receiver.json';put(config,b'BEFORE');phase_pins=[reference(config)]
cas=next(n for n in ast.walk(run) if isinstance(n,ast.FunctionDef) and n.name=='phase_cas')
ns={'ROOT':root,'checked':checked,'phase_pins':phase_pins};exec(compile(ast.Module(body=[cas],type_ignores=[]),'actual_phase_cas','exec'),ns)
state_with=next(n for n in ast.walk(run) if isinstance(n,ast.With) and "STATE / '.lock'" in ast.unparse(n.items[0].context_expr))
class ChangedAtLock:
    def __enter__(self):put(config,b'CHANGED');return self
    def __exit__(self,*a):return False
side_effects=[]
runner=SimpleNamespace(R=SimpleNamespace(locked=lambda p:ChangedAtLock(),freeze=lambda *a:side_effects.append('freeze')))
ns.update(runner=runner,STATE=root/'state')
try:exec(compile(ast.Module(body=[state_with],type_ignores=[]),'actual_STATE_lock_block','exec'),ns)
except ValueError as e:assert str(e)=='input_identity' and not side_effects;print('PASS actual STATE-lock block rejects config changed at acquisition before freeze/reservation/native')
else:raise AssertionError('CAS change accepted')
print('3 focused envelope/CAS cases passed; original P1s cleared within this scope')
print('ADAPTER_SHA256',sha)
print('No filesystem writes, native/model/subprocess/network calls, SSH, signing, or deployment')
PY
