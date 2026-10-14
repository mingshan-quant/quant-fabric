import ast,contextlib,hashlib,json,sys,tempfile,time,types,threading
from pathlib import Path
from datetime import datetime,timezone
sys.dont_write_bytecode=True
O=Path(__file__).absolute().parent;B=O.parent;C=B/'typed-ft8-pending-terminal-forward-r7-r2'
raw=(C/'MANIFEST.json').read_bytes();assert hashlib.sha256(raw).hexdigest()=='92489adc5998677d5fa373593066b7a35ebe1e2a982304ed101865de1a269963'
manifest=json.loads(raw)
for r in manifest['members']:
 b=(C/r['path']).read_bytes();assert len(b)==r['bytes'] and hashlib.sha256(b).hexdigest()==r['sha256'] and hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==r['git_blob_sha1']
assert len(manifest['members'])==109 and sum(r['bytes'] for r in manifest['members'])==1186774
path=C/'verification/cp_writer_binding.py';tree=ast.parse(path.read_bytes());at=next(i for i,n in enumerate(tree.body) if isinstance(n,ast.With))
env={'__file__':str(path),'__name__':'guard_CE_actual_CP_definitions'}
exec(compile(ast.fix_missing_locations(ast.Module(body=tree.body[:at],type_ignores=[])),str(path),'exec'),env)
cpmod=env['cp'];meta=env['meta'];live=env['live'];consumer=env['consumer'];cpmod.uuid=__import__('uuid')
from qf_typed_engine_r1.source import nested
from qf_typed_migration_r2 import metadata_window as m,pending_checkpoint as p,resources
live.c=consumer
code=compile(Path(live.__file__).read_bytes(),live.__file__,'exec',dont_inherit=True)
inner=types.FunctionType(nested(code,'OnDemandStorageOwner','metadata_guard'),vars(live),'metadata_guard')
original_guard=contextlib.contextmanager(inner)
results=[]
with tempfile.TemporaryDirectory(prefix='R7-original-metadata-guard-CE-') as temp:
 scope=dict(project_id='SYNTHETIC_CP',persistent_roots=[rf'D:\quant-fabric\root{i}' for i in range(11)])
 cp=meta.MetadataCheckpoint(Path(temp),scope,lambda:None)
 state,head=cp.load();request=dict(task_id='TASK',input_sha256='a'*64,persistent_growth_bound_bytes=107118592,peak_bound_bytes=134217728)
 record=dict(status='STARTED',request=request,claim_id='CLAIM',generation='GEN',decision={'path':'decision.json','sha256':'b'*64})
 state['reservations']['TASK']=record;cp.commit(state,head,{'source':'SYNTHETIC_INITIAL_HEAD'},'STARTED_FIXTURE')
 worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='c'*64)
 io=types.SimpleNamespace(worker=worker,checkpoint=cp,active=None,_task=None,scope_hash=cp.scope_hash)
 owner=types.SimpleNamespace(worker=worker,io=io,scope_hash=cp.scope_hash,_instance_owned=lambda:None)
 owner.metadata_guard=types.MethodType(original_guard,owner);io.owner=owner;worker._research_d_io=io
 with owner.metadata_guard('TASK') as boundary:
  assert boundary['metadata_only'] is True and boundary['new_execution_permission'] is False
 results.append(dict(name='original_metadata_guard_ACCEPTS_STARTED',status='PASS'))
 # Source-only held transition uses original CP immutable/commit writers.
 state,head=cp.load();state['reservations']['TASK']['status']=p.STATUS
 cp.commit(state,head,{'source':'SYNTHETIC_FORWARD_HELD_HEAD'},'HELD_FIXTURE')
 try:
  with owner.metadata_guard('TASK'):pass
 except ValueError as error:
  assert str(error)=='original_started_reservation_required'
  results.append(dict(name='original_metadata_guard_REJECTS_new_held_terminal',status='COUNTEREXAMPLE',predicate=str(error)))
 else:raise AssertionError('original guard unexpectedly accepts held')
 # Actual Window.check after a held commit reaches the same original guard.
 window=m.MetadataWindow.__new__(m.MetadataWindow);window.io=io;window.worker=worker;window.task_id='TASK';window.closed=False;window.failed=None;window.identity=('NODE','GEN','c'*64);window.tick=time.monotonic();window.started=datetime.now(timezone.utc);window.request=request;window.record=record;window.hooks={}
 qualifier=m.loaded.instance;m.loaded.instance=lambda *a:None # actual module/instance qualification seam only
 try:
  try:m.MetadataWindow.check(window)
  except ValueError as error:
   assert str(error)=='original_started_reservation_required'
   results.append(dict(name='actual_Window_post_check_REJECTS_before_afterwrite_physical_read',status='COUNTEREXAMPLE',predicate=str(error)))
  else:raise AssertionError('held Window check accepted')
 finally:m.loaded.instance=qualifier
 # acquire actual source path preserves this guard rejection in UNKNOWN.
 sources=resources.typed_io.sources;reads=resources.original_reads
 resources.typed_io.sources=lambda:None;resources.original_reads=lambda *a:None
 original_type=resources.typed_io.live.LiveResearchDIO
 resources.typed_io.live.LiveResearchDIO=type(io)
 worker._research_d_state_lock=threading.RLock()
 try:
  value=resources.acquire(worker,metadata_task_id='TASK')
  assert value['status']=='UNKNOWN' and value['stage']=='IO'
  results.append(dict(name='actual_acquire_held_recovery_guard_REJECTS_before_native',status='COUNTEREXAMPLE',actual_failure=value))
 finally:resources.typed_io.sources=sources;resources.original_reads=reads;resources.typed_io.live.LiveResearchDIO=original_type
 assert cp.load()[0]['reservations']['TASK']['status']==p.STATUS
result=dict(schema='R7r2_actual_original_guard_composition_counterexample',actual_utc=datetime.now(timezone.utc).isoformat(),results=results,original_CP_and_guard_CodeTypes=True,new_metadata_Window_check_CodeType=True,new_resource_acquire_CodeType=True,explicit_seams=['instance-owner proof noop for only original guard accepted status test','source/IO type qualification seam to reach actual acquire guard; no native methods reached'],native=False,source_changed=False,production=False)
(O/'GUARD_CE_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n')
(O/'SOURCE_READBACK.json').write_text(json.dumps(dict(manifest_sha256=hashlib.sha256(raw).hexdigest(),files=109,bytes=1186774,all_size_SHA_gitblob_match=True),indent=2)+'\n')
print(json.dumps(dict(counterexample='ORIGINAL_METADATA_GUARD_REJECTS_FORWARD_HELD_STATUS',tests=len(results))))
