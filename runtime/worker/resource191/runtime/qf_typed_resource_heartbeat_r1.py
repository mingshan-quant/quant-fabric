"""One Worker-owned readonly acquisition; heartbeat and renewal never join it.

No sampler dictionaries/callbacks/paths enter this API. Successful resources
are the currenteligible v5 same-cut projection with original CP/day charges, unchanged. No grant,
initialization, checkpoint write or new canonical store is created here.
"""
from copy import deepcopy
from datetime import datetime,timezone
import importlib
import ast
import json
import math
import threading
import time
import types

RESOURCE_SHA='1bc8e2209884d0b227f98ead401fe6a2a3a4c9db1548b7125516ba348a256cad'
CURRENT_SHA='f1250c90bfe7f447a840e8ceb80c67eb935c9adab1bf47c24d6e1332019f65f7'
FIELD='_typed_resource_heartbeat_r1'
_SLOT_LOCK=threading.Lock()
MAX_QUEUE=8
MAX_READ_SECONDS=85
MAX_AGE_SECONDS=85
CUSTODY_CODES=frozenset(('CALLBACK_AFTER_RELEASE', 'CALLBACK_ACCOUNTING', 'RELEASE_NOT_DRAINED', 'CLIENT_CLASS', 'CLIENT_LOADED_METHOD', 'CLIENT_PUBLICATION_CHANGED', 'CLIENT_SHAPE', 'CLIENT_SOURCE', 'CLIENT_TRANSPORT_GLOBALS', 'GENERATION_UNAVAILABLE', 'INSTANCE_CUSTODY', 'READER_ACCOUNTING', 'RETIRING', 'SNAPSHOT_IDENTITY', 'STATE_IDENTITY', 'WORKER_CLASS', 'WORKER_PHYSICAL_SOURCE', 'WORKER_SOURCE_BOUND', 'WORKER_SOURCE_CHANGED'))

class Bridge:
 __slots__=('worker','identity','lock','thread','value','finished','renewals','fault','generation')
 def __init__(self,worker):
  self.worker=worker;self.identity=identity(worker);self.lock=threading.Lock()
  self.thread=None;self.value=None;self.finished=None;self.renewals=[];self.fault=None;self.generation=None

def need(ok,code):
 if not ok:raise ValueError('resource_heartbeat_r1:'+code)

def identity(worker):
 return (worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)

def partial(worker,code,stage='HEARTBEAT_HANDOFF'):
 return dict(schema_version='worker_deterministic_resource_partial_v2',generation=worker._runtime_instance_id,
  stage=stage,predicate=code,exception_class='OTHER',first_failure_preserved=True,execution_eligible=False,
  d_project_net_growth_bytes=None,active_compute_processes=None,temporary_peak_bytes=None,
  old_charge_released=False,external_pending_complete=False,automatic_retry=False,raw_error_exported=False)

CUSTODY_SHA='9d2da32f1a4a41e17295ccebdd58bdd421a015d204bc3484ffc9e347eb771f55'

def custody():
 """Qualify the new source-owned generator and slot classes before use."""
 from qf_typed_engine_r1.source import read_source,nested
 from qf_typed_migration_r2 import loaded
 module=importlib.import_module('qf_resource_observer_custody_r6')
 raw=read_source(module.__file__,CUSTODY_SHA);compiled=compile(raw,module.__file__,'exec',dont_inherit=True)
 tree=ast.parse(raw)
 from qf_typed_migration_r2.native_source import constants
 constants(module,tree)
 for node in tree.body:
  if type(node) is ast.FunctionDef:
   loaded.function(vars(module).get(node.name),nested(compiled,node.name),node,module,compiled)
  elif type(node) is ast.ClassDef:
   klass=vars(module).get(node.name)
   need(type(klass) is type and klass.__bases__==(object,),'CUSTODY_CLASS_CHANGED')
   methods=[n for n in node.body if type(n) is ast.FunctionDef]
   declaration=next(n for n in node.body if type(n) is ast.Assign and any(type(t) is ast.Name and t.id=='__slots__' for t in n.targets))
   slots=ast.literal_eval(declaration.value)
   need(klass.__slots__==slots and all(type(vars(klass).get(k)) is types.MemberDescriptorType for k in slots),'CUSTODY_SLOTS_CHANGED')
   expected={n.name for n in methods}|set(slots)|{'__slots__','__module__','__doc__'}
   expected|=set(vars(klass))&{'__firstlineno__','__static_attributes__'}
   need(set(vars(klass))==expected,'CUSTODY_CLASS_MEMBERS_CHANGED')
   for n in methods:loaded.function(vars(klass)[n.name],nested(compiled,node.name,n.name),n,module,compiled,klass=klass)
 return module

def producer():
 from qf_typed_engine_r1.source import read_source,checked_function
 custody()
 module=importlib.import_module('qf_typed_migration_r2.resources')
 read_source(module.__file__,RESOURCE_SHA)
 for name in ('original_reads','_acquire','acquire','project_v3','project','_produce','produce','_transport_predicate'):checked_function(module,RESOURCE_SHA,name)
 return module

def bounded_clone(value):
 """No arbitrary deepcopy methods or unbounded queue payloads."""
 nodes=0;size=0;active=set()
 def visit(item,depth):
  nonlocal nodes,size
  nodes+=1;size+=8;need(nodes<=8192 and depth<=16 and size<=256*1024,'RENEWAL_PAYLOAD_BOUND')
  kind=type(item)
  if kind in (dict,list):
   need(id(item) not in active,'RENEWAL_PAYLOAD_BOUND');active.add(id(item))
   if kind is dict:
    need(all(type(k) is str for k in item),'RENEWAL_PAYLOAD_BOUND')
    size+=sum(6*len(k.encode('utf-8'))+4 for k in item);need(size<=256*1024,'RENEWAL_PAYLOAD_BOUND')
    result={k:visit(v,depth+1) for k,v in item.items()}
   else:result=[visit(v,depth+1) for v in item]
   active.remove(id(item));return result
  if kind is str:size+=6*len(item.encode('utf-8'))+2;need(size<=256*1024,'RENEWAL_PAYLOAD_BOUND');return item
  if kind is int:need(item.bit_length()<=4096,'RENEWAL_PAYLOAD_BOUND');size+=item.bit_length()+4;need(size<=256*1024,'RENEWAL_PAYLOAD_BOUND');return item
  if kind is float:need(math.isfinite(item),'RENEWAL_PAYLOAD_BOUND');size+=32;need(size<=256*1024,'RENEWAL_PAYLOAD_BOUND');return item
  need(item is None or kind is bool,'RENEWAL_PAYLOAD_BOUND');return item
 result=visit(value,0)
 need(len(json.dumps(result,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode('utf-8'))<=256*1024,'RENEWAL_PAYLOAD_BOUND')
 return result

def original_note(worker,io,reply,payload):
 from qf_typed_engine_r1.source import read_source,checked_function
 current=importlib.import_module('qf_typed_migration_r2.current')
 read_source(current.__file__,CURRENT_SHA);checked_function(current,CURRENT_SHA,'sources');current.sources()
 need(getattr(worker,'_research_d_io',None) is io,'RENEWAL_IO_CHANGED')
 current.qualified_io(worker,io)
 expected=vars(current.live.LiveResearchDIO).get('note_original_lease_renewal')
 if expected is None:expected=current.original_io.ResearchDIO.note_original_lease_renewal
 bound=getattr(io,'note_original_lease_renewal',None)
 need(type(bound) is types.MethodType and bound.__self__ is io and bound.__func__ is expected,'RENEWAL_METHOD_CHANGED')
 return bound(reply,payload)

def slot(worker):
 # The small slot lock is never held across original producer/native/API reads.
 need(_SLOT_LOCK.acquire(blocking=False),'SLOT_BUSY')
 try:
  value=getattr(worker,FIELD,None)
  if value is None:value=Bridge(worker);setattr(worker,FIELD,value)
  need(type(value) is Bridge and value.worker is worker,'BRIDGE_CHANGED')
  need(value.identity==identity(worker),'RUNTIME_CHANGED')
  return value
 finally:_SLOT_LOCK.release()

def idle(worker):
 io=getattr(worker,'_research_d_io',None)
 handle=getattr(worker,'_instance_lock_handle',None)
 return getattr(worker,'_running',False) is True and handle is not None and getattr(handle,'closed',True) is False and io is not None and getattr(io,'_task',None) is None and not worker.config.get('current_task') and not worker._current_claim_context.get('claim_id')

def drain(bridge):
 """Original callbacks after custody released, in order; no fresh HTTP calls."""
 worker=bridge.worker;lock=worker._research_d_state_lock
 if not lock.acquire(blocking=False):return
 try:
  with bridge.lock:queued=bridge.renewals;bridge.renewals=[]
  for io,reply,payload in queued:
   try:original_note(worker,io,reply,payload)
   except Exception:
    with bridge.lock:
     if bridge.fault is None:bridge.fault='RENEWAL_CALLBACK_UNPROVEN'
   finally:custody().complete_callback(worker)
 finally:lock.release()

def acquire(bridge):
 worker=bridge.worker;started=time.monotonic();value=None;fault=None;transport=None
 c=None
 try:
  c=custody();begin,current,close=c.begin,c.current,c.close
  need(bridge.identity==identity(worker) and idle(worker),'OBSERVATION_IDLE_CHANGED')
  transport=begin(worker)
  value=producer().produce(worker,transport)
  if value.get('schema_version') in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5','worker_deterministic_resources_v6_finite_namespace'):need(current(transport),'TRANSPORT_GENERATION_CHANGED')
  need(type(value) is dict,'PRODUCER_SHAPE')
  need(0<=time.monotonic()-started<=MAX_READ_SECONDS,'READ_WINDOW_EXCEEDED')
  need(bridge.identity==identity(worker) and idle(worker),'OBSERVATION_IDLE_CHANGED')
 except Exception as error:
  code='PRODUCER_SOURCE_OR_READ_UNPROVEN'
  if type(error) is ValueError and len(error.args)==1 and type(error.args[0]) is str:
   text=error.args[0]
   if text in ('resource_heartbeat_r1:OBSERVATION_IDLE_CHANGED','resource_heartbeat_r1:PRODUCER_SHAPE','resource_heartbeat_r1:READ_WINDOW_EXCEEDED','resource_heartbeat_r1:TRANSPORT_GENERATION_CHANGED'):
    code=text.split(':',1)[1]
   elif text.startswith('resource_observer_r6:') and text.split(':',1)[1] in CUSTODY_CODES:code='TRANSPORT_'+text.split(':',1)[1]
  value=partial(worker,code);fault=None if code=='TRANSPORT_GENERATION_CHANGED' else code
 finally:
  # Reader custody lasts through the complete producer and original callback
  # drain. Instance retirement also waits the thread itself, not just this token.
  try:drain(bridge)
  except Exception:
   if value is None or value.get('schema_version') in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5','worker_deterministic_resources_v6_finite_namespace'):value=partial(worker,'RENEWAL_CALLBACK_UNPROVEN')
   if fault is None:fault='RENEWAL_CALLBACK_UNPROVEN'
  generation=None if transport is None else transport.generation
  if transport is not None:
   try:close(transport)
   except Exception:
    if value is None or value.get('schema_version') in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5','worker_deterministic_resources_v6_finite_namespace'):value=partial(worker,'OBSERVER_CLOSE_UNPROVEN')
    if fault is None:fault='OBSERVER_CLOSE_UNPROVEN'
  with bridge.lock:
   bridge.value=deepcopy(value);bridge.finished=time.monotonic();bridge.generation=generation
   if bridge.fault is None and fault is not None:bridge.fault=fault


def projection(worker):
 """Bounded handoff called inside the ORIGINAL heartbeat payload construction.

 Only idle source custody may initiate a scan. At most one scan per Worker is
 alive. No timeout starts a replacement thread: native IO cannot be preempted
 by Python. Late return is UNKNOWN; original producer also enforces85s.
 """
 try:
  c=custody();retiring,generation_current=c.retiring,c.generation_current
  if retiring(worker):return partial(worker,'OBSERVER_RETIRING')
  if getattr(worker,'_research_d_io',None) is None:
   return partial(worker,'ORIGINAL_IO_NOT_ATTACHED_EXISTING_METADATA_REQUIRED','IO_RECOVERY')
  bridge=slot(worker)
 except (ValueError,AttributeError,ImportError,OSError):return partial(worker,'BRIDGE_UNAVAILABLE')
 drain(bridge)
 now=time.monotonic()
 with bridge.lock:
  if bridge.fault is not None:result=partial(worker,bridge.fault)
  elif bridge.renewals:result=partial(worker,'RENEWAL_HANDOFF_PENDING')
  elif bridge.value is None:result=partial(worker,'PRODUCER_NOT_YET_OBSERVED')
  elif bridge.finished is None or now<bridge.finished or now-bridge.finished>MAX_AGE_SECONDS:result=partial(worker,'RESOURCE_CACHE_STALE')
  else:
   result=deepcopy(bridge.value)
   if result.get('schema_version') in ('worker_deterministic_resources_v3','worker_deterministic_resources_v5','worker_deterministic_resources_v6_finite_namespace'):
    if bridge.generation is None or not generation_current(worker,bridge.generation):result=partial(worker,'TRANSPORT_GENERATION_CHANGED')
    if result.get('generation')!=bridge.identity[1] or result.get('source_identity')!=bridge.identity[2]:result=partial(worker,'RESOURCE_RUNTIME_CHANGED')
    try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(result['observed_utc'].replace('Z','+00:00'))).total_seconds()
    except (ValueError,TypeError,KeyError):age=-1
    if not 0<=age<=MAX_AGE_SECONDS:result=partial(worker,'RESOURCE_OBSERVATION_STALE')
  running=bridge.thread is not None and bridge.thread.is_alive()
  # This is normal periodic observation, not a retry of a failed task/claim.
  if not running and idle(worker) and not retiring(worker):
   bridge.thread=threading.Thread(target=acquire,args=(bridge,),name='original-resource-readonly',daemon=True)
   bridge.thread.start()
 return result

def note_renewal(worker,io,reply,payload):
 """Preserve original lease callback, never wait for an85s observation lock.

 Exact original replies stay private, max8, without another API request. The
 original callback still validates binding; queue overflow becomes UNKNOWN,
 never a silently dropped renewal or resource success.
 """
 bridge=slot(worker)
 # Every reply enters the same FIFO before any drain. A newer direct reply
 # cannot jump ahead of replies retained while the original custody was busy.
 try:saved_reply=bounded_clone(reply);saved_payload=bounded_clone(payload)
 except Exception:
  with bridge.lock:
   if bridge.fault is None:bridge.fault='RENEWAL_PAYLOAD_BOUND'
  raise ValueError('resource_heartbeat_r1:RENEWAL_PAYLOAD_BOUND') from None
 c=custody();c.retain_callback(worker);queued=False
 try:
  with bridge.lock:
   if len(bridge.renewals)>=MAX_QUEUE:
    if bridge.fault is None:bridge.fault='RENEWAL_QUEUE_BOUND'
    raise ValueError('resource_heartbeat_r1:RENEWAL_QUEUE_BOUND')
   bridge.renewals.append((io,saved_reply,saved_payload));queued=True
 finally:
  if not queued:c.complete_callback(worker)
 drain(bridge)
 with bridge.lock:
  if bridge.fault in ('RENEWAL_QUEUE_BOUND','RENEWAL_CALLBACK_UNPROVEN'):
   raise ValueError('resource_heartbeat_r1:'+bridge.fault)
 return None


def retire_and_drain(worker, *, final=False):
 """Source-fixed maintenance/release call; never called by heartbeat/lease.

 Native reads cannot be cancelled. An unclosed observer/heartbeat or callback
 refuses instance release. Whole-process supervisor termination remains the
 original recovery route; no thread replacement or hidden queue deletion.
 """
 c=custody();retire,drained=c.retire,c.drained
 retire(worker)
 deadline=time.monotonic()+MAX_READ_SECONDS+2
 while True:
  bridge=getattr(worker,FIELD,None)
  if bridge is not None:
   need(type(bridge) is Bridge and bridge.worker is worker,'BRIDGE_CHANGED')
   drain(bridge)
   with bridge.lock:
    observer_alive=bridge.thread is not None and bridge.thread.is_alive()
    queue_pending=bool(bridge.renewals)
    callback_bad=bridge.fault in ('RENEWAL_QUEUE_BOUND','RENEWAL_CALLBACK_UNPROVEN','RENEWAL_PAYLOAD_BOUND')
  else:observer_alive=False;queue_pending=False;callback_bad=False
  heartbeat=getattr(worker,'_heartbeat_thread',None)
  heartbeat_alive=final and heartbeat is not None and heartbeat.is_alive()
  need(not callback_bad,'RETIRE_CALLBACK_UNPROVEN')
  if drained(worker) and not observer_alive and not queue_pending and not heartbeat_alive:
   if final:
    need(getattr(worker,'_running',False) is False,'RETIRE_RUNNING_REQUIRED')
    c.seal_release(worker)
   return
  need(time.monotonic()<deadline,'RETIRE_DRAIN_BOUND')
  time.sleep(.01)
