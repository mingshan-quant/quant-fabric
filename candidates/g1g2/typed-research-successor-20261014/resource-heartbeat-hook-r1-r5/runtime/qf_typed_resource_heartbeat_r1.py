"""One Worker-owned readonly acquisition; heartbeat and renewal never join it.

No sampler dictionaries/callbacks/paths enter this API. Successful resources
are the original pinned R3+CP2 produce(worker) result, unchanged. No grant,
initialization, checkpoint write or new canonical store is created here.
"""
from copy import deepcopy
from datetime import datetime,timezone
import importlib
import json
import math
import threading
import time
import types

RESOURCE_SHA='b6da0d25b5bc39f401a820db68cc50ddfaa314c02698e542ec3fa7eb4cde5019'
CURRENT_SHA='f6345ef56f65d085a998b504d0b33045d3a25dd64150f06d09f5167b6eb1d1fc'
FIELD='_typed_resource_heartbeat_r1'
_SLOT_LOCK=threading.Lock()
MAX_QUEUE=8
MAX_READ_SECONDS=85
MAX_AGE_SECONDS=85

class Bridge:
 __slots__=('worker','identity','lock','thread','value','finished','renewals','fault')
 def __init__(self,worker):
  self.worker=worker;self.identity=identity(worker);self.lock=threading.Lock()
  self.thread=None;self.value=None;self.finished=None;self.renewals=[];self.fault=None

def need(ok,code):
 if not ok:raise ValueError('resource_heartbeat_r1:'+code)

def identity(worker):
 return (worker.node_id,worker._runtime_instance_id,worker._runtime_source_hash)

def partial(worker,code,stage='HEARTBEAT_HANDOFF'):
 return dict(schema_version='worker_deterministic_resource_partial_v2',generation=worker._runtime_instance_id,
  stage=stage,predicate=code,exception_class='OTHER',first_failure_preserved=True,execution_eligible=False,
  d_project_net_growth_bytes=None,active_compute_processes=None,temporary_peak_bytes=None,
  old_charge_released=False,external_pending_complete=False,automatic_retry=False,raw_error_exported=False)

def producer():
 from qf_typed_engine_r1.source import read_source,checked_function
 module=importlib.import_module('qf_typed_migration_r2.resources')
 read_source(module.__file__,RESOURCE_SHA)
 for name in ('original_reads','acquire','project','produce'):checked_function(module,RESOURCE_SHA,name)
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
 if type(io) is not current.live.LiveResearchDIO:
  # Only the original exact private typed variant may share the same callback.
  from qf_typed_migration_r2 import io as typed_module,loaded
  loaded.module(typed_module);loaded.instance(io,typed_module,'TypedResearchDIO')
  need(type(io) is typed_module.TypedResearchDIO and typed_module.TypedResearchDIO.__bases__==(current.live.LiveResearchDIO,), 'RENEWAL_IO_CHANGED')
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
 finally:lock.release()

def acquire(bridge):
 worker=bridge.worker;started=time.monotonic();value=None;fault=None
 try:
  need(bridge.identity==identity(worker) and idle(worker),'OBSERVATION_IDLE_CHANGED')
  value=producer().produce(worker)
  need(type(value) is dict,'PRODUCER_SHAPE')
  need(0<=time.monotonic()-started<=MAX_READ_SECONDS,'READ_WINDOW_EXCEEDED')
  need(bridge.identity==identity(worker) and idle(worker),'OBSERVATION_IDLE_CHANGED')
 except Exception as error:
  code='PRODUCER_SOURCE_OR_READ_UNPROVEN'
  if type(error) is ValueError and len(error.args)==1 and type(error.args[0]) is str:
   text=error.args[0]
   if text in ('resource_heartbeat_r1:OBSERVATION_IDLE_CHANGED','resource_heartbeat_r1:PRODUCER_SHAPE','resource_heartbeat_r1:READ_WINDOW_EXCEEDED'):
    code=text.split(':',1)[1]
  value=partial(worker,code);fault=code
 finally:
  with bridge.lock:
   bridge.value=deepcopy(value);bridge.finished=time.monotonic()
   if bridge.fault is None and fault is not None:bridge.fault=fault
  drain(bridge)


def projection(worker):
 """Bounded handoff called inside the ORIGINAL heartbeat payload construction.

 Only idle source custody may initiate a scan. At most one scan per Worker is
 alive. No timeout starts a replacement thread: native IO cannot be preempted
 by Python. Late return is UNKNOWN; original producer also enforces85s.
 """
 try:bridge=slot(worker)
 except (ValueError,AttributeError):return partial(worker,'BRIDGE_UNAVAILABLE')
 drain(bridge)
 now=time.monotonic()
 with bridge.lock:
  if bridge.fault is not None:result=partial(worker,bridge.fault)
  elif bridge.renewals:result=partial(worker,'RENEWAL_HANDOFF_PENDING')
  elif bridge.value is None:result=partial(worker,'PRODUCER_NOT_YET_OBSERVED')
  elif bridge.finished is None or now<bridge.finished or now-bridge.finished>MAX_AGE_SECONDS:result=partial(worker,'RESOURCE_CACHE_STALE')
  else:
   result=deepcopy(bridge.value)
   if result.get('schema_version')=='worker_deterministic_resources_v3':
    if result.get('generation')!=bridge.identity[1] or result.get('source_identity')!=bridge.identity[2]:result=partial(worker,'RESOURCE_RUNTIME_CHANGED')
    try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(result['observed_utc'].replace('Z','+00:00'))).total_seconds()
    except (ValueError,TypeError,KeyError):age=-1
    if not 0<=age<=MAX_AGE_SECONDS:result=partial(worker,'RESOURCE_OBSERVATION_STALE')
  running=bridge.thread is not None and bridge.thread.is_alive()
  # This is normal periodic observation, not a retry of a failed task/claim.
  if not running and idle(worker):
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
 with bridge.lock:
  if len(bridge.renewals)>=MAX_QUEUE:
   if bridge.fault is None:bridge.fault='RENEWAL_QUEUE_BOUND'
   raise ValueError('resource_heartbeat_r1:RENEWAL_QUEUE_BOUND')
  bridge.renewals.append((io,saved_reply,saved_payload))
 drain(bridge)
 with bridge.lock:
  if bridge.fault in ('RENEWAL_QUEUE_BOUND','RENEWAL_CALLBACK_UNPROVEN'):
   raise ValueError('resource_heartbeat_r1:'+bridge.fault)
 return None
