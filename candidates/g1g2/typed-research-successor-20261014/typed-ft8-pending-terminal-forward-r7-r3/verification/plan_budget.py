"""Finite source arithmetic and counters within the original signed128MiB cap.
No physical/native allocator guarantee or live grant is inferred from a plan.
"""
import ast,hashlib,json,sys,types
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).absolute().parent;ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'runtime'))
from qf_typed_migration_r2 import contract,parent_effects
from qf_typed_engine_r1.source import need
task={'task_id':'SYNTHETIC_ONLY','params':{'freqtrade_version':'2026.8'}}
io=types.SimpleNamespace(scope_hash='a'*64,scope={'persistent_roots':[r'D:\quant-fabric']},_task=task)
worker=types.SimpleNamespace(_research_d_io=io)
plan=contract.parent_plan(task,io.scope_hash,'FT2026.8_ORIGINAL_RESTRICTED_GRAPH')
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def refuses(name,fn):
 try:fn()
 except ValueError:passed(name)
 else:raise AssertionError(name+'_unexpected_allow')
assert plan['reservation_bytes']==96*1024**2 and plan['payload_limit_bytes']==64*1024**2
assert plan['safety_margin_bytes']==32*1024**2 and plan['max_created_files']==6
assert contract.MAX_REQUEST_GROWTH==128*1024**2
passed('source_plan96_payload64_margin32_and_original128_ceiling')
def literals(path):
 out={}
 def value(n):
  if isinstance(n,ast.Constant):return n.value
  if isinstance(n,ast.Name):return out[n.id]
  if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Mult)):
   a,b=value(n.left),value(n.right);return a+b if isinstance(n.op,ast.Add) else a*b
  raise ValueError('not_supported_finite_literal')
 for n in ast.parse(path.read_bytes()).body:
  if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
   try:out[n.targets[0].id]=value(n.value)
   except (ValueError,KeyError):pass
 return out
wire_path=ROOT/'frozen/bootstrap451/candidate/runtime/qf_d_export_pipe_protocol_audit.py'
assert hashlib.sha256(wire_path.read_bytes()).hexdigest()=='5d212187f8ebcf246d42bba677ed4021ad87562a13134abc5266b35c39a1c1ab'
wire=literals(wire_path)
prep=literals(HERE.parent/'upstream/ft8_qf_d_ft2026_8_parent_preparation_cached.py')
upper=3*wire['MAX_PAYLOAD']+wire['MAX_AUDIT']+2*prep['MAX_EXPORT']
metadata=plan['max_metadata_records']*plan['max_metadata_record_bytes']
assert upper+metadata<=plan['payload_limit_bytes']
passed('fixed_original_export_preparation_limits_plus44_initial_metadata_fit_payload')
unit=4096;extra=12*((512*1024+8192+unit-1)//unit)*unit+16*unit
assert extra==6455296 and plan['reservation_bytes']+extra==107118592
assert plan['reservation_bytes']+extra<=contract.MAX_REQUEST_GROWTH
passed('actual_original_day_formula_4KiB_fits128_signed_cap')
counter=parent_effects.ParentEffects(worker,io,task,plan)
for n in range(6):counter.occupy('file',Path(r'D:\quant-fabric')/str(n),1)
refuses('seventh_data_name_refused_before_effect',lambda:counter.occupy('file',Path(r'D:\quant-fabric\seven'),1))
counter=parent_effects.ParentEffects(worker,io,task,plan)
for n in range(contract.MAX_METADATA_RECORDS):counter.occupy('metadata',Path(r'D:\quant-fabric\CP'),512*1024)
refuses('metadata45_initial_refused_before_effect',lambda:counter.occupy('metadata',Path(r'D:\quant-fabric\CP'),1))
counter=parent_effects.ParentEffects(worker,io,task,plan)
counter.occupy('file',Path(r'D:\quant-fabric\a'),64*1024**2)
refuses('aggregate_payload_above64MiB_refused_before_effect',lambda:counter.occupy('file',Path(r'D:\quant-fabric\b'),1))
refuses('failed_counter_is_not_refunded_or_reused',lambda:counter.occupy('file',Path(r'D:\quant-fabric\c'),0))
# Actual hook control-flow with explicit loaded/native/window boundary doubles.
base=types.ModuleType('qf_research_d_io');base.ResearchDIO=type('ResearchDIO',(),{})
live=types.ModuleType('qf_research_d_live');live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=type('LocalStorageOwner',(),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(owner.LocalStorageOwner,),{});live.LocalStorageOwner=owner.LocalStorageOwner
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
from qf_typed_migration_r2 import ft8_private as graph,finite_execution as f,loaded
window=object.__new__(f.Window);window.io=io;window.closed=False;window.plan=plan
io._typed_window=window;calls=[]
window.occupy=lambda kind,path,size:calls.append(('PRECOUNT',size))
window.budget_check=lambda:True;window.check=lambda:True
loaded.instance=lambda value,*args:value
key=('SYNTHETIC_NATIVE_BOUNDARY','writer')
def original(*args):calls.append(('NATIVE_BOUNDARY_DOUBLE',len(args[2])));return 4096
namespace=dict(vars(graph));namespace.update(_counted_original=original,_counted_key=key)
wrapper=types.FunctionType(graph._counted_native_write.__code__,namespace,'writer')
graph._ACCOUNTED[key]=(original,wrapper)
terminal=types.SimpleNamespace(io=io)
assert wrapper(None,Path(r'D:\quant-fabric\a'),b'x',4096,terminal)==4096
assert calls==[('PRECOUNT',4096),('NATIVE_BOUNDARY_DOUBLE',1)]
passed('hook_precounts_native_preallocation_ceiling_not_only_encoded_payload')
before=len(calls)
refuses('hook_native_allocation_above64MiB_refused_before_effect',lambda:wrapper(
 None,Path(r'D:\quant-fabric\b'),b'x',64*1024**2+1,terminal))
assert len(calls)==before
print(json.dumps(dict(schema='typed_FT8_128MiB_source_plan_author_r2',tests=len(cases),cases=cases,
    original_payload_max_bytes=upper,metadata_payload_max_bytes=metadata,
    aggregate_source_payload_max_bytes=upper+metadata,
    positive_plan_bytes=plan['reservation_bytes'],extra_day_overhead_4KiB_bytes=extra,
    universal_physical_allocator_bound=False,actual_FS_geometry=False,
    hook_loaded_window_native_boundaries_doubled=True,
    post_overshoot_remains_failure=True,old_charge_released=False,native=False,Provider=False,grant=False),indent=2))
