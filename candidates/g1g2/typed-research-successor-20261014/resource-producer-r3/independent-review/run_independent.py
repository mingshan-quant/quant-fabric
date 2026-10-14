"""R3 independent delta review: offline source/functions only."""
import ast, contextlib, copy, hashlib, io, json, runpy, sys, types
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).absolute().parent.parent
C=ROOT/'typed-engine-migration-r2/resource-producer-r3'
OUT=Path(__file__).absolute().parent
cases=[]
def ok(name):cases.append(dict(name=name,status='PASS'))
def refuses(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError):ok(name)
 else:raise AssertionError(name)
with contextlib.redirect_stdout(io.StringIO()):e=runpy.run_path(str(C/'verification/run.py'))
project=e['projection'];grant=e['grant_resources'];at=e['at'];worker=e['worker'];now=e['now']
charge=copy.deepcopy(e['charge']);charge['owned_day_reserved_bytes']=1_999_998_000
wire=project(d=charge)
assert wire['d_project_net_growth_bytes']==1000 and wire['d_retained_growth_reservation_bytes']==1_999_998_000
ok('R2_exact_1999998000_charge_preserved_separately')
node=e['node_value'];node['deterministic_resources']=wire
limits=dict(ram_peak_bytes=1,temporary_peak_bytes=2000,max_output_bytes_per_execution=2000,max_project_bytes_per_business_day=2_000_000_000)
fresh=e['new_consumer']
refuses('R2_exact_counterexample_new_issuer_refuses',lambda:fresh(None,limits,'local-01','generation',now,{}))
charge['owned_day_reserved_bytes']=1_999_997_000;wire=project(d=charge);node['deterministic_resources']=wire
assert fresh(None,limits,'local-01','generation',now,{}) is not None;ok('precise_day_cap_equality_allowed')
charge['owned_day_reserved_bytes']+=1;wire=project(d=charge);node['deterministic_resources']=wire
refuses('day_cap_one_byte_over_refused',lambda:fresh(None,limits,'local-01','generation',now,{}))
for field,value in [('d_retained_growth_reservation_bytes',None),('d_retained_growth_reservation_bytes',False),('d_retained_growth_reservation_bytes',-1),('schema_version','worker_deterministic_resource_partial_v2')]:
 n=copy.deepcopy(wire);n[field]=value;node['deterministic_resources']=n
 refuses('wire_'+field+'_'+str(value),lambda:fresh(None,limits,'local-01','generation',now,{}))
c=copy.deepcopy(e['canonical']);c['original_checkpoint_inventory']['checkpoint_growth_reservation_bytes']=20
c['canonical_unmatched_requested_growth_bytes']=30;q=copy.deepcopy(e['queues']);q['noncanonical_pending_growth_bytes']=40
d=copy.deepcopy(e['charge']);d['owned_day_reserved_bytes']=10
w=project(c=c,q=q,d=d);assert w['d_retained_growth_reservation_bytes']==100 and w['d_project_net_growth_bytes']==1000
ok('all_four_retained_components_counted_without_net_relabelling')
for field,value in [('checkpoint_growth_reservation_bytes',-1),('checkpoint_peak_reservation_bytes',-1),('checkpoint_growth_reservation_bytes',False)]:
 c=copy.deepcopy(e['canonical']);c['original_checkpoint_inventory'][field]=value
 refuses('CP_'+field+'_'+str(value),lambda c=c:project(c=c))
d=copy.deepcopy(e['charge']);d['owned_day_reserved_bytes']=-1;refuses('negative_day_charge_refused',lambda:project(d=d))
# Peak adds existing and requested; individually-small peaks must not conceal their sum.
w=project();w['temporary_peak_bytes']=6*1024**3;w['d_free_bytes']=20*1024**3
node['deterministic_resources']=w; peak_limits={**limits,'temporary_peak_bytes':6*1024**3}
refuses('peak_additive_12GiB_requires_24GiB_free',lambda:fresh(None,peak_limits,'local-01','generation',now,{}))
w['d_free_bytes']=24*1024**3;assert fresh(None,peak_limits,'local-01','generation',now,{}) is not None
ok('additive_peak_exact_free_equality')
# The assembled artifact is exact, and outside fresh_resource raw bytes are unchanged.
orig=(C/'upstream/research_deterministic_grant_original.py').read_bytes();fwd=grant.assemble()
assert fwd==(C/'upstream/research_deterministic_grant_forward_v3.py').read_bytes();ok('forward_artifact_equals_mechanical_assembly')
def span(raw):
 t=ast.parse(raw);n=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=='fresh_resource');lines=raw.splitlines(keepends=True)
 return b''.join(lines[:n.lineno-1]),b''.join(lines[n.end_lineno:])
assert span(orig)==span(fwd);ok('all_issuer_bytes_outside_fresh_resource_unchanged')
# Original canonical v1 join preserved, no v4 relabel or old terminal refund.
port=e['canonical_port'];m=e['original_canonical'];sys.modules['qf_d_canonical_inventory']=m
reply=copy.deepcopy(e['v1_reply']);state=copy.deepcopy(e['state']);dio=e['io']
def joined(r=reply,s=state):return port.join(r,worker,dio,s,{},at=at)
req=dict(task_id='retained',input_sha256='1'*64,persistent_growth_bound_bytes=500,peak_bound_bytes=1000)
row=dict(task_id='retained',D_input_sha256='1'*64,params_sha256='2'*64,D_storage_request=req,
 claim_id='claim',worker_generation='generation',claimed_by='local-01',canonical_terminal=False,
 local_started_or_UNKNOWN_released=False,status='running',task_type='freqtrade_min_backtest')
state['reservations']={'retained':dict(request=req,claim_id='claim',generation='generation',status='RESERVED')};reply['rows']=[row]
j=joined();assert j['exact_local_overlap_task_ids']==['retained'];ok('actual_v1_exact_claim_bounds_overlap')
r=copy.deepcopy(reply);r['rows'][0]['claim_id']='other';j=joined(r);assert j['canonical_unmatched_requested_growth_bytes']==500;ok('v1_unmatched_claim_retains_growth')
r=copy.deepcopy(reply);r['rows'][0].update(claim_id='other',canonical_terminal=True);j=joined(r)
assert j['canonical_unmatched_requested_growth_bytes'] is None;ok('v1_retained_terminal_unknown_never_zero')
r=copy.deepcopy(reply);r['rows'][0]['D_input_sha256']=None;refuses('v1_legacy_identity_refuses_no_fabrication',lambda:joined(r))
r=copy.deepcopy(reply);r['rows']=[];refuses('v1_missing_requested_history_refuses',lambda:joined(r))
r=copy.deepcopy(reply);r['worker_generation']='foreign';refuses('v1_foreign_generation_refuses',lambda:joined(r))
# Loaded graph is the author's exact full-module CodeType construction; independently
# mutate additional inheritance, function default and consumer dependencies.
ns=e['native_source'];created=e['created'];saved={k:sys.modules.get(k) for k in created};sys.modules.update(created)
nn=e['nn'];nb=e['nb'];nr=e['nr'];nc=e['nc'];np=e['np'];na=e['na']
ns.qualify();ok('source_defined_graph_qualified_without_native_constructor')
old=nn.Native;constructor_calls=[]
class Fake:
 def __init__(self):constructor_calls.append(True)
 def head(self):return 0
nn.Native=Fake
p=e['stock'].load();parent=object.__new__(p.ParentNative);parent.module=nn;parent.deadline=e['time'].monotonic()+2
refuses('R2_exact_ParentNative_replacement_refuses',lambda:parent.call('head'))
assert not constructor_calls;ok('substituted_native_never_constructed');nn.Native=old
for cls,name in ((nb.Native,'changes'),(nb.Native,'verify_roots'),(e['ns'].WindowsHandles,'open_child')):
 old=getattr(cls,name);setattr(cls,name,lambda *a,**k:None);refuses('loaded_'+name+'_replacement',ns.qualify);setattr(cls,name,old)
nn.Native.head=lambda *a:None;refuses('subclass_shadow_inherited_head_refuses',ns.qualify);del nn.Native.head
for m,key,value in ((nb,'WindowsHandles',type('Other',(),{})),(nr,'paged',types.SimpleNamespace()),(nc,'v2',types.SimpleNamespace()),(na,'MAX_OBJECTS',1)):
 old=getattr(m,key);setattr(m,key,value);refuses('dependency_'+key+'_replacement',ns.qualify);setattr(m,key,old)
old=nr.advance.__kwdefaults__['timestamp'];nr.advance.__kwdefaults__['timestamp']=lambda:'2000-01-01'
refuses('timestamp_default_replacement',ns.qualify);nr.advance.__kwdefaults__['timestamp']=old
old=nc.require.__defaults__;nc.require.__defaults__=(False,)
refuses('required_function_defaults_replacement',ns.qualify);nc.require.__defaults__=old
ns.qualify();ok('terminal_restored_graph_qualifies')
for k,v in saved.items():
 if v is None:sys.modules.pop(k,None)
 else:sys.modules[k]=v
result=dict(schema='independent_resource_forward_delta_results_r3',cases=cases,count=len(cases),
 reused_R2_cases=25,R2_counterexamples_now_refused=True,actual_native=False,actual_API=False,Provider=False,
 original_constructors_executed=False,source_candidate_edits=False)
(OUT/'INDEPENDENT_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(dict(tests=len(cases),R2_CEs='REFUSED_BY_FORWARD_SOURCE')))
