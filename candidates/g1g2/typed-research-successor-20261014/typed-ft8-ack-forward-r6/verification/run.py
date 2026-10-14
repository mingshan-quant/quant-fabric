"""Offline pure/source and declared-boundary fixtures; no application/native run."""
import ast, builtins, contextlib, copy, hashlib, importlib, json, os, struct, sys, types, tempfile, stat, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
HERE=Path(__file__).absolute().parent
ROOT=HERE.parents[1]
sys.dont_write_bytecode=True
sys.path[:0]=[str(HERE.parent/'runtime'),str(ROOT/'typed-engine-isolation-r1/runtime')]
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
from qf_typed_migration_r2 import contract,day_usage,compute,resources,decision,parent_effects,ft8,diagnostics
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
v=projection();assert len(v)==13 and v['schema_version']=='worker_deterministic_resources_v3';passed('forward_fullv3_separate_retained_integer_wire_fixture')
wrong=copy.deepcopy(canonical);wrong['unknown_canonical_task_ids']=['unknown-old']
refuses('canonical_UNKNOWN_kept',lambda:projection(c=wrong))
wrong=copy.deepcopy(queues);wrong['noncanonical_pending_growth_bytes']=None
refuses('durable_queue_UNKNOWN_kept',lambda:projection(q=wrong))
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
task=dict(task_id='trial-1',task_type='freqtrade_min_backtest',params={})
request=dict(task_id='trial-1',input_sha256=base.input_identity(task),bounds_basis='allocated_bytes_upper_bound',persistent_growth_bound_bytes=contract.RESERVATION_BYTES,peak_bound_bytes=contract.RESERVATION_BYTES)
bundle=dict(schema='typed_original_resource_acquisition_r3',stage='COMPLETE',at=at,state={'reservations':{}},native=native,usage=usage,day=charge,canonical=canonical,owned=owned,queues=queues)
v=decision.project(worker,io,task,request,bundle)
assert v['numeric_conditions_met'] and not v['admission_allowed'];passed('finite_numeric_decision_not_authority')
wrong=copy.deepcopy(bundle);wrong['state']['reservations']['old']={'request':{'input_sha256':request['input_sha256']}}
refuses('computation_dedup_preserved',lambda:decision.project(worker,io,task,request,wrong))
wrong=copy.deepcopy(bundle);wrong['owned']['active_compute_slot_upper_bound']=1
refuses('single_slot_occupied',lambda:decision.project(worker,io,task,request,wrong))

plan=contract.parent_plan(task,io.scope_hash,'FT8-original')
worker._research_d_io=io;io._task=copy.deepcopy(task)
effects=parent_effects.ParentEffects(worker,io,task,plan)
effects.occupy('file',r'D:\quant-fabric\new.json',100)
assert effects.files==1 and effects.payload_bytes==100;passed('before_effect_occupation')
refuses('write_path_outside_scope',lambda:effects.occupy('file',r'C:\escape.json',10))
assert effects.files==1 and effects.first_error is not None;passed('failed_effect_sticky_no_refund')
refuses('sticky_cannot_retry',lambda:effects.occupy('file',r'D:\quant-fabric\new2.json',10))
assert diagnostics.predicate(ValueError('lease_token_secret'))=='SOURCE_OR_NATIVE_UNPROVEN';passed('arbitrary_error_never_exported')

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
from qf_typed_migration_r2 import io as tio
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
tio.original_io,tio.live=realbase,reallive
tio.sources();passed('actual_e824_live_and_current2bc_base_loaded_bodies_without_constructor')
from qf_typed_migration_r2 import current
current_original,current_live,current_owner=current.original_io,current.live,current.owner
current.original_io,current.live,current.owner=realbase,reallive,realowner
current.sources();passed('producer_current2bc_e824_0ca_source_graph_without_constructor')
current.original_io,current.live,current.owner=current_original,current_live,current_owner
prior=realbase.ResearchDIO._validate_task
realbase.ResearchDIO._validate_task=lambda *args:None
refuses('actual_IO_code_drift_refused',tio.sources)
realbase.ResearchDIO._validate_task=prior
prior=reallive.OnDemandStorageOwner.guard
reallive.OnDemandStorageOwner.guard=lambda *args:None
refuses('actual_owner_code_drift_refused',tio.sources)
reallive.OnDemandStorageOwner.guard=prior
from qf_typed_migration_r2 import loaded
loaded.module(tio);passed('fixed_typed_implementation_whole_CodeTypes_match')
candidate=object.__new__(tio.TypedResearchDIO)
loaded.instance(candidate,tio,'TypedResearchDIO');passed('typed_bound_private_methods_match_without_constructor_or_adoption')
candidate.validate_current=lambda:True
refuses('typed_same_class_instance_shadow_refused',lambda:loaded.instance(candidate,tio,'TypedResearchDIO'))
del candidate.validate_current
tio.original_io,tio.live=priorbase,priorlive

# Inline basename validator is the original exact function, not a renamed
# field/type whitelist. No strategy module is imported or executed.
forward_tree=ast.parse((ROOT/'frozen/bootstrap451/candidate/worker/qf_research_d_io.py').read_bytes())
validator=next(n for n in forward_tree.body if isinstance(n,ast.FunctionDef) and n.name=='validate_derived_strategy_filename')
import re
from pathlib import PureWindowsPath
validator_globals=dict(c=types.SimpleNamespace(require=need),re=re,PureWindowsPath=PureWindowsPath,hashlib=hashlib,ast=ast)
exec(compile(ast.Module(body=[validator],type_ignores=[]),realbase.__file__,'exec'),validator_globals)
strategy='class BoundedTrial:\n    pass\n';sha=hashlib.sha256(strategy.encode()).hexdigest()
p={'strategy':'BoundedTrial','strategy_class':'BoundedTrial','strategy_file_name':'BoundedTrial.py',
 'strategy_file_content':strategy,'strategy_file_sha256':sha,'strategy_artifact_sha256':sha,
 'research_only':True,'live_forbidden':True,'dry_run_forbidden':True,'freqtrade_version':'2026.9',
 'runtime_profile':'FIXED9','native_execution_contract':{'schema':'qf_native_execution_contract_v3'},
 'cashflow_evidence_contract':{'schema':'cashflow_evidence_v2'},'require_trade_cashflows':True,
 'deterministic_grant':{'existing':True},'deterministic_execution_inputs':{'original':True},
 'auto_download_missing_data':False,'research_input_artifact':{'original':True},'timeout_seconds':30}
valid=dict(task_id='ft9',task_type='freqtrade_min_backtest',params=p)
validate=lambda actual:contract.validate_envelope(actual,'FIXED9',p['native_execution_contract'],validator_globals['validate_derived_strategy_filename'])
assert validate(valid)==p;passed('exact_strategy_basename_and_native_contract_source_validation')
wrong=copy.deepcopy(valid);wrong['params']['strategy_file_name']='other.py'
refuses('basename_mismatch',lambda:validate(wrong))
wrong=copy.deepcopy(valid);wrong['params']['argv']=['arbitrary']
refuses('task_command_override',lambda:validate(wrong))
wrong=copy.deepcopy(valid);wrong['params']['backtest_cache_policy']='day'
refuses('persistent_cache_forbidden',lambda:validate(wrong))
wrong=copy.deepcopy(valid);wrong['params']['deterministic_grant']={}
refuses('grant_missing_not_invented',lambda:validate(wrong))
wrong=copy.deepcopy(valid);wrong['params']['strategy_file_content']+='class Other: pass\n'
refuses('strategy_content_changed',lambda:validate(wrong))

# Explicit original-IO/parent/guard/child acquisition doubles: verify real R2
# control order, not native behavior or source/native qualification.
order=[]
# Only this following parent-order fixture replaces application/helper
# boundaries. Actual private body qualification above remains separately real.
saved_loaded_module=loaded.module
loaded.module=lambda module:module
class FixtureIO(live.LiveResearchDIO):
 @contextlib.contextmanager
 def execution(self,actual):
  order.extend(('ORIGINAL_VALIDATE_RESERVE','STARTED'));self._task=actual;self.active={}
  try:yield {'admission_allowed':True}
  finally:order.append('RETAIN_CHARGE');self.active=None
f=FixtureIO();f.active=None;f.worker=worker;worker._research_d_io=f
saved=dict(task_id='trial-2',task_type='freqtrade_min_backtest',params=dict(freqtrade_version='2026.8',D_ft_child_export='original_ft2026_8_child_parent_restricted_export_v3'))
layout={'data_path':'actual-READY-path'}
parent=types.ModuleType('qf_d_ft2026_8_parent_preparation_cached');parent.__file__='DECLARED_SOURCE_DOUBLE'
parent.context=lambda *args:(saved,layout,None,None,None)
def prepare(*args):order.append('PARENT_BOUNDED_PREPARE');return dict(refund=False,automatic_retry=False,native_file_data_allocated_bytes=100)
parent.prepare_parent_inputs=prepare
engine=types.ModuleType('qf_deterministic_preengine')
def guard(*args):order.append('FRESH_SEALED_GUARD');return object()
engine.prepare_launch_guard=guard
sys.modules.update(qf_d_ft2026_8_parent_preparation_cached=parent,qf_deterministic_preengine=engine)
# Fixture deliberately uses the exact allowed live type after definition.
live.LiveResearchDIO=FixtureIO
ft8.typed_io.sources=lambda:None;ft8.read_source=lambda *args:None;ft8.checked_function=lambda *args:None
ft8.ft8_private.load=lambda name:parent;ft8.ft8_private.recheck_all=lambda:True
class Phase:
 def __init__(self,*args):pass
 def check(self):order.append('RUNNING_PHASE')
ft8.RunningPhase=Phase
ft8.continuation.run_process=lambda *args,**kwargs:(order.append('PRIVATE_RESTRICTED_CHILD') or {})
result=ft8.run_process(worker,saved,['original-command'],layout=layout,metadata_prepare=object(),cwd='D',env={},timeout=30)
assert order==['ORIGINAL_VALIDATE_RESERVE','STARTED','PARENT_BOUNDED_PREPARE','FRESH_SEALED_GUARD','RUNNING_PHASE','PRIVATE_RESTRICTED_CHILD','RUNNING_PHASE','RETAIN_CHARGE'];passed('real_entry_original_STARTED_parent_fresh_guard_child_order_fixture')
assert saved['params']['freqtrade_version']=='2026.8' and result['D_ft8_parent_preparation']['refund'] is False;passed('immutable_task_and_receipt_retained')
print(json.dumps(dict(schema='typed_migration_author_results_r2',tests=len(cases),cases=cases,
 source_qualification_doubles=['original IO/live class definition','original context and parent prep','source checks only in FT8 control order fixture','sealed guard and running phase','private child execution'],
 actual_windows=False,actual_native=False,actual_resource=False,grant_issued=False,Provider_calls=0,
 production_writes=False,qualification='AUTHOR_OFFLINE_CASES_ONLY'),indent=2))
