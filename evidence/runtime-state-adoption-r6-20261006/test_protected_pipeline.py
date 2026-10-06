"""New isolated protected child, actual frozen stdlib role code, synthetic root.
No receiver.run/main, Git, systemctl, Provider, production config or DB is invoked.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch
HERE=Path(__file__).parent

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
TP=load('qf_test_trusted_parent',HERE/'candidate/trusted_parent.py')
PL=load('qf_test_parent_launch',HERE/'candidate/parent_launch.py')
OP=load('qf_test_observer_patch',HERE/'candidate/observer_patch.py')
OS=load('qf_test_os_guard',HERE/'candidate/os_guard.py')
R3=Path('/workspace/runtime-state-consumer-r3-20261006/candidate');R4=Path('/workspace/runtime-state-feedback-r4-20261006/candidate')
OLD={n: R4/n if n in ('state_feedback.py','readonly_sources.py') else Path('/workspace/runtime-visibility-r2-20261006/candidate')/n if n=='runtime_visibility.py' else R3/n for n in TP.ORDER}
NEW={'hub_github_delivery.py','state_gateway.py','reader_process.py'}
sha=lambda b:hashlib.sha256(b).hexdigest()
class PipelineTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.prefix=self.root/TP.PREFIX
  for n in TP.ORDER:
   raw=((HERE/'candidate'/n) if n in NEW else OLD[n]).read_bytes();p=self.root/TP.PATHS[n];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
  for n in ('trusted_parent.py','child_entry.py','os_guard.py','parent_launch.py'):(self.prefix/n).write_bytes((HERE/'candidate'/n).read_bytes())
  self.child={'schema':'quant-fabric/runtime-state-reader-binding/1','root':str(self.root),'source_dir':str(self.prefix/'reader'),
   'python':sys.executable,'python_sha256':sha(Path(sys.executable).resolve().read_bytes()),'modules':{n:sha((self.root/TP.PATHS[n]).read_bytes()) for n in TP.CHILD}}
  self.launch={'schema':'quant-fabric/protected-state-launch/1','child_entry_sha256':sha((self.prefix/'child_entry.py').read_bytes()),
    'os_guard_sha256':sha((self.prefix/'os_guard.py').read_bytes()),'filter_sha256':OS.FILTER_SHA}
  release={'schema':'quant-fabric/state-parent-release/1','root':str(self.root),
   'parent_modules':{n:{'path':TP.PATHS[n],'sha256':sha((self.root/TP.PATHS[n]).read_bytes())} for n in TP.ORDER},
   'child_modules':self.child['modules'],'launch_contract':self.launch}
  raw=json.dumps(release).encode();self.release_pin=sha(raw);(self.prefix/'release.json').write_bytes(raw)
  self.bound=TP.BoundParent(self.root,self.prefix/'release.json',self.release_pin);self.receiver=self.bound.load();self.addCleanup(self.bound.close)
  self.v=self.bound.modules['runtime_visibility.py'];self.reader=self.bound.modules['reader_process.py'];self.gateway=self.bound.modules['state_gateway.py']
  self.doc={'schema':'quant-fabric/runtime-state-query/1','target':'cloud-hub-01','audience':'private_repository_1400728485_project',
    'request':{'schema':self.v.REQUEST_SCHEMA,'mission':self.v.MISSION,'operation':self.v.OPERATION,'request_id':'synthetic-r6-state','issued_at':'2026-10-06T00:00:00Z','task_ids':['synthetic-task']}}
 def read(self,runner=None):
  budget=self.gateway.SharedBudget(types.SimpleNamespace(deadline=time.monotonic()+45))
  return self.reader.run(self.child,self.doc,bounded_runner=runner or self.receiver.bounded_process,
      launch=self.launch,budget=budget,parent_guard=self.bound)
 def test_real_protected_child_partial_response_no_source_mutation(self):
  # Writable synthetic canonical: must remain UNKNOWN even with write-denying filter.
  ledgers=self.root/'14_ledgers';ledgers.mkdir();db=ledgers/'v8_canonical_core.sqlite3'
  writer=sqlite3.connect(db);writer.execute('create table synthetic_only (value text)');writer.commit();writer.close()
  before={str(p):(p.stat().st_size,p.stat().st_mtime_ns,sha(p.read_bytes())) for p in ledgers.iterdir()}
  out=self.read();self.assertEqual(out['status'],'OBSERVED_WITH_GAPS');self.assertEqual(out['snapshot']['canonical']['status'],'UNKNOWN')
  self.assertEqual(out['production_source_writes'],0);self.assertEqual(out['model_or_provider_or_worker_calls'],0)
  self.assertEqual(before,{str(p):(p.stat().st_size,p.stat().st_mtime_ns,sha(p.read_bytes())) for p in ledgers.iterdir()})
 def test_actual_child_protection_required_even_valid_response(self):
  # Actual child first; tamper return only, not the original/frozen source.
  def runner(*args,**kwargs):
   code,raw=self.receiver.bounded_process(*args,**kwargs);result=json.loads(raw);result['protection']['status']['NoNewPrivs']=0
   return code,json.dumps(result).encode()
  with self.assertRaisesRegex(ValueError,'ACTUAL_CHILD_PROTECTION_REQUIRED'):self.read(runner)
 def test_launch_pin_drift_before_any_child_start(self):
  calls=[];(self.prefix/'os_guard.py').write_bytes(b'# wrong')
  with self.assertRaisesRegex(ValueError,'FIXED_LAUNCH_SOURCE_PIN'):self.read(lambda *a,**kw:calls.append(a))
  self.assertFalse(calls)
 def test_short_original_budget_never_dispatches(self):
  calls=[];budget=self.gateway.SharedBudget(types.SimpleNamespace(deadline=time.monotonic()+6))
  with self.assertRaisesRegex(ValueError,'INSUFFICIENT_ORIGINAL_BUDGET'):
   self.reader.run(self.child,self.doc,bounded_runner=lambda *a,**kw:calls.append(a),launch=self.launch,budget=budget,parent_guard=self.bound)
  self.assertFalse(calls)
 def test_original_receiver_deadline_is_capped_by_outer_not_extended(self):
  now=time.monotonic();self.receiver._state_outer_deadline=now+12
  deadline=self.receiver.state_poll_deadline();self.assertLessEqual(deadline,now+10)
 def test_parent_rejects_reader_interpreter_as_parent(self):
  with self.assertRaisesRegex(ValueError,'ACTUAL_PARENT_ENTRY'):PL.prepare(self.root,self.release_pin,time.monotonic()+50)
 def test_147_bytes_exact_and_os_mutations_denied_child_only(self):
  instructions=json.loads((HERE/'originals/FIXED_FILTER_INSTRUCTIONS.json').read_bytes());self.assertEqual(sha(OS.encoded_filter()),instructions['sha256'])
  canary=self.root/'synthetic-canary';canary.write_bytes(b'original')
  code="""import importlib.util,json,os,sys
spec=importlib.util.spec_from_file_location('bound_os_guard',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
fd=os.open(sys.argv[2],os.O_WRONLY);profile=m.install();denied=[]
for name,op in [('preopened_fd',lambda:os.write(fd,b'bad')),('create',lambda:os.open(sys.argv[2]+'.new',os.O_CREAT|os.O_WRONLY,0o600)),('unlink',lambda:os.unlink(sys.argv[2])),('execve',lambda:os.execve('/bin/true',['true'],{}))]:
 try:op()
 except PermissionError as e:denied.append([name,e.errno])
print(json.dumps({'profile':profile,'denied':denied}))
"""
  p=subprocess.run([sys.executable,'-B','-I','-S','-c',code,str(HERE/'candidate/os_guard.py'),str(canary)],capture_output=True,timeout=5)
  self.assertEqual(p.returncode,0,p.stderr);out=json.loads(p.stdout)
  self.assertEqual(out['profile']['filter_sha256'],OS.FILTER_SHA);self.assertEqual(len(out['denied']),4)
  self.assertTrue(all(row[1]==13 for row in out['denied']));self.assertEqual(canary.read_bytes(),b'original');self.assertFalse(Path(str(canary)+'.new').exists())
 def test_child_input_extra_field_rejects_before_collection(self):
  entry=self.prefix/'child_entry.py'
  p=subprocess.run([sys.executable,'-B','-I','-S',str(entry)],input=b'{"untrusted":1}',capture_output=True,timeout=5)
  self.assertEqual(p.returncode,2);self.assertEqual(json.loads(p.stdout)['reason'],'readonly_child:INPUT_SHAPE')

class ServiceBudgetTests(unittest.TestCase):
 setUp=PipelineTests.setUp
 def test_service_probes_use_original_remaining_budget_and_group(self):
  now=[0.0];git=types.SimpleNamespace(deadline=15.0);budget=self.gateway.SharedBudget(git,clock=lambda:now[0]);calls=[]
  def runner(command,env,timeout,limit,**kwargs):
   calls.append((command,timeout,kwargs));now[0]+=timeout;return 0,b'active\n'
  receiver=types.SimpleNamespace(bounded_process=runner)
  self.gateway.service_observation(receiver,budget)
  self.assertEqual(len(calls),4);self.assertEqual([c[1] for c in calls],[2,2,2,2]);self.assertTrue(all(c[2]['private_group'] is False for c in calls))
  self.assertEqual(git.deadline,15.0)
  with self.assertRaisesRegex(ValueError,'INSUFFICIENT_ORIGINAL_BUDGET'):budget.run(runner,['synthetic-child'],{},15,65536)
 def test_bad_query_does_not_probe_or_publish(self):
  calls=[];self.receiver._bound_parent_guard=self.bound;self.receiver._state_release=self.bound.document
  cfg={'readonly_state':self.child,'readonly_launch':self.launch};queue={'state_request':{'invalid':True}}
  # Existing run method is not used; only handle validation before first probe.
  original=self.receiver.bounded_process;self.receiver.bounded_process=lambda *a,**kw:calls.append(a)
  # Do not bypass source-object guard to exercise query parsing. The altered
  # helper itself must fail closed first and must never dispatch.
  try:result=self.gateway.handle(self.receiver,types.SimpleNamespace(deadline=time.monotonic()+45),cfg,queue,'0'*40)
  finally:self.receiver.bounded_process=original
  self.assertEqual(result['status'],'FAILED_CLOSED_OR_UNKNOWN');self.assertFalse(calls)

if __name__=='__main__':unittest.main()
