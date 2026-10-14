"""Source-owned publication epochs and private transport generations.

Only counter/field publication is locked. No original HTTP/native/file work is
performed under LOCK. The accepted original ApiClient's request methods are
source-qualified; this immutable proxy owns their six configuration fields
through the complete acquisition. Source-owned publishers replace clients and
never mutate SSLContext configuration. This is not a foreign-writer proof.
"""
import ast
import builtins
import contextlib
import hashlib
import os
from pathlib import Path
import stat
import sys
import threading
import types
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import json

FIELD='_resource_observer_generation_r6'
LOCK=threading.RLock()
SEAL=object()
CLIENT_SOURCE_SHA='309283f7039e6db4ee3dcd328cf1fe1952b5876197f80f3169505821b78cbe76'
FIELDS=('base_url','token','logger','default_timeout','ca_file','ssl_context')
METHODS=('open','_request','post','get')

def need(ok,code):
 if not ok:raise ValueError('resource_observer_r6:'+code)

class State:
 __slots__=('worker','epoch','publishers','retiring','readers','callbacks','release_closed','seal')
 def __init__(self,worker):
  self.worker=worker;self.epoch=0;self.publishers=0;self.retiring=False;self.readers=0;self.callbacks=0;self.release_closed=False;self.seal=SEAL

def state(worker):
 value=getattr(worker,FIELD,None)
 if value is None:value=State(worker);setattr(worker,FIELD,value)
 need(type(value) is State and value.worker is worker and value.seal is SEAL,'STATE_IDENTITY')
 return value

@contextlib.contextmanager
def publication(worker):
 with LOCK:
  s=state(worker);need(not s.retiring,'RETIRING');s.publishers+=1;s.epoch+=1
 try:yield
 finally:
  with LOCK:s.epoch+=1;s.publishers-=1

def code_shape(code):
 return (code.co_code,tuple(code_shape(c) if type(c) is types.CodeType else c for c in code.co_consts),
  code.co_names,code.co_varnames,code.co_freevars,code.co_cellvars,code.co_argcount,
  code.co_posonlyargcount,code.co_kwonlyargcount,code.co_flags,code.co_exceptiontable)

def qualified_client(worker):
 """Read actual loaded Worker source; class body retains the exact 190 ABI.

 The new composed Worker has its own runtime SHA. Only the exact ApiClient
 body is reused: source namespace/line shifts do not require an old Worker pin.
 """
 module=sys.modules.get(type(worker).__module__)
 need(module is not None and type(worker) is vars(module).get('LocalWorker'),'WORKER_CLASS')
 path=Path(module.__file__)
 need(path.is_absolute() and path.resolve(strict=True)==path,'WORKER_PHYSICAL_SOURCE')
 for p in (path,*path.parents):
  info=p.lstat();need(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400,'WORKER_PHYSICAL_SOURCE')
 shape=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
 before=path.stat();need(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and 0<before.st_size<=1048576,'WORKER_SOURCE_BOUND')
 with path.open('rb') as stream:
  need(shape(os.fstat(stream.fileno()))==shape(before),'WORKER_SOURCE_CHANGED')
  raw=stream.read(1048577);need(shape(os.fstat(stream.fileno()))==shape(before),'WORKER_SOURCE_CHANGED')
 need(len(raw)==before.st_size and shape(path.stat())==shape(before) and hashlib.sha256(raw).hexdigest()==worker._runtime_source_hash,'WORKER_SOURCE_CHANGED')
 text=raw.decode('utf-8');tree=ast.parse(text)
 classes=[n for n in tree.body if type(n) is ast.ClassDef and n.name=='ApiClient']
 need(len(classes)==1,'CLIENT_SOURCE')
 source=ast.get_source_segment(text,classes[0])+'\n'
 need(hashlib.sha256(source.encode()).hexdigest()==CLIENT_SOURCE_SHA,'CLIENT_SOURCE')
 code=compile(raw,str(path),'exec',dont_inherit=True)
 declared=next(c for c in code.co_consts if type(c) is types.CodeType and c.co_name=='ApiClient')
 codes={c.co_name:c for c in declared.co_consts if type(c) is types.CodeType}
 klass=vars(module).get('ApiClient');client=worker.client
 need(type(klass) is type and klass.__bases__==(object,) and type(client) is klass,'CLIENT_CLASS')
 functions=[]
 for name in METHODS:
  fn=vars(klass).get(name)
  need(type(fn) is types.FunctionType and fn.__globals__ is vars(module) and not fn.__closure__ and
   code_shape(fn.__code__)==code_shape(codes[name]) and fn.__builtins__ is vars(builtins) and
   fn.__defaults__==((None,None,None) if name=='_request' else None) and fn.__kwdefaults__ is None,'CLIENT_LOADED_METHOD')
  functions.append(fn)
 need(all(vars(module).get(k) is v for k,v in {'urlopen':urlopen,'Request':Request,'HTTPError':HTTPError,'URLError':URLError,'json':json}.items()),'CLIENT_TRANSPORT_GLOBALS')
 fields=vars(client)
 need(set(fields)==set(FIELDS),'CLIENT_SHAPE')
 return client,tuple(fields[k] for k in FIELDS),tuple(functions)

class FrozenClient:
 __slots__=('_fields','_methods')
 def __init__(self,fields,methods):
  object.__setattr__(self,'_fields',fields);object.__setattr__(self,'_methods',methods)
 def __setattr__(self,key,value):raise ValueError('resource_observer_r6:IMMUTABLE_CLIENT')
 def __getattr__(self,key):
  if key in FIELDS:return self._fields[FIELDS.index(key)]
  raise AttributeError(key)
 def open(self,*args,**kwargs):return self._methods[0](self,*args,**kwargs)
 def _request(self,*args,**kwargs):return self._methods[1](self,*args,**kwargs)
 def post(self,*args,**kwargs):return self._methods[2](self,*args,**kwargs)
 def get(self,*args,**kwargs):return self._methods[3](self,*args,**kwargs)

class Snapshot:
 __slots__=('worker','generation','client','closed','seal')
 def __init__(self,worker,generation,client):
  self.worker=worker;self.generation=generation;self.client=client;self.closed=False;self.seal=SEAL

def begin(worker):
 # Source IO/AST compilation is outside the short publication lock.
 original,fields,methods=qualified_client(worker)
 with LOCK:
  s=state(worker);need(not s.retiring and s.publishers==0,'GENERATION_UNAVAILABLE')
  need(worker.client is original and tuple(vars(original)[k] for k in FIELDS)==fields,'CLIENT_PUBLICATION_CHANGED')
  need(worker._running is True and worker._instance_lock_handle is not None and worker._instance_lock_handle.closed is False,'INSTANCE_CUSTODY')
  s.readers+=1;return Snapshot(worker,s.epoch,FrozenClient(fields,methods))

def generation_current(worker,generation):
 with LOCK:
  s=state(worker)
  return not s.retiring and s.publishers==0 and s.epoch==generation and worker._running is True and worker._instance_lock_handle is not None and worker._instance_lock_handle.closed is False

def current(snapshot):
 need(type(snapshot) is Snapshot and snapshot.seal is SEAL and not snapshot.closed,'SNAPSHOT_IDENTITY')
 return generation_current(snapshot.worker,snapshot.generation)

def close(snapshot):
 need(type(snapshot) is Snapshot and snapshot.seal is SEAL and not snapshot.closed,'SNAPSHOT_IDENTITY')
 with LOCK:
  s=state(snapshot.worker);need(s.readers>0,'READER_ACCOUNTING');s.readers-=1;snapshot.closed=True

def retiring(worker):
 with LOCK:return state(worker).retiring

def retire(worker):
 with LOCK:
  s=state(worker)
  if not s.retiring:s.retiring=True;s.epoch+=1

def drained(worker):
 with LOCK:
  s=state(worker);return s.retiring and s.readers==0 and s.callbacks==0 and s.publishers==0


def retain_callback(worker):
    # Registered before the queue append. The count survives removing a batch
    # from the queue until its original callbacks actually finish.
    with LOCK:
        s=state(worker);need(not s.release_closed,'CALLBACK_AFTER_RELEASE')
        s.callbacks+=1

def complete_callback(worker):
    with LOCK:
        s=state(worker);need(s.callbacks>0,'CALLBACK_ACCOUNTING');s.callbacks-=1

def seal_release(worker):
    # With running=false and the original heartbeat/observer both exited, this
    # final short CAS blocks any late callback from crossing instance release.
    with LOCK:
        s=state(worker)
        need(s.retiring and s.readers==0 and s.callbacks==0 and s.publishers==0,'RELEASE_NOT_DRAINED')
        s.release_closed=True
