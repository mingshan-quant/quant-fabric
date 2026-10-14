"""Two source stage matcher deltas only. No full closure or native invocation."""
import ast
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.dont_write_bytecode=True
BASE=Path('/workspace/typed-research-successor-20261014')
NEW=BASE/'operational-diagnostic-r1'
sys.path.insert(0,str(NEW/'runtime'))
import qf_d_operational_diagnostic_v1 as d
raw=(NEW/'runtime/qf_d_operational_diagnostic_v1.py').read_bytes()
assert len(raw)==5705 and hashlib.sha256(raw).hexdigest()=='4d845829be76e2754906daf7bce81241e94384e5d9276f07245c06f339c5956c'
old=raw.decode().replace("        ('actual_unbound_original_config_required', 'CONFIG_SNAPSHOT'),\n",'').replace("if top else 'CUSTODY'","if top else 'CLEANUP'")
assert len(old.encode())==5633 and hashlib.sha256(old.encode()).hexdigest()=='ab477e41b87f49c2be91bbc8b8bf485bd8b2e240013e8c500c892984d6d61c75'
cases=[{'case':'EXACT_TWO_MAPPING_CHANGES_REVERSE_TO_PRIOR_DIAGNOSTIC_IDENTITY','status':'PASS'}]
old_f={n.name:ast.dump(n,include_attributes=False) for n in ast.parse(old).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
new_f={n.name:ast.dump(n,include_attributes=False) for n in ast.parse(raw).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
assert all(new_f[n]==v for n,v in old_f.items() if n not in ('stage_for','instrument'))
cases.append({'case':'RECORDER_FIRST_PROOF_EFFECT_AND_RESULT_BODIES_UNCHANGED','status':'PASS'})
positive=(BASE/'frozen/runtime277/candidate/runtime/d_finite_existing_slots_r1/qf_d_finite_positive_operational_bootstrap_v6.py').read_bytes()
guard=next(n for n in ast.walk(ast.parse(positive)) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
    and any(isinstance(a,ast.Constant) and a.value=='actual_unbound_original_config_required' for a in n.value.args))
assert d.stage_for(guard)=='CONFIG_SNAPSHOT'
cases.append({'case':'ACTUAL_ORIGINAL_UNBOUND_GUARD_IS_CONFIG_SNAPSHOT','status':'PASS'})

@contextmanager
def outer():yield None
class Lock:
    def __init__(self,entry=None,exit=None):self.entry=entry;self.exit=exit
    def __enter__(self):
        if self.entry is not None:raise self.entry
        return self
    def __exit__(self,*a):
        if self.exit is not None:raise self.exit
def compiled(text,namespace,recorder):
    node=ast.parse(text).body[0];namespace=dict(namespace,_diagnostic_recorder=recorder)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[d.instrument(node)],type_ignores=[])),'two_mapping_inert_delta','exec'),namespace)
    return namespace['entry']
for phase in ('ENTER','EXIT'):
    error=OSError('INERT_LOCK_'+phase);recorder=d.Recorder()
    lock=Lock(entry=error if phase=='ENTER' else None,exit=error if phase=='EXIT' else None)
    fn=compiled('def entry():\n    with outer():\n        with worker._research_d_state_lock:\n            pass\n    return None\n',
        {'outer':outer,'worker':SimpleNamespace(_research_d_state_lock=lock)},recorder)
    try:fn()
    except OSError as observed:assert observed is error
    else:raise AssertionError('lock failure accepted')
    assert recorder.first is error and d.valid(error).stage=='CUSTODY'
    cases.append({'case':'NESTED_WORKER_LOCK_'+phase+'_IS_CUSTODY_NOT_CLEANUP','status':'PASS'})
primary=ValueError('INERT_PRIMARY');cleanup=OSError('INERT_LOCK_EXIT');recorder=d.Recorder()
def package():raise primary
fn=compiled('def entry():\n    with outer():\n        with worker._research_d_state_lock:\n            stage.package()\n    return None\n',
    {'outer':outer,'worker':SimpleNamespace(_research_d_state_lock=Lock(exit=cleanup)),'stage':SimpleNamespace(package=package)},recorder)
try:fn()
except OSError:pass
assert recorder.first is primary and d.valid(primary).stage=='PACKAGE' and d.valid(cleanup).stage=='CUSTODY'
cases.append({'case':'BODY_FIRST_STAGE_SURVIVES_LOCK_EXIT_CLASSIFICATION','status':'PASS'})
terminal=ValueError('INERT_TERMINAL');recorder=d.Recorder()
def pins():raise terminal
fn=compiled('def entry():\n    with outer():\n        pass\n    phase.pins()\n    return None\n',{'outer':outer,'phase':SimpleNamespace(pins=pins)},recorder)
try:fn()
except ValueError:pass
assert d.valid(terminal).stage=='TERMINAL'
cases.append({'case':'PRIOR_POST_CUSTODY_TERMINAL_CORRECTION_RETAINED','status':'PASS'})
print(json.dumps({'schema':'independent_operational_diagnostic_two_stage_delta_r2','cases':cases,
    'full_graph_reexecuted':False,'native_effect_executed':False,'production_changed':False},indent=2))
