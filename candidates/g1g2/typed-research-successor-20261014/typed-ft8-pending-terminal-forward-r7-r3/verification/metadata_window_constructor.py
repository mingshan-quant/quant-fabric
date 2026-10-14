"""Original metadata window constructor/order with real CP reads on scratch.

Native C/all11/P/actor/API projection and loaded qualification are explicit seams;
no numeric fixture is claimed to be an actual resource observation.
"""
import contextlib,copy,io,json,runpy,tempfile,types
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).absolute().parent
with contextlib.redirect_stdout(io.StringIO()) as output:e=runpy.run_path(str(HERE/'cp_writer_binding.py'))
assert json.loads(output.getvalue())['tests']==8
from qf_typed_migration_r2 import metadata_window as m,native_source
from qf_typed_engine_r1.source import need
from qf_typed_migration_r2 import metadata_custody as custody_seam
# Explicit synthetic owner seam inherited by this test; actual source guard
# is independently replayed in verification/metadata_custody.py.
custody_seam.guard=lambda actual,task:actual.owner.metadata_guard(task)
real_module_qualifier=m.loaded.module
m.loaded.module=lambda actual:True if actual is custody_seam else real_module_qualifier(actual)
consumer=e['consumer'];meta=e['meta'];cases=[]
e['cp'].uuid=__import__('uuid')
def passed(name):cases.append({'name':name,'status':'PASS'})
def reject(name,call):
    try:call()
    except (ValueError,KeyError,TypeError,AttributeError):passed(name)
    else:raise AssertionError(name+'_accepted')
class CWindow:
    def __init__(self,worker):self.closed=False
    def check(self):need(not self.closed,'SYNTHETIC_C_CLOSED')
    def close(self):self.closed=True
control=types.SimpleNamespace(__file__='EXPLICIT_SOURCE_C_NATIVE_WINDOW_SEAM',Window=CWindow)
real_import=m.importlib.import_module
m.importlib.import_module=lambda name:control if name=='qf_d_ft2026_8_parent_control_window_actual186_v2' else real_import(name)
m.read_source=lambda *a:b'pass'
# Constructor's import uses the original helper locally; code qualification
# itself was checked in R5. These are constructor control-flow seams only.
from qf_typed_engine_r1 import source
source_read=source.read_source;source.read_source=lambda *a:b'pass'
native_source.klass=lambda *a:None
old_checked=m.checked_function;m.checked_function=lambda *a:None
# bind/dependency uses real original source, not the native read seam.
real_dependencies=m.MetadataWindow.dependencies
m.MetadataWindow.qualify=lambda self:None
m.loaded.instance=lambda *a:None
with tempfile.TemporaryDirectory(prefix='typed-metadata-window-') as directory:
    cp=meta.MetadataCheckpoint(Path(directory),e['scope'],lambda:None)
    scope_hash=cp.scope_hash;now=datetime.now(timezone.utc).isoformat()
    before=dict(scope_sha256=scope_hash,business_day='2026-10-14',volume_id='SYNTHETIC_VOL',
        current_stock_lower_bytes=1000,current_stock_upper_bytes=1200,daily_net_growth_upper_bytes=200,
        observed_at=now,source_sample_sha256='d'*64)
    sample=dict(schema='typed_finite_project_pre_effect_sample_v3',scope_sha256=scope_hash,
        day_usage=copy.deepcopy(before))
    ref=cp.immutable('sample',sample)
    decision=dict(original_sample_sha256=ref['sha256'],typed_metadata_effects=dict(schema=m.SCHEMA,
        max_effects=m.MAX_EFFECTS,max_record_bytes=m.MAX_RECORD,reservation_bytes=m.RESERVATION))
    dref=cp.immutable('decision',decision)
    state,head=cp.load();state['reservations']['TASK']=dict(status='STARTED',claim_id='CLAIM',generation='GEN',
        request=dict(persistent_growth_bound_bytes=107118592),decision=dref)
    cp.commit(state,head,{'SYNTHETIC_INITIALIZATION':True},'SYNTHETIC_START')
    import threading
    worker=types.SimpleNamespace(node_id='NODE',_runtime_instance_id='GEN',_runtime_source_hash='a'*64,
        _research_d_state_lock=threading.RLock())
    @contextlib.contextmanager
    def metadata_guard(task_id):
        yield dict(metadata_only=True,new_execution_permission=False,live_lease_issued=False)
    io_state=types.SimpleNamespace(worker=worker,checkpoint=cp,scope_hash=scope_hash,
        active=None,_task=None,owner=types.SimpleNamespace(metadata_guard=metadata_guard))
    worker._research_d_io=io_state
    acquisition=dict(stage='COMPLETE',native={},usage=copy.deepcopy(before),day={},canonical={},owned={},queues={},at=now)
    wire=dict(d_project_net_growth_bytes=200,d_retained_growth_reservation_bytes=107118592,
        ram_available_bytes=4*1024**3,ram_total_bytes=8*1024**3,d_free_bytes=30*1024**3,temporary_peak_bytes=107118592)
    requests=[]
    m.resources.acquire=lambda actor,**kw:(requests.append(kw) or copy.deepcopy(acquisition))
    m.resources.project=lambda *a,**kw:copy.deepcopy(wire)
    # bind() no effect is performed at construction. Its unchanged dependency
    # bodies/actual CP binding are separately exercised in metadata_effects.
    original_bind=m.MetadataWindow.bind;m.MetadataWindow.bind=lambda self:None
    value=m.MetadataWindow(io_state,'TASK');value.check()
    assert requests==[{'metadata_task_id':'TASK'}] and value.count==0
    value.close();passed('actual_constructor_metadata_resource_port_before_any_effect')
    for key,bad in [('d_project_net_growth_bytes',2_000_000_000),('ram_available_bytes',1024),
                    ('d_free_bytes',1024)]:
        old=wire[key];wire[key]=bad
        reject('constructor_'+key+'_budget_or_headroom_refuses',lambda:m.MetadataWindow(io_state,'TASK'))
        wire[key]=old
        assert worker._research_d_state_lock.acquire(blocking=False);worker._research_d_state_lock.release()
    old=acquisition['stage'];acquisition['stage']='CANONICAL_UNKNOWN'
    reject('constructor_partial_resource_not_zero',lambda:m.MetadataWindow(io_state,'TASK'));acquisition['stage']=old
    old=acquisition['usage']['current_stock_upper_bytes'];acquisition['usage']['current_stock_upper_bytes']=107118592
    reject('constructor_no_remaining_numeric_reservation_room',lambda:m.MetadataWindow(io_state,'TASK'))
    acquisition['usage']['current_stock_upper_bytes']=old
    old=acquisition['usage']['business_day'];acquisition['usage']['business_day']='2026-10-15'
    reject('constructor_old_day_not_current_budget',lambda:m.MetadataWindow(io_state,'TASK'));acquisition['usage']['business_day']=old
    value=m.MetadataWindow(io_state,'TASK');worker._runtime_source_hash='b'*64
    reject('metadata_window_same_instance_source_changes',value.check);worker._runtime_source_hash='a'*64;value.close()
    value=m.MetadataWindow(io_state,'TASK');value.tick-=m.MAX_SECONDS+1
    reject('metadata_window_finite_clock_exceeded',value.check);value.close()
    old=state['reservations']['TASK']['decision'];state['reservations']['TASK']['decision']={'path':dref['path'],'sha256':'0'*64}
    actual_state,actual_head=cp.load();actual_state['reservations']['TASK']['decision']=state['reservations']['TASK']['decision']
    cp.commit(actual_state,actual_head,{'SYNTHETIC_CORRUPT_DECISION':True},'SYNTHETIC_CORRUPT')
    reject('constructor_corrupt_or_legacy_decision_no_new_effect',lambda:m.MetadataWindow(io_state,'TASK'))
m.MetadataWindow.bind=original_bind;m.checked_function=old_checked;source.read_source=source_read
print(json.dumps(dict(schema='typed_metadata_window_constructor_author_r6',tests=len(cases),cases=cases,
 original_CP_reads_on_scratch=True,seams=['loaded source qualifier','native C window','all11/P/actor/API resource facts'],
 native=False,Provider=False,production=False,actual_resource_or_grant=False,independent_review=False),indent=2))
