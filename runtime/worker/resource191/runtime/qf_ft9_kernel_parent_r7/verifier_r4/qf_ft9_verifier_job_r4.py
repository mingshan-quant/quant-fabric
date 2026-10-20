"""Actual fixed verifier -> original Engine2 Job -> bounded pipes -> original CP.

This entry consumes an already STARTED finite D window; it grants nothing.
Old FT9 CLI guards remain. Pure verifier output is an arithmetic candidate,
never authentication of Backtesting output, resource approval or settlement.
"""
from copy import deepcopy
import builtins
import importlib
import os
from pathlib import PureWindowsPath
import subprocess
import threading
import time
import types
import sys
from . import qf_ft9_verifier_model_r4 as model
from .ft9_parent_r3 import qf_ft9_parent_verifier_r3 as parent

PARENT_SHA='317b86c6161bfc4f1c09bdc8a15606501146d61961b21dad30fb4d0fb007ad2f'
RUNTIME_SHA='6d95cd8004589c54a3ed24781fb0e1a9a410bef75688db64e7f1a15acbbb6bba'
PHASE_SHA='9dea845af9a773940aa2564662901b03baf599321ab692fb5bcff55a956d9454'
WINDOW_SHA='154be9fc0020597b1441cc143d571beb17def6eae2b3c4943e540192e8384c48'
MAX_SECONDS=120
CLEANUP_SECONDS=2.0
_SEAL=object()

class Prepared:
 def __init__(self,worker,task,io,window,route,command,seal):
  model.need(seal is _SEAL,'CONTEXT')
  self.worker,self.task,self.io,self.window=worker,deepcopy(task),io,window
  self.route,self.command,self.seal,self.used=deepcopy(route),deepcopy(command),seal,False

def modules():
 from qf_typed_engine_r1 import binding
 from qf_typed_engine_r1.source import checked_function,read_source
 from qf_typed_migration_r2 import runtime_binding,phase,finite_execution,loaded
 read_source(runtime_binding.__file__,RUNTIME_SHA)
 for name in ('modules','resolve'):checked_function(runtime_binding,RUNTIME_SHA,name)
 read_source(phase.__file__,PHASE_SHA);read_source(finite_execution.__file__,WINDOW_SHA)
 for own in (sys.modules[__name__],model,parent):loaded.module(own)
 # Qualified current typed modules use their original immutable source index.
 loaded.module(runtime_binding);loaded.module(phase);loaded.module(finite_execution)
 checked_function(parent,PARENT_SHA,'command');checked_function(parent,PARENT_SHA,'physical_read')
 return binding,runtime_binding,phase,finite_execution,loaded

def prepare(worker,task):
 """Source-owned READY acquisition; no user-provided runtime/argv/env paths."""
 binding,runtime,phase,finite,loaded=modules()
 io=getattr(worker,'_research_d_io',None)
 model.need(io is not None and io.worker is worker and io._task==task,'CLAIM_CHANGED')
 window=getattr(io,'_typed_window',None)
 model.need(type(window) is finite.Window,'STARTED_REQUIRED');loaded.instance(window,finite,'Window')
 window.budget_check()
 route=runtime.resolve(worker,io,task)
 # Fixed source-owned index. Every body is physically re-read by R3 command.
 manifest={'files':[{'path':'ft9_verifier_r2/'+leaf,'sha256':pin} for leaf,pin in parent.PINS.items()]+[
   {'path':'FT9_PURE_BOOTSTRAP.source.txt','sha256':parent.BOOTSTRAP_SHA}]}
 command=parent.command(route,manifest)
 # Win32 limit counts UTF-16 code units including quoted command and final NUL.
 model.need(len(subprocess.list2cmdline(command['argv']).encode('utf-16-le'))//2+1<=32767,'JSON_BOUND')
 window.budget_check();modules()
 return Prepared(worker,task,io,window,route,command,_SEAL)

def counted_writers(prepared):
 """Actual finite-window wrappers, not two matching absent dictionary keys."""
 from qf_typed_engine_r1.source import read_source,nested,checked_method
 from qf_typed_migration_r2 import finite_execution as finite
 window=prepared.window;cp=prepared.io.checkpoint
 checkpoint=importlib.import_module('qf_d_storage.checkpoint')
 code=compile(read_source(finite.__file__,WINDOW_SHA),finite.__file__,'exec',dont_inherit=True)
 model.need(type(window.writer_hooks) is dict and type(window.original_writers) is dict,'INTENT_CHANGED')
 for name in ('commit','immutable'):
  expected=window.writer_hooks.get(name)
  model.need(expected is not None and type(expected) is types.MethodType and expected.__self__ is cp and
             vars(cp).get(name) is expected,'INTENT_CHANGED')
  fn=expected.__func__
  original=window.original_writers.get(name)
  original_fn=checked_method(checkpoint,finite.CP_SHA,'Checkpoint',name)
  model.need(type(original) is types.MethodType and original.__self__ is cp and original.__func__ is original_fn and original_fn.__builtins__ is vars(builtins),'INTENT_CHANGED')
  model.need(type(fn) is types.FunctionType and fn.__globals__ is vars(finite) and fn.__builtins__ is vars(builtins) and
             fn.__code__==nested(code,'Window','bind_CP_writers','counted_'+name) and
             fn.__defaults__ is None and fn.__kwdefaults__ is None and fn.__closure__ is not None,'INTENT_CHANGED')
  cells={key:cell.cell_contents for key,cell in zip(fn.__code__.co_freevars,fn.__closure__)}
  model.need(set(cells)=={'cp','window',name} and cells['cp'] is cp and cells['window'] is window and cells[name] is original,'INTENT_CHANGED')
 return True

def commit_marker(prepared,identity,intent_sha=None,outcome=None):
 window=prepared.window;window.budget_check();cp=prepared.io.checkpoint
 counted_writers(prepared)
 with cp.owned() as boundary:
  state,head=cp.load()
  if intent_sha is None:next_state,marker_sha=model.intent(state,boundary,prepared.task,identity)
  else:next_state=model.terminal(state,boundary,prepared.task,intent_sha,outcome);marker_sha=intent_sha
  cp.commit(next_state,head,boundary,'ft9-verifier-r4:'+prepared.task['task_id'])
 counted_writers(prepared);window.budget_check()
 return marker_sha

def environment():
 # Pure verifier has no application environment, task secrets or PYTHONPATH.
 root=os.environ.get('SystemRoot')
 model.need(type(root) is str and PureWindowsPath(root).is_absolute() and '..' not in PureWindowsPath(root).parts,'CONTEXT')
 return {'SystemRoot':root,'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1'}

def run(prepared,request_bytes,execution_window):
 """One attempt. No arbitrary command, callback, timeout or environment input."""
 model.need(type(prepared) is Prepared and prepared.seal is _SEAL and not prepared.used,'REPLAY_FORBIDDEN')
 modules();prepared.window.budget_check()
 model.need(prepared.worker._research_d_io is prepared.io and prepared.io._task==prepared.task and prepared.io._typed_window is prepared.window,'CLAIM_CHANGED')
 # Reacquire the source-owned route; mutable Prepared fields never choose argv.
 fresh=prepare(prepared.worker,prepared.task)
 model.need(fresh.io is prepared.io and fresh.window is prepared.window and fresh.route==prepared.route and fresh.command==prepared.command,'CLAIM_CHANGED')
 # Source READY reads precede the original five-second authenticated guard.
 binding,_,phase_module,_,_=modules()
 engine=importlib.import_module('qf_deterministic_preengine')
 from qf_typed_engine_r1.source import checked_function
 checked_function(engine,binding.ENGINE_SHA,'prepare_launch_guard')
 guard=engine.prepare_launch_guard(prepared.worker,prepared.task['task_id'],prepared.task['params'])
 binding.engine(guard);budget=engine.engine2_budget(guard)
 phase=phase_module.RunningPhase(prepared.worker,guard);phase.check()
 expected=model.context(prepared.task,budget,prepared.route['ready_sha256'],model.digest(prepared.window.plan))
 identity=model.request(request_bytes,prepared.task,expected,execution_window)
 prepared.used=True  # Failure before/within durable intent cannot reuse this object.
 intent_sha=commit_marker(prepared,identity)
 scope=None;proc=None;threads=[];failure=None;result=None;outcome=None
 started=time.monotonic();buffers=[bytearray(),bytearray()];limits=[model.MAX_OUTPUT+1,256*1024]
 io_errors=[];overflow=threading.Event();input_done=threading.Event()
 def pump(stream,index):
  try:
   while True:
    chunk=stream.read(8192)
    if not chunk:break
    room=limits[index]-len(buffers[index]);buffers[index].extend(chunk[:max(0,room)])
    if len(chunk)>room:overflow.set();break
  except Exception:io_errors.append('PIPE_READ')
  finally:
   try:stream.close()
   except Exception:io_errors.append('PIPE_CLOSE')
 def feed():
  try:
   view=memoryview(request_bytes)
   for offset in range(0,len(view),8192):
    chunk=view[offset:offset+8192]
    if proc.stdin.write(chunk)!=len(chunk):raise OSError('short_stdin')
   proc.stdin.flush()
  except Exception:io_errors.append('PIPE_WRITE')
  finally:
   try:proc.stdin.close()
   except Exception:io_errors.append('PIPE_CLOSE')
   input_done.set()
 try:
  jobs=binding.jobs(guard);phase.check();guard()
  scope=jobs.ProcessScope(engine2_guard=guard)
  phase.check();guard()
  proc=scope.launch(fresh.command['argv'],before_launch=guard,cwd=fresh.command['cwd'],env=environment(),
   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,shell=False,bufsize=0)
  for fn,args in ((pump,(proc.stdout,0)),(pump,(proc.stderr,1)),(feed,())):
   thread=threading.Thread(target=fn,args=args,daemon=True);threads.append(thread);thread.start()
  while proc.poll() is None:
   phase.check()
   if overflow.is_set():raise ValueError('ft9_verifier_parent:OUTPUT_FRAME')
   if io_errors:raise ValueError('ft9_verifier_parent:OUTPUT_FRAME')
   if time.monotonic()-started>=MAX_SECONDS:raise TimeoutError()
   time.sleep(.02)
 except BaseException as exc:failure=exc
 finally:
  cleanup_deadline=time.monotonic()+CLEANUP_SECONDS;receipt=None
  if scope is not None:
   try:receipt=scope.finish(timeout=max(0,cleanup_deadline-time.monotonic()))
   except BaseException as exc:
    if failure is None:failure=exc
  for thread in threads:
   # start() may have failed before a native thread was created. The original
   # failure remains primary; do not mask it by joining an unstarted object.
   if thread.ident is None:continue
   try:thread.join(max(0,cleanup_deadline-time.monotonic()))
   except BaseException as exc:
    if failure is None:failure=exc
  if threads and (any(t.is_alive() for t in threads) or not input_done.is_set() or io_errors or overflow.is_set()):
   if failure is None:failure=ValueError('ft9_verifier_parent:OUTPUT_FRAME')
  result=dict(schema='typed_FT9_verifier_process_r4',returncode=None if proc is None else proc.poll(),
   elapsed_seconds=time.monotonic()-started,timeout=isinstance(failure,TimeoutError),
   stdout_bytes=len(buffers[0]),stdout_sha256=model.sha(bytes(buffers[0])),
   stderr_bytes=len(buffers[1]),stderr_sha256=model.sha(bytes(buffers[1])),raw_stderr_exported=False,
   input_fully_sent=input_done.is_set() and 'PIPE_WRITE' not in io_errors,
   pipe_threads_closed=all(not t.is_alive() for t in threads),tree_exit_confirmed=False,job_close_confirmed=False,
   request_sha256=identity['request_sha256'],automatic_retry=False,refund=False)
  if receipt is not None:
   result['tree_exit_confirmed']=receipt.get('tree_exit_confirmed') is True
   result['job_close_confirmed']=receipt.get('close_succeeded') is True
  if not(result['tree_exit_confirmed'] and result['job_close_confirmed']) and failure is None:
   failure=ValueError('ft9_verifier_parent:OUTPUT_FRAME')
 try:
  if failure is None:
   phase.check();modules();prepared.window.budget_check()
   outcome=model.output(bytes(buffers[0]),result['returncode'],identity)
   if outcome['state']=='REFUSED':failure=ValueError('ft9_verifier_parent:CHILD_REFUSED')
  marker_outcome=dict(state='UNKNOWN' if failure is not None and outcome is None else outcome['state'],process=result)
  if outcome is not None:marker_outcome['output_sha256']=outcome['output_sha256']
  commit_marker(prepared,identity,intent_sha,marker_outcome)
 except BaseException as exc:
  if failure is None:failure=exc
  result['terminal_marker_committed']=False
 else:result['terminal_marker_committed']=True
 if failure is not None:
  prepared.window.failure(failure)
  try:
   failure.process_result=result
   code='UNMAPPED'
   if isinstance(failure,ValueError) and len(failure.args)==1 and type(failure.args[0]) is str:
    text=failure.args[0]
    if text.startswith('ft9_verifier_parent:') and text.split(':',1)[1] in model.CODES:code=text.split(':',1)[1]
   failure.ft9_verifier_failure=dict(schema='bounded_FT9_verifier_parent_failure_r4',stage='JOB_OR_TERMINAL',
    predicate=code,exception_class=type(failure).__name__ if type(failure).__name__ in ('ValueError','OSError','TimeoutError','RuntimeError') else 'OTHER',
    first_failure_preserved=True,raw_error_exported=False,process=result,automatic_retry=False,refund=False)
  except Exception:pass
  raise failure
 return dict(schema='typed_FT9_verifier_parent_return_r4',candidate=outcome['candidate'],process=result,
  original_reservation_status='STARTED',old_charge_released=False,refund=False,automatic_retry=False,
  resource_qualification=False,execution_eligible=False,economic_admission=False)
