"""Offline pure/source and declared-boundary fixtures; no application/native run."""
import ast, builtins, contextlib, copy, hashlib, importlib, json, os, struct, sys, types, tempfile, stat, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
HERE=Path(__file__).absolute().parent
ROOT=HERE.parents[2]
sys.dont_write_bytecode=True
sys.path[:0]=[str(HERE.parent/'runtime')]
# Class-definition boundary only. Original IO/live constructors are never run.
base=types.ModuleType('qf_research_d_io')
base.ResearchDIO=type('ResearchDIO',(),{})
base.c=types.SimpleNamespace(instant=lambda x:datetime.fromisoformat(x))
base.input_identity=lambda task:hashlib.sha256(json.dumps({'task_type':task['task_type'],'params':task['params']},sort_keys=True,separators=(',',':')).encode()).hexdigest()
live=types.ModuleType('qf_research_d_live')
live.LiveResearchDIO=type('LiveResearchDIO',(base.ResearchDIO,),{})
live.LocalStorageOwner=type('LocalStorageOwner',(),{})
live.OnDemandStorageOwner=type('OnDemandStorageOwner',(live.LocalStorageOwner,),{})
owner=types.ModuleType('qf_research_d_owner');owner.LocalStorageOwner=live.LocalStorageOwner
sys.modules.update(qf_research_d_io=base,qf_research_d_live=live,qf_research_d_owner=owner)
day=types.ModuleType('qf_d_day_charge')
def business(dt):return (dt+timedelta(hours=2)).date().isoformat()
day.day=business;sys.modules['qf_d_day_charge']=day
from qf_typed_migration_r2 import day_usage,compute,resources,diagnostics
from qf_typed_engine_r1.source import SourceRefusal, need
cases=[]
def passed(name):cases.append({'name':name,'status':'PASS'})
def refuses(name,fn):
 try:fn()
 except (ValueError,KeyError,TypeError):passed(name)
 else:raise AssertionError(name+'_unexpected_allow')

def audit(event,args):
 if event.startswith('socket.') or event in ('subprocess.Popen','os.system','os.posix_spawn','ctypes.dlopen','sqlite3.connect'):
  raise AssertionError('fixture_external_effect_forbidden')
sys.addaudithook(audit)
now=datetime(2026,10,14,1,tzinfo=timezone.utc);boundary=datetime(2026,10,13,22,tzinfo=timezone.utc)
id1='01'+'0'*30;id2='02'+'0'*30;dirid='03'+'0'*30
nodes={'one':{'allocated_upper_bound_bytes':9000,'directory_id':dirid,'ancestor_ids':['04'+'0'*30],
 'directory_stream_allocation_upper_bound_bytes':10,'stock_records':[{'file_id':id1,'allocated_bytes':100},{'file_id':id2,'allocated_bytes':8000}]}}
events=[dict(id=id1,parent=dirid,usn=1,stamp=day_usage.filetime(boundary-timedelta(seconds=1)),reason=0),
 dict(id=id1,parent=dirid,usn=2,stamp=day_usage.filetime(boundary+timedelta(seconds=1)),reason=1)]
assert day_usage.touched_upper(nodes,events,boundary,now)==110;passed('changed_file_upper_does_not_charge_all_old_stock')
rename=copy.deepcopy(events);rename[1].update(id=dirid,reason=0x2000)
assert day_usage.touched_upper(nodes,rename,boundary,now)==8110;passed('renamed_directory_charges_existing_subtree')
alias=copy.deepcopy(nodes);alias['one']['stock_records'].append({'file_id':id1,'allocated_bytes':100})
assert day_usage.touched_upper(alias,events,boundary,now)==210;passed('namespace_alias_upper_not_deduplicated_to_zero')
refuses('missing_journal_not_zero',lambda:day_usage.touched_upper(nodes,[],boundary,now))
wrong=copy.deepcopy(events);wrong[0]['stamp']=day_usage.filetime(boundary+timedelta(seconds=1))
refuses('retention_after06',lambda:day_usage.touched_upper(nodes,wrong,boundary,now))
wrong=copy.deepcopy(events);wrong[1]['stamp']=wrong[0]['stamp']-1
refuses('timestamp_regression_unknown',lambda:day_usage.touched_upper(nodes,wrong,boundary,now))
wrong=copy.deepcopy(events);wrong[1]['usn']=1
refuses('USN_no_progress',lambda:day_usage.touched_upper(nodes,wrong,boundary,now))
raw=bytearray(72);struct.pack_into('<q',raw,0,72);struct.pack_into('<IHHQQqqI',raw,8,64,2,0,1,3,1,day_usage.filetime(now),1);struct.pack_into('<HH',raw,64,0,60)
nxt,records=day_usage.parse(bytes(raw),100)
assert nxt==72 and records[0]['stamp']==day_usage.filetime(now);passed('real_USN_V2_binary_timestamp_offset')
wrong=bytearray(raw);struct.pack_into('<H',wrong,12,3)
refuses('USN_V3_not_relabelled',lambda:day_usage.parse(bytes(wrong),100))
refuses('USN_truncated_record',lambda:day_usage.parse(bytes(raw[:-1]),100))

host=dict(pid=10,parent_pid=5,created_100ns=100,image=r'C:\Python\python.exe')
rows={10:dict(pid=10,parent_pid=5,name='python.exe')}
snap=dict(status='MATCH',jobs=[],active_compute_slot_upper_bound=0)
assert compute.classify(rows,{10:host},[host],snap)==0;passed('actual_host_only_join_fixture')
unknown={**rows,20:dict(pid=20,parent_pid=0,name='freqtrade.exe')}
refuses('unowned_native_actor_refused',lambda:compute.classify(unknown,{10:host,20:dict(pid=20,parent_pid=0,image='freqtrade.exe')},[host],snap))
job=dict(pid=20,birth_100ns=200,image_path=r'D:\Python\python.exe')
js=copy.deepcopy(snap);js.update(jobs=[dict(status='MATCH',member_identities=[job])],active_compute_slot_upper_bound=1)
ri={20:dict(pid=20,parent_pid=10,name='python.exe'),**rows};actual={10:host,20:dict(pid=20,parent_pid=10,created_100ns=200,image=job['image_path'])}
assert compute.classify(ri,actual,[host],js)==1;passed('native_job_birth_and_image_join_fixture')
actual[20]['created_100ns']=201
refuses('PID_reuse_refused',lambda:compute.classify(ri,actual,[host],js))
refuses('missing_job_member_refused',lambda:compute.classify(rows,{10:host},[host],js))

worker=types.SimpleNamespace(node_id='local-01',_runtime_instance_id='generation',_runtime_source_hash='a'*64)
io=types.SimpleNamespace(scope_hash='b'*64,scope={'persistent_roots':[r'D:\quant-fabric']})
at=now.isoformat();native=dict(ram_total_bytes=16*1024**3,ram_available_bytes=12*1024**3,d_free_bytes=200*1024**3)
usage=dict(schema='typed_actual_day_usage_upper_r2',scope_sha256=io.scope_hash,daily_net_growth_upper_bytes=1000,old_charge_released=False,observed_at=at,business_day=business(now),source_sample_sha256='c'*64)
charge=dict(pending_charge_unknown=False,owned_day_reserved_bytes=1000,business_day=business(now))
canonical=dict(status='CANONICAL_READBACK_ONLY',node_id='local-01',generation='generation',runtime_source_sha256='a'*64,checked_at=at,canonical_rows=[],unknown_canonical_task_ids=[],canonical_unmatched_requested_growth_bytes=0,canonical_unmatched_requested_peak_bytes=0,original_checkpoint_inventory=dict(checkpoint_growth_reservation_bytes=0,checkpoint_peak_reservation_bytes=0,unknown_task_ids=[]))
owned=dict(status='MATCH',worker_generation='generation',worker_source_sha256='a'*64,active_compute_slot_upper_bound=0,relevant_compute_inventory_complete=True)
queues=dict(queue_path_interval_complete=True,noncanonical_pending_growth_bytes=0,noncanonical_pending_peak_bytes=0)
def projection(n=native,u=usage,d=charge,c=canonical,o=owned,q=queues):return resources.project(worker,io,n,u,d,c,o,q,at=at)
v=projection();assert len(v)==13 and v['schema_version']=='worker_deterministic_resources_v3' and v['d_retained_growth_reservation_bytes']==1000;passed('full_v3_net_and_retained_growth_separate_fixture')
wrong=copy.deepcopy(canonical);wrong['unknown_canonical_task_ids']=['unknown-old']
refuses('canonical_UNKNOWN_kept',lambda:projection(c=wrong))
wrong=copy.deepcopy(queues);wrong['noncanonical_pending_growth_bytes']=None
refuses('durable_queue_UNKNOWN_kept',lambda:projection(q=wrong))
wrong=copy.deepcopy(charge);wrong['owned_day_reserved_bytes']=-1
refuses('negative_day_reservation_not_offset',lambda:projection(d=wrong))
wrong=copy.deepcopy(canonical);wrong['original_checkpoint_inventory']['checkpoint_growth_reservation_bytes']=-1
refuses('negative_CP_reservation_not_offset',lambda:projection(c=wrong))
wrong=copy.deepcopy(charge);wrong['owned_day_reserved_bytes']=None
refuses('old_charge_UNKNOWN_kept',lambda:projection(d=wrong))
wrong=copy.deepcopy(native);wrong['ram_total_bytes']=True
refuses('boolean_not_RAM_integer',lambda:projection(n=wrong))
wrong=copy.deepcopy(native);wrong['ram_available_bytes']=1
refuses('RAM25',lambda:projection(n=wrong))
wrong=copy.deepcopy(native);wrong['d_free_bytes']=20*1024**3-1
refuses('D20GiB',lambda:projection(n=wrong))
wrong=copy.deepcopy(usage);wrong['observed_at']=(now-timedelta(seconds=91)).isoformat()
refuses('native90s_stale',lambda:projection(u=wrong))
wrong=copy.deepcopy(canonical);wrong['checked_at']=(now-timedelta(seconds=6)).isoformat()
refuses('canonical5s_stale',lambda:projection(c=wrong))
wrong=copy.deepcopy(owned);wrong['relevant_compute_inventory_complete']=False
refuses('native_actor_join_unknown',lambda:projection(o=wrong))
wrong=copy.deepcopy(usage);wrong['daily_net_growth_upper_bytes']=2_000_000_000
refuses('actual_day_plus_retained_cap',lambda:projection(u=wrong))
# Independent original Hub consumer counterexample and exact forward delta.
from qf_typed_migration_r2 import grant_resources
source_original=grant_resources.read_source(grant_resources.SOURCE_PATH,grant_resources.SOURCE_SHA)
source_forward=grant_resources.assemble()
original_tree=ast.parse(source_original);forward_tree=ast.parse(source_forward)
orig_functions={n.name:ast.dump(n,include_attributes=False) for n in original_tree.body if isinstance(n,ast.FunctionDef)}
fwd_functions={n.name:ast.dump(n,include_attributes=False) for n in forward_tree.body if isinstance(n,ast.FunctionDef)}
assert set(orig_functions)==set(fwd_functions) and [k for k in orig_functions if orig_functions[k]!=fwd_functions[k]]==['fresh_resource'];passed('original_issuer_only_fresh_resource_AST_changed')

node_value=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='generation',timestamp=at,runtime_source_hash='a'*64)
limits=dict(ram_peak_bytes=1024**3,temporary_peak_bytes=512*1024**2,max_output_bytes_per_execution=1_400_000_000,max_project_bytes_per_business_day=2_000_000_000)
tasks={'control':dict(task_id='control',target_node='local-01',status='pending',task_type='system_observability',params={'deterministic_resource_reservation':{'output_bytes':50_000_000}})}
TERMINAL={'completed','success','failed','partial','rejected','cancelled','expired','superseded','archived'}
def consumer(raw):
 tree=ast.parse(raw);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='fresh_resource')
 env=dict(require=need,physical=lambda *args:'FIXTURE_CANONICAL_NODE',raw_file=lambda *args:json.dumps({'workers':{'local-01':node_value}}).encode(),
  decode=json.loads,timestamp=base.c.instant,business_day=business,SHA=__import__('re').compile('[0-9a-f]{64}'),TERMINAL=TERMINAL)
 exec(compile(ast.Module(body=[fn],type_ignores=[]),'SOURCE_ONLY_CONSUMER_FIXTURE','exec'),env)
 return env['fresh_resource']
old_consumer=consumer(source_original);new_consumer=consumer(source_forward)
old_wire=copy.deepcopy(v);old_wire['schema_version']='worker_deterministic_resources_v1';old_wire.pop('d_retained_growth_reservation_bytes');old_wire['d_project_net_growth_bytes']=100_000_000
node_value['deterministic_resources']=old_wire
assert old_consumer(None,limits,'local-01','generation',now,tasks) is not None;passed('CE_original_v1_cannot_see_retained600M_additional1400M')
new_wire={**old_wire,'schema_version':'worker_deterministic_resources_v3','d_retained_growth_reservation_bytes':600_000_000}
node_value['deterministic_resources']=new_wire
refuses('v3_real_net_plus_retained_hub_new_cap',lambda:new_consumer(None,limits,'local-01','generation',now,tasks))
new_wire['d_retained_growth_reservation_bytes']=100_000_000
assert new_consumer(None,limits,'local-01','generation',now,tasks) is not None;passed('v3_numeric_safe_fixture_original_rest_checks_retained')
refuses('v3_wire_not_accepted_by_old_consumer',lambda:old_consumer(None,limits,'local-01','generation',now,tasks))
node_value['deterministic_resources']=old_wire
refuses('old_v1_not_accepted_by_new_consumer',lambda:new_consumer(None,limits,'local-01','generation',now,tasks))
node_value['deterministic_resources']={**new_wire,'d_retained_growth_reservation_bytes':None}
refuses('v3_unknown_retained_not_zero',lambda:new_consumer(None,limits,'local-01','generation',now,tasks))
node_value['deterministic_resources']={**new_wire,'source_identity':'z'*64}
refuses('v3_bad_source_identity_preserved',lambda:new_consumer(None,limits,'local-01','generation',now,tasks))

# The v4 projection is an explicit new consumer, with source boundaries
# doubled only for these pure reply-shape tests.
from qf_typed_migration_r2 import canonical as v4
cm=types.ModuleType('qf_d_storage.consumer');cm.instant=base.c.instant
cm.encoded=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode()
sys.modules['qf_d_storage.consumer']=cm
rm=types.ModuleType('qf_d_resource_producer');rm.checkpoint_inventory=lambda r:dict(checkpoint_growth_reservation_bytes=0,checkpoint_peak_reservation_bytes=0,unknown_task_ids=[])
sys.modules['qf_d_resource_producer']=rm
day.FIELD='owned_positive_allocation_day_charge_v1';day.recovery_observation=lambda cp:charge
v4.checked_function=lambda *args:None
reply=dict(schema_version=v4.SCHEMA,complete=True,coverage=v4.COVERAGE,accepted_projection_complete_eof=True,
 snapshot_representation='fixed_Hub_D_lifecycle_commitment_fields_v2',node_id=worker.node_id,
 worker_generation=worker._runtime_instance_id,runtime_source_hash=worker._runtime_source_hash,
 API_loaded_source_sha256='d'*64,snapshot_sha256='e'*64,task_evidence_sha256='f'*64,checked_at=at,
 missing_or_foreign_retained_task_ids=[],quarantined_artifact_count=1,rows=[])
for k in ('canonical_write','new_grant','new_claim','refund','execution_eligible','full_external_pending_coverage',
 'retirement_is_storage_release','skipped_terminal_records_are_storage_release','physical_storage_obligation_coverage',
 'historical_charge_released','quarantine_evidence_is_resource_authority'):reply[k]=False
io.scope['persistent_roots']=[str(__import__('pathlib').PureWindowsPath(r'D:\quant-fabric')/str(i)) for i in range(11)];io.checkpoint=object()
state=dict(scope_sha256=io.scope_hash,reservations={})
def joined(value=reply):return v4.join(value,worker,io,state,{},at=at)
j=joined();assert j['accepted_task_component_complete'] and not j['physical_storage_obligation_coverage'];passed('accepted_v4_component_not_physical_scope_authority')
legacy=dict(task_id='legacy',canonical_terminal=False,local_started_or_UNKNOWN_released=False,
 command_fields_complete=False,D_input_sha256=None,params_sha256=None,D_storage_request=None,
 storage_obligation='UNKNOWN_RETAINED',retirement_only=True)
wrong=copy.deepcopy(reply);wrong['rows']=[legacy]
j=joined(wrong);assert j['unknown_canonical_task_ids']==['legacy'] and j['canonical_unmatched_requested_peak_bytes'] is None;passed('incomplete_legacy_retirement_preserved_unknown')
wrong=copy.deepcopy(reply);wrong['accepted_projection_complete_eof']=False
refuses('v4_partial_EOF_refused',lambda:joined(wrong))
wrong=copy.deepcopy(reply);wrong['schema_version']='canonical_D_task_inventory_readback_v1'
refuses('v1_not_relabelled_v4',lambda:joined(wrong))
wrong=copy.deepcopy(reply);wrong['historical_charge_released']=True
refuses('v4_historical_charge_release_refused',lambda:joined(wrong))
wrong=copy.deepcopy(reply);wrong['rows']=[legacy,legacy]
refuses('v4_duplicate_identity_refused',lambda:joined(wrong))

# Execute original bounded queue-reader pure functions on isolated scratch,
# never reading an application queue or importing the original application.
queue_source=ROOT/'frozen/runtime277/actual186-maintenance/qf_d_current_owner_domain.py'
tree=ast.parse(queue_source.read_bytes())
names={'need','shape','plain','read','names','fingerprint','identify','scan'}
selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
env=dict(Path=Path,os=os,stat=stat,time=time,hashlib=hashlib,json=json,re=__import__('re'),
 MAX_FILES=512,MAX_BYTES=8*1024**2,MAX_FILE_BYTES=512*1024,MAX_SECONDS=2)
exec(compile(ast.Module(body=selected,type_ignores=[]),str(queue_source),'exec'),env)
with tempfile.TemporaryDirectory() as scratch:
 q=Path(scratch).absolute()
 result=env['scan']([('result',q)],[])
 assert result['queue_path_interval_complete'] and result['noncanonical_pending_peak_bytes']==0;passed('queue_empty_only_after_actual_complete_read')
 (q/'old.json').write_text(json.dumps({'payload':{'task_id':'old','claim_id':'c','worker_generation':'oldgen'}}))
 result=env['scan']([('result',q)],[])
 assert result['noncanonical_pending_peak_bytes'] is None and not result['rows'][0]['released'];passed('legacy_queue_retains_unknown')
 (q/'old.json').unlink()
 (q/'alias.json').write_text('{}');os.link(q/'alias.json',q/'other.json')
 refuses('queue_hardlink_alias_refused',lambda:env['scan']([('result',q)],[]))
# Restore small fixture scope used by the parent-counter tests below.
io.scope['persistent_roots']=[r'D:\quant-fabric']

# Source/code checks execute only class definitions from the actual fixed
# sources. No original constructor/reader/application import is invoked.
from qf_typed_migration_r2 import current as tio
realbase=types.ModuleType('qf_research_d_io')
realbase.__file__=str(ROOT/'frozen/runtime277/actual186-maintenance/qf_research_d_io.py')
realbase.contextmanager=contextlib.contextmanager
realbase.c=base.c
base_tree=ast.parse(Path(realbase.__file__).read_bytes())
base_class=next(n for n in base_tree.body if isinstance(n,ast.ClassDef) and n.name=='ResearchDIO')
base_code=next(c for c in compile(Path(realbase.__file__).read_bytes(),realbase.__file__,'exec',dont_inherit=True).co_consts if isinstance(c,types.CodeType) and c.co_name=='ResearchDIO')
realbase.ResearchDIO=builtins.__build_class__(types.FunctionType(base_code,vars(realbase)),'ResearchDIO')
reallive=types.ModuleType('qf_research_d_live')
reallive.__file__=str(ROOT/'frozen/runtime277/actual186-maintenance/qf_research_d_live.py')
reallive.contextmanager=contextlib.contextmanager
realowner=types.ModuleType('qf_research_d_owner')
realowner.__file__=str(ROOT/'frozen/runtime277/actual186-maintenance/qf_research_d_owner.py')
realowner.contextmanager=contextlib.contextmanager
owner_code=next(c for c in compile(Path(realowner.__file__).read_bytes(),realowner.__file__,'exec',dont_inherit=True).co_consts if isinstance(c,types.CodeType) and c.co_name=='LocalStorageOwner')
realowner.LocalStorageOwner=builtins.__build_class__(types.FunctionType(owner_code,vars(realowner)),'LocalStorageOwner')
reallive.LocalStorageOwner=realowner.LocalStorageOwner
reallive.ResearchDIO=realbase.ResearchDIO
live_tree=ast.parse(Path(reallive.__file__).read_bytes())
classes=[n for n in live_tree.body if isinstance(n,ast.ClassDef)]
live_codes={c.co_name:c for c in compile(Path(reallive.__file__).read_bytes(),reallive.__file__,'exec',dont_inherit=True).co_consts if isinstance(c,types.CodeType)}
reallive.OnDemandStorageOwner=builtins.__build_class__(types.FunctionType(live_codes['OnDemandStorageOwner'],vars(reallive)),'OnDemandStorageOwner',reallive.LocalStorageOwner)
reallive.LiveResearchDIO=builtins.__build_class__(types.FunctionType(live_codes['LiveResearchDIO'],vars(reallive)),'LiveResearchDIO',realbase.ResearchDIO)
priorbase,priorlive=tio.original_io,tio.live
tio.original_io,tio.live,tio.owner=realbase,reallive,realowner
tio.sources();passed('actual_e824_live_and_current2bc_base_loaded_bodies_without_constructor')
prior=realbase.ResearchDIO._validate_task
realbase.ResearchDIO._validate_task=lambda *args:None
refuses('actual_IO_code_drift_refused',tio.sources)
realbase.ResearchDIO._validate_task=prior
prior=reallive.OnDemandStorageOwner.guard
reallive.OnDemandStorageOwner.guard=lambda *args:None
refuses('actual_owner_code_drift_refused',tio.sources)
reallive.OnDemandStorageOwner.guard=prior
tio.original_io,tio.live,tio.owner=priorbase,priorlive,owner

# Actual source definitions only: no module imports, constructors or Win32 calls.
from qf_typed_migration_r2 import native_source,stock
fixed=ROOT/'frozen/runtime277/actual186-maintenance'
created={}
for name in native_source.PINS:
 m=types.ModuleType(name);m.__file__=str(fixed/(name.replace('.','/')+'.py'))
 created[name]=m
codes={}
for name,m in created.items():
 raw=Path(m.__file__).read_bytes();codes[name]=compile(raw,m.__file__,'exec',dont_inherit=True)
 m.contextmanager=contextlib.contextmanager;m.time=time
 vars(m).update(native_source._STANDARD)
 m.datetime=datetime;m.timezone=timezone
 for node in ast.parse(raw).body:
  if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
   try:value=native_source.literal(node.value)
   except (ValueError,TypeError):continue
   vars(m)[node.targets[0].id]=value
 for code in codes[name].co_consts:
  if isinstance(code,types.CodeType) and code.co_name in {n.name for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef)}:
   vars(m)[code.co_name]=types.FunctionType(code,vars(m))
# Preserve exact default values of the selected read-only functions.
for name,m in created.items():
 for node in ast.parse(Path(m.__file__).read_bytes()).body:
  if not isinstance(node,ast.FunctionDef):continue
  def fixed_default(expr):
   if isinstance(expr,ast.Attribute) and isinstance(expr.value,ast.Name) and expr.value.id=='time' and expr.attr=='monotonic':return time.monotonic
   if isinstance(expr,ast.Lambda):
    code=next(c for c in codes[name].co_consts if isinstance(c,types.CodeType) and c.co_name=='<lambda>' and c.co_firstlineno==expr.lineno)
    return types.FunctionType(code,vars(m))
   return native_source.literal(expr)
  try:
   args=tuple(fixed_default(e) for e in node.args.defaults)
   kwargs={a.arg:fixed_default(e) for a,e in zip(node.args.kwonlyargs,node.args.kw_defaults) if e is not None}
  except (ValueError,TypeError):continue
  vars(m)[node.name].__defaults__=args or None
  vars(m)[node.name].__kwdefaults__=kwargs or None
nb=created['qf_d_native_pages'];nn=created['qf_d_project_native_pages_diagnostic_v7']
ns=created['qf_d_storage.sampler'];na=created['qf_d_readonly_alias_inventory_v1']
np=created['qf_d_paged_sampling'];nr=created['qf_d_project_readonly_diagnostic_v7']
nc=created['qf_d_storage.consumer'];nl=created['qf_d_project_allocation']
for module,class_name,bases in ((ns,'WindowsHandles',()),(nb,'Native',())):
 cls_code=next(c for c in codes[module.__name__].co_consts if isinstance(c,types.CodeType) and c.co_name==class_name)
 vars(module)[class_name]=builtins.__build_class__(types.FunctionType(cls_code,vars(module)),class_name,*bases)
nn.OriginalNative=nb.Native
native_class_code=next(c for c in codes[nn.__name__].co_consts if isinstance(c,types.CodeType) and c.co_name=='Native')
nn.Native=builtins.__build_class__(types.FunctionType(native_class_code,vars(nn)),'Native',nb.Native)
nb.WindowsHandles=ns.WindowsHandles
nn.directory_stream_upper_bound=nl.directory_stream_upper_bound;nn.alias_stock=na
nr.alias_stock=na;nr.actual_pages=nn;nr.pages=nb;nr.paged=np
for m in (nb,nn,nl,np,nr):m.c=nc
for name in ('require','encoded','digest','scope_identity'):vars(ns)[name]=getattr(nc,name)
nv=created['qf_d_storage.storage_v2'];nz=created['qf_d_storage.shanghai_zone']
nc.v2=nv;nv.load_shanghai=nz.load_shanghai;nv.SHANGHAI=__import__('zoneinfo').ZoneInfo('Asia/Shanghai')
saved_modules={name:sys.modules.get(name) for name in created}
sys.modules.update(created)
assert native_source.qualify() is nn;passed('exact_native_loaded_graph_without_constructor')
old=nn.Native
constructor_calls=[]
class InertNative:
 def __init__(self):constructor_calls.append('CALLED')
 def head(self):return {'fake':True}
nn.Native=InertNative
refuses('unchanged_native_file_replaced_class_rejected_before_constructor',native_source.qualify)
assert not constructor_calls
# Replay the exact original ParentNative.call on the private namespace.
rm.native_memory_and_D=lambda:dict(ram_total_bytes=16*1024**3,ram_available_bytes=12*1024**3)
p=stock.load();pn=object.__new__(p.ParentNative);pn.module=nn;pn.deadline=time.monotonic()+10
refuses('original_ParentNative_call_rejects_same_hash_loaded_class_CE',lambda:pn.call('head'))
assert not constructor_calls;nn.Native=old
for module,cls,key,label in ((nb,nb.Native,'head','base_head'),(nn,nn.Native,'directory','directory'),
                          (ns,ns.WindowsHandles,'info','held_handle_info')):
 old_fn=vars(cls)[key];setattr(cls,key,lambda *a,**k:None)
 refuses('native_loaded_'+label+'_drift_refused',native_source.qualify);setattr(cls,key,old_fn)
for module,key,label in ((na,'record','alias_record'),(np,'invalidate','page_invalidation'),
                         (nr,'journal_to','journal_walker'),(nl,'directory_stream_upper_bound','stream_parser')):
 old_fn=getattr(module,key);setattr(module,key,lambda *a,**k:None)
 refuses('native_loaded_'+label+'_drift_refused',native_source.qualify);setattr(module,key,old_fn)
old=nv.SHANGHAI;nv.SHANGHAI=__import__('zoneinfo').ZoneInfo('Asia/Tokyo')
refuses('native_day_zone_identity_drift_refused',native_source.qualify);nv.SHANGHAI=old
old=nn.OriginalNative;nn.OriginalNative=type('OtherBase',(),{})
refuses('native_inherited_dependency_pointer_changed',native_source.qualify);nn.OriginalNative=old
old=nr.advance.__kwdefaults__['clock'];nr.advance.__kwdefaults__['clock']=lambda:0
refuses('native_loaded_clock_default_drift_refused',native_source.qualify);nr.advance.__kwdefaults__['clock']=old
old=nb.time;nb.time=types.SimpleNamespace(monotonic=lambda:0)
refuses('native_stdlib_clock_binding_drift_refused',native_source.qualify);nb.time=old
old=np.MAX_DIRS;np.MAX_DIRS+=1
refuses('native_loaded_limit_not_only_disk_hash',native_source.qualify);np.MAX_DIRS=old
old=nb.Native.chain
original=old.__wrapped__
def fake_wrapper(*args,**kwargs):return original(*args,**kwargs)
fake_wrapper.__wrapped__=original;nb.Native.chain=fake_wrapper
refuses('native_contextmanager_wrapper_replacement_refused',native_source.qualify);nb.Native.chain=old
native_source.qualify();passed('native_terminal_requalification_after_restored_graph')
for name,prior in saved_modules.items():
 if prior is None:sys.modules.pop(name,None)
 else:sys.modules[name]=prior

# Exact original fc973 join through the actual986 v1 port, no API call.
from qf_typed_migration_r2 import canonical_port
original_canonical=types.ModuleType('qf_d_canonical_inventory')
original_canonical.__file__=str(ROOT/'frozen/bootstrap451/candidate/worker/qf_d_canonical_inventory.py')
canonical_code=compile(Path(original_canonical.__file__).read_bytes(),original_canonical.__file__,'exec',dont_inherit=True)
for name in ('need','join'):
 code=next(c for c in canonical_code.co_consts if isinstance(c,types.CodeType) and c.co_name==name)
 vars(original_canonical)[name]=types.FunctionType(code,vars(original_canonical))
original_canonical.API_SCHEMA='canonical_D_task_inventory_readback_v1'
original_canonical.SCHEMA='original_worker_canonical_D_inventory_join_v1'
original_canonical.c=cm;original_canonical.resources=rm;original_canonical.day=day
original_canonical.re=__import__('re');original_canonical.deepcopy=copy.deepcopy
cm.require=need;cm.digest=lambda value:hashlib.sha256(cm.encoded(value)).hexdigest()
io.scope['persistent_roots']=[str(__import__('pathlib').PureWindowsPath(r'D:\quant-fabric')/str(i)) for i in range(11)]
v1_reply=copy.deepcopy(reply)
v1_reply.update(schema_version='canonical_D_task_inventory_readback_v1',
 coverage='all_potential_node_nonterminal_tasks_plus_requested_retained_records')
sys.modules['qf_d_canonical_inventory']=original_canonical
v1_join=canonical_port.join(v1_reply,worker,io,state,{},at=at)
assert v1_join['canonical_rows']==[] and v1_join['execution_eligible'] is False
passed('actual986_v1_port_original_fc973_join_without_API_call')
wrong=copy.deepcopy(v1_reply);wrong['schema_version']=v4.SCHEMA
refuses('actual986_port_does_not_relabel_future_v4',lambda:canonical_port.join(wrong,worker,io,state,{},at=at))
old=original_canonical.need;original_canonical.need=lambda *a:None
refuses('canonical_original_helper_body_drift_refused',lambda:canonical_port.join(v1_reply,worker,io,state,{},at=at))
original_canonical.need=old
sys.modules.pop('qf_d_canonical_inventory')

print(json.dumps(dict(schema='typed_resource_producer_author_results_r3',tests=len(cases),cases=cases,
 declared_boundaries=['IO/live/owner class definitions without constructors','native actor identity inputs','RAM/CP/day facts for pure projection','v4 canonical pure reply source checks','actual986 v1 original join without API call','native class/method/default/dependency code definitions without constructors','original fresh_resource AST-only pure wire consumer'],
 actual_windows=False,actual_native=False,actual_resources=False,actual_API_call=False,Provider_calls=0,production_writes=False,
 qualification='AUTHOR_OFFLINE_RESOURCE_CASES_ONLY'),indent=2))
