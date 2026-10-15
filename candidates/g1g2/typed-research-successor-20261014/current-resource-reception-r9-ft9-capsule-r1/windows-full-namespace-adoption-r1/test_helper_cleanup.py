"""Narrow R1->R2 helper lifecycle tests. Only own tiny Python children/fakes."""
from contextlib import contextmanager
import importlib.util
import io
import json
from pathlib import Path
import sys
import threading

HERE=Path(__file__).absolute().parent
spec=importlib.util.spec_from_file_location('adoption_helper_forward',HERE/'adopt_namespace.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
cases=[]
def check(name,value):assert value,name;cases.append({'name':name,'status':'PASS'})

@contextmanager
def capture_process():
    original=a.subprocess.Popen;seen=[]
    def create(*args,**kw):
        p=original(*args,**kw);seen.append(p);return p
    a.subprocess.Popen=create
    try:yield seen
    finally:a.subprocess.Popen=original

for failing_reader in (1,2):
    starts=[0];original=threading.Thread.start
    def injected_start(thread):
        starts[0]+=1
        if starts[0]==failing_reader:raise RuntimeError('synthetic private reader startup error')
        return original(thread)
    with capture_process() as processes:
        threading.Thread.start=injected_start
        try:
            try:a.bounded_child([sys.executable,'-B','-c','import time;time.sleep(30)'])
            except a.Refusal as error:check('reader_start_'+str(failing_reader)+'_first_failure',error.code=='BACKEND_READER_START_UNPROVEN')
            else:raise AssertionError('injection did not fire')
        finally:threading.Thread.start=original
        p=processes[0]
        check('reader_start_'+str(failing_reader)+'_owned_child_reaped',p.poll() is not None)
        check('reader_start_'+str(failing_reader)+'_pipes_closed',p.stdout.closed and p.stderr.closed)

with capture_process() as processes:
    original=a.time.sleep
    def loop_failure(seconds):raise a.Refusal('OWN_SOURCE_LOOP_SENTINEL')
    a.time.sleep=loop_failure
    try:
        try:a.bounded_child([sys.executable,'-B','-c','import time;time.sleep(30)'])
        except a.Refusal as error:check('loop_failure_primary_preserved',error.code=='OWN_SOURCE_LOOP_SENTINEL')
        else:raise AssertionError('loop injection did not fire')
    finally:a.time.sleep=original
    p=processes[0];check('loop_failure_own_child_reaped_and_pipes_closed',p.poll() is not None and p.stdout.closed and p.stderr.closed)

# Cleanup itself can fail. A fake boundary proves it cannot replace the first
# refusal; this is not a native process/termination success receipt.
class FakeProcess:
    def __init__(self,*args,**kw):self.stdout=io.BytesIO();self.stderr=io.BytesIO();self.killed=False
    def poll(self):return None
    def kill(self):self.killed=True
    def wait(self,timeout):raise OSError('private cleanup failure')
original_create=a.subprocess.Popen;original_sleep=a.time.sleep
a.subprocess.Popen=FakeProcess;a.time.sleep=loop_failure
try:
    try:a.bounded_child(['SOURCE_FIXTURE_NOT_EXECUTED'])
    except a.Refusal as error:check('secondary_cleanup_error_never_masks_primary',error.code=='OWN_SOURCE_LOOP_SENTINEL')
    else:raise AssertionError('missing fake refusal')
finally:a.subprocess.Popen=original_create;a.time.sleep=original_sleep

code,out,err=a.bounded_child([sys.executable,'-B','-c',"import sys;sys.stdout.buffer.write(b'finite');sys.stderr.buffer.write(b'private')"])
check('forward_helper_success_still_bounded',code==0 and out==b'finite' and err==b'private')
try:a.bounded_child([sys.executable,'-B','-c',"import sys;sys.stdout.buffer.write(b'x'*70000)"])
except a.Refusal as error:check('forward_helper_overflow_still_refused',error.code=='BACKEND_OUTPUT_BOUND')
else:raise AssertionError('overflow passed')
result={'schema':'full_namespace_helper_cleanup_source_checks_r2','tests':len(cases),'cases':cases,
        'only_actual_children':'own tiny Python byte/sleep fixtures; all reaped; no original program or Windows action',
        'production_or_network_calls':0,'PowerShell_or_Windows_executed':False,'native_acceptance':False}
(HERE/'AUTHOR_HELPER_R2_RESULTS.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,sort_keys=True))
