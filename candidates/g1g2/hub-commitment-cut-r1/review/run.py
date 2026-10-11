import ctypes,io,json,os,sys,tempfile,unittest
from pathlib import Path
OUT=Path(__file__).resolve().parent;B=Path('/workspace/deterministic-grant-intake-r1-20261011');S=OUT/'original-fixed'
sys.dont_write_bytecode=True
TMP=Path('/tmp/d-first-control-review-'+str(os.getpid()));TMP.mkdir();tempfile.tempdir=str(TMP)
sys.path.insert(0,str(S))
BLOCKED=[]
def allowed(p,fd=None):
 if isinstance(p,int):p=os.readlink('/proc/self/fd/'+str(p))
 if not Path(p).is_absolute() and type(fd) is int and fd>=0:p=Path(os.readlink('/proc/self/fd/'+str(fd)))/p
 return any(Path(p).resolve().is_relative_to(v) for v in (OUT,TMP))
def audit(e,a):
 if e.startswith('socket.') or e in ('subprocess.Popen','os.system','os.exec','os.fork','os.posix_spawn','sqlite3.connect','ctypes.dlopen'):
  BLOCKED.append(e);raise RuntimeError('forbidden_effect:'+e)
 if e=='open':
  p,m,f=a
  if ((isinstance(m,str) and any(v in m for v in 'wax+')) or f&(1|2|64|512|1024)) and not allowed(p):BLOCKED.append(e);raise RuntimeError('outside_write')
 if e in ('os.remove','os.rmdir','os.mkdir','os.chmod') and not allowed(a[0],a[1] if e in ('os.remove','os.rmdir') and len(a)>1 else a[2] if len(a)>2 else None):BLOCKED.append(e);raise RuntimeError('outside_mutation')
 if e in ('os.rename','os.link'):
  if not allowed(a[0],a[2] if len(a)>2 else None) or not allowed(a[1],a[3] if len(a)>3 else None):BLOCKED.append(e);raise RuntimeError('outside_two_path_mutation')
sys.addaudithook(audit)

from copy import deepcopy
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
import qf_d_hub_commitment_cut_v1 as cut
import collect_D_Hub_commitment_cut_r1 as collector
class Independent(unittest.TestCase):
 def setUp(self):
  self.base=datetime(2026,10,12,tzinfo=timezone.utc)
  self.node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='gen',runtime_source_hash='a'*64,timestamp=self.base.isoformat())
  self.states={'t':dict(task_id='t',task_type='backtest',status='running',target_node='local-01',claimed_by='local-01',claim_id='claim',worker_generation='gen',params={'D_storage_request':dict(persistent_growth_bound_bytes=3,peak_bound_bytes=5)})}
 def project(self,retain=()):return cut.project(self.states,self.node,node_id='local-01',generation='gen',worker_source_sha256='a'*64,reader_source_sha256='b'*64,checked_at=(self.base+timedelta(seconds=1)).isoformat(),retained_task_ids=retain)
 def test_terminal_retained_unknown_is_not_all_bounds_known(self):
  self.states['t']['status']='failed';self.states['t']['params']={}
  result=self.project(['t']);self.assertIsNone(result['rows'][0]['peak_bound_bytes'])
  self.assertFalse(result['all_canonical_bounds_known']);self.assertIn('t',result['unknown_bound_task_ids'])
 def test_collector_final_native_and_source_IO_must_recheck_heartbeat90(self):
  runtime=TMP/'runtime';runtime.mkdir();root=TMP/'hub';(root/'14_ledgers').mkdir(parents=True);(root/'14_ledgers/task_claim.lock').write_bytes(b'')
  original=B/'verification/d-first-adopt-paged-streams-source-snapshot-r2/candidate/runtime'
  for name,pin in collector.PINS.items():
   raw=(original/name).read_bytes();self.assertEqual(collector.hashlib.sha256(raw).hexdigest(),pin);(runtime/name).write_bytes(raw)
  class Clock:
   values=[self.base+timedelta(seconds=n) for n in (89,89,93,93)]
   @classmethod
   def now(cls,*a,**k):return cls.values.pop(0)
  def reader_exec(compiled,namespace):
   # Exact source compiled by actual collector. Only retained reader transport facts doubled; no original DB/subprocess execution.
   namespace.update(task_snapshot=lambda *a,**k:deepcopy(self.states),node_snapshot=lambda *a,**k:deepcopy(self.node))
  with patch.object(collector,'ROOT',root),patch.object(collector,'RUNTIME',runtime),patch.object(collector,'datetime',Clock),patch.object(collector.time,'monotonic',side_effect=[0,4]),patch.dict(vars(collector),{'exec':reader_exec}):
   with self.assertRaisesRegex(ValueError,'HEARTBEAT_AGE'):collector.collect('gen','a'*64)
 def test_foreign_and_missing_retained_never_promote_coverage(self):
  self.states['t'].update(target_node='foreign',claimed_by='foreign');result=self.project(['t','absent'])
  self.assertFalse(result['canonical_domain_complete']);self.assertFalse(result['all_canonical_bounds_known']);self.assertEqual(result['rows'],[])
 def test_bool_request_and_exact_age_boundary(self):
  self.states['t']['params']['D_storage_request']['peak_bound_bytes']=True;result=self.project();self.assertIsNone(result['rows'][0]['peak_bound_bytes']);self.assertFalse(result['all_canonical_bounds_known'])
  self.node['timestamp']=(self.base-timedelta(seconds=90)).isoformat()
  with self.assertRaisesRegex(ValueError,'HEARTBEAT_AGE'):self.project()

class OutputAndTerminal(Independent):
 def full_collect(self, states, times=(1,1,1,1), monos=(0,0)):
  scratch=Path(tempfile.mkdtemp());runtime=scratch/'runtime';runtime.mkdir();root=scratch/'hub';(root/'14_ledgers').mkdir(parents=True);(root/'14_ledgers/task_claim.lock').write_bytes(b'')
  original=B/'verification/d-first-adopt-paged-streams-source-snapshot-r2/candidate/runtime'
  for name,pin in collector.PINS.items():
   raw=(original/name).read_bytes();self.assertEqual(collector.hashlib.sha256(raw).hexdigest(),pin);(runtime/name).write_bytes(raw)
  class Clock:
   values=[self.base+timedelta(seconds=n) for n in times]
   @classmethod
   def now(cls,*a,**k):return cls.values.pop(0)
  def reader_exec(compiled,namespace):namespace.update(task_snapshot=lambda *a,**k:deepcopy(states),node_snapshot=lambda *a,**k:deepcopy(self.node))
  with patch.object(collector,'ROOT',root),patch.object(collector,'RUNTIME',runtime),patch.object(collector,'datetime',Clock),patch.object(collector.time,'monotonic',side_effect=monos),patch.dict(vars(collector),{'exec':reader_exec}):return collector.collect('gen','a'*64)
 def huge_states(self,digits):
  amount=10**(digits-1)
  return {str(i):dict(task_id=str(i),task_type='backtest',status='running',target_node='local-01',claimed_by='local-01',params={'D_storage_request':dict(persistent_growth_bound_bytes=amount,peak_bound_bytes=amount)}) for i in range(256)}
 def test_actual_full_collect_and_main_complete_wire_cap(self):
  payload=self.full_collect(self.huge_states(1800));self.assertIs(type(payload),bytes)
  obj=json.loads(payload);self.assertTrue(obj['terminal_clock_after_complete_payload_encoding']);self.assertIn('source_files_sha256',obj)
  class Stdout:
   buffer=io.BytesIO()
  out=Stdout()
  with patch.object(collector,'collect',return_value=payload),patch.object(sys,'argv',['collector','--worker-generation','gen','--worker-source-sha256','a'*64]),patch.object(sys,'stdout',out):self.assertEqual(collector.main(),0)
  self.assertEqual(out.buffer.getvalue(),payload+b'\n');self.assertLessEqual(len(out.buffer.getvalue()),cut.MAX_REPLY)
 def test_complete_metadata_and_LF_must_fit_cap(self):
  states=self.huge_states(1810)
  result=cut.project(states,self.node,node_id='local-01',generation='gen',worker_source_sha256='a'*64,reader_source_sha256=collector.READER_SHA,checked_at=(self.base+timedelta(seconds=1)).isoformat())
  self.assertLessEqual(len(cut.encoded(result)),cut.MAX_REPLY)
  with self.assertRaisesRegex(ValueError,'REPLY_BOUND_NO_TRUNCATION'):self.full_collect(states)
 def test_clock_after_payload_encoding_refuses_late_time(self):
  with self.assertRaisesRegex(ValueError,'TERMINAL_SAMPLE_AGE'):self.full_collect(self.states,times=(1,1,1,12),monos=(0,12))
 def test_unknown_response_has_finite_predicate_no_exception_text(self):
  output=io.StringIO()
  with patch.object(collector,'collect',side_effect=OSError('sensitive arbitrary text')),patch.object(sys,'argv',['collector','--worker-generation','gen','--worker-source-sha256','a'*64]),patch.object(sys,'stdout',output):self.assertEqual(collector.main(),2)
  obj=json.loads(output.getvalue());self.assertEqual(obj['predicate'],'ORIGINAL_READER_OR_NATIVE_SOURCE_UNPROVEN');self.assertNotIn('sensitive',output.getvalue());self.assertIsNone(obj['external_pending_peak_bytes'])
cases=[Independent(n) for n in vars(Independent) if n.startswith('test_')]+[OutputAndTerminal(n) for n in vars(OutputAndTerminal) if n.startswith('test_')]
with (OUT/'unittest.txt').open('x') as f:r=unittest.TextTestRunner(stream=f,verbosity=2).run(unittest.TestSuite(cases))
v=dict(tests_run=r.testsRun,passed=r.testsRun-len(r.failures)-len(r.errors),failures=len(r.failures),errors=len(r.errors),blocked_attempts=BLOCKED,network=0,Provider=0,DB=0,actual_child=0,production=0,fixture='Actual pure project/full collect/complete compact encoding/main. Pinned raw reader compile with explicit task/node transport facts at exec seam; scratch original claim flock. Fourth wall clock measures post-encoding boundary via clock fixture; no actual CPU stall or Hub/SQLite/query subprocess. main successful write uses BytesIO fixture; no delivery qualification.')
with (OUT/'RESULTS.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
print(json.dumps(v));raise SystemExit(not r.wasSuccessful())
