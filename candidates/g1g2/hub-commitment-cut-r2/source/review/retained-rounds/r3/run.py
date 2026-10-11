from pathlib import Path
import ast,ctypes,hashlib,importlib.util,io,json,os,sqlite3,subprocess,sys,tempfile,time,unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlparse,unquote
import stat
READONLY_PIPE_SCOPE=False
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;B=Path('/workspace/deterministic-grant-intake-r1-20261011');S=HERE/'original-fixed'
TMP=Path('/tmp/hubcut-r2-readonly-'+str(os.getpid()));TMP.mkdir();tempfile.tempdir=str(TMP)
BLOCKED=[];CHILDREN=[];SCRATCH_DB=[]
def allowed(p):
 if isinstance(p,int):
  fd=p;p=os.readlink('/proc/self/fd/'+str(fd))
  if READONLY_PIPE_SCOPE and p.startswith('pipe:[') and stat.S_ISFIFO(os.fstat(fd).st_mode):return True
 return any(Path(p).resolve().is_relative_to(v) for v in (HERE,TMP))
def audit(e,a):
 if e.startswith('socket.') or e in ('os.system','os.exec','os.fork','os.posix_spawn','ctypes.dlopen'):
  BLOCKED.append(e);raise RuntimeError('review_forbidden_effect')
 if e=='subprocess.Popen':
  if list(a[1])!=[sys.executable,'-I','-B','-'] or a[3]!={}:BLOCKED.append(e);raise RuntimeError('review_child_not_fixed_reader')
  CHILDREN.append('scratch_original_readonly_query')
 if e=='sqlite3.connect':
  p=str(a[0]);p=unquote(urlparse(p).path) if p.startswith('file:') else p
  if not Path(p).resolve().is_relative_to(TMP):BLOCKED.append(e);raise RuntimeError('outside_scratch_DB')
  SCRATCH_DB.append(p)
 if e=='open':
  p,m,f=a
  if ((isinstance(m,str) and any(v in m for v in 'wax+')) or f&(1|2|64|512|1024)) and not allowed(p):BLOCKED.append(e);raise RuntimeError('outside_review_write')
 if e in ('os.remove','os.rmdir','os.mkdir','os.chmod') and not allowed(a[0]):BLOCKED.append(e);raise RuntimeError('outside_review_mutation')
sys.addaudithook(audit)
def load(n,p):
 spec=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
reader=load('review_fixed_diagnostic_reader',S/'deterministic_preengine_snapshot_diagnostic_v2.py')
actual_run=subprocess.run
# The actual source-owned query is the only permitted child route. A pipe fd is
# not permission to write a filesystem target; fd identity must remain FIFO.
def restricted_run(*a,**k):
 global READONLY_PIPE_SCOPE
 if not a or list(a[0])!=[sys.executable,'-I','-B','-'] or k.get('env')!={} or k.get('close_fds') is not True or k.get('timeout')!=3 or type(k.get('input')) is not bytes or str(TMP).encode() not in k['input']:
  raise RuntimeError('outside_fixed_scratch_readonly_child')
 READONLY_PIPE_SCOPE=True
 try:return actual_run(*a,**k)
 finally:READONLY_PIPE_SCOPE=False
subprocess.run=restricted_run

sys.path.insert(0,str(S));collector=load('review_fixed_collector',S/'collect_D_Hub_commitment_cut_r2.py')
class Independent(unittest.TestCase):
 def test_CE_HUB_R2_SCAN_EOF_LATE_MUST_REFUSE(self):
  path=TMP/'eof-late.jsonl';path.write_bytes(b'{"task_id":"a","status":"pending"}\n')
  original=Path.open;clock=[0.0]
  class SlowEOF:
   def __init__(self,f):self.f=f
   def __enter__(self):return self
   def __exit__(self,*a):self.f.close()
   def fileno(self):return self.f.fileno()
   def readline(self,n):
    value=self.f.readline(n)
    if not value:clock[0]=3.0
    return value
  def opened(p,*a,**k):
   f=original(p,*a,**k)
   return SlowEOF(f) if p==path else f
  with patch.object(Path,'open',opened),patch.object(reader.time,'monotonic',side_effect=lambda:clock[0]):
   with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})

 def setup_root(self, dbschema=True):
  root=Path(tempfile.mkdtemp());ledger=root/'14_ledgers';ledger.mkdir();(root/'02_tasks').mkdir()
  (ledger/'v8_canonical_core.project.lock').write_bytes(b'');(ledger/'task_claim.lock').write_bytes(b'')
  db=ledger/'v8_canonical_core.sqlite3';con=sqlite3.connect(db)
  con.executescript('CREATE TABLE outbox(projected_at TEXT,ledger_path TEXT);CREATE INDEX outbox_pending_idx ON outbox(projected_at,ledger_path);' if dbschema else 'CREATE TABLE incompatible(x)');con.close()
  return root,db
 def source_runtime(self):
  runtime=Path(tempfile.mkdtemp());src=B/'verification/d-first-adopt-paged-streams-source-snapshot-r2/candidate/runtime'
  for name,pin in collector.PINS.items():
   raw=(src/name).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),pin);(runtime/name).write_bytes(raw)
  return runtime
 def test_actual_complete_collector_over57MB_and_original_order(self):
  from datetime import datetime,timezone
  root,db=self.setup_root();ledger=root/'14_ledgers';legacy=root/'02_tasks/tasks.jsonl';canonical=ledger/'tasks.jsonl'
  legacy.write_bytes(b'{"task_id":"a","task_type":"backtest","status":"pending","target_node":"local-01","params":{"D_storage_request":{"persistent_growth_bound_bytes":1,"peak_bound_bytes":2}}}\n')
  prior=dict(task_id='a',task_type='backtest',status='running',target_node='local-01',params={'D_storage_request':dict(persistent_growth_bound_bytes=3,peak_bound_bytes=5)},history_padding='x'*130000)
  final=dict(task_id='a',task_type='backtest',status='failed',target_node='local-01',params={'D_storage_request':dict(persistent_growth_bound_bytes=3,peak_bound_bytes=5)})
  raw=json.dumps(prior,separators=(',',':')).encode()+b'\n'
  with canonical.open('wb') as f:
   for _ in range(442):f.write(raw)
   f.write(json.dumps(final,separators=(',',':')).encode()+b'\n')
  self.assertGreater(canonical.stat().st_size,57428236)
  with self.assertRaisesRegex(ValueError,'preengine_snapshot_ledger_bound'):reader.rows(canonical)
  (ledger/'nodes.jsonl').write_bytes(b'{}\n');(ledger/'heartbeats.jsonl').write_bytes(b'{}\n')
  node=dict(canonical_authoritative=True,credential_scope='node_bound',runtime_instance_id='gen',runtime_source_hash='a'*64,timestamp=datetime.now(timezone.utc).isoformat())
  (ledger/'latest_node_state.json').write_text(json.dumps({'workers':{'local-01':node}}))
  files=list(root.rglob('*'));before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}
  with patch.object(collector,'ROOT',root),patch.object(collector,'RUNTIME',self.source_runtime()):payload=collector.collect('gen','a'*64,['a'])
  result=json.loads(payload);self.assertEqual(result['rows'][0]['status'],'failed');self.assertEqual(result['rows'][0]['peak_bound_bytes'],5);self.assertTrue(result['all_canonical_bounds_known']);self.assertIsNone(result['external_pending_peak_bytes']);self.assertFalse(result['execution_eligible']);self.assertLessEqual(len(payload)+1,1048576)
  after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()};self.assertEqual(before,after)
  states={};sizes={};reader.fold_current_stream(legacy,states,sizes);stats=reader.fold_current_stream(canonical,states,sizes)
  self.assertEqual(states,{'a':final});self.assertTrue(stats['complete_eof']);self.assertEqual(stats['bytes_scanned'],canonical.stat().st_size);self.assertLess(stats['current_state_bytes'],1000)
  self.large_bytes=canonical.stat().st_size
 def test_small_fold_equal_actual_old_materialized_rows_legacy_then_canonical(self):
  paths=[TMP/'legacy-order',TMP/'canonical-order'];rows=[[dict(task_id='a',status='pending'),dict(task_id='b',status='running')],[dict(task_id='a',status='failed'),dict(task_id='a',status='completed'),dict(no_task='ignore')]]
  states={};sizes={};reference={}
  for p,rs in zip(paths,rows):
   p.write_bytes(b''.join(json.dumps(v).encode()+b'\n' for v in rs))
   for row in reader.rows(p):
    if row.get('task_id'):reference[row['task_id']]=row
   reader.fold_current_stream(p,states,sizes)
  self.assertEqual(states,reference);self.assertEqual(states['a']['status'],'completed')
 def test_actual_scratch_pending_query_never_clear_pending_or_DB_error(self):
  root,db=self.setup_root();con=sqlite3.connect(db);con.execute('INSERT INTO outbox VALUES(NULL,?)',(str(root/'14_ledgers/tasks.jsonl'),));con.commit();con.close()
  before=db.read_bytes();value=reader.pending_query(root,include_legacy=True);self.assertIs(value['pending'],True);self.assertEqual(db.read_bytes(),before)
  with self.assertRaisesRegex(ValueError,'preengine_snapshot_task_projection_unknown'):reader.task_snapshot(root,include_legacy=True)
  wrong,baddb=self.setup_root(False)
  with self.assertRaises(reader.RoutedFailure) as caught:reader.pending_query(wrong)
  child=caught.exception.process['child_failure'];self.assertEqual(child['stage'],'SQLITE_READONLY_QUERY');self.assertEqual(child['predicate'],'SQLITE_ERROR');self.assertFalse(child['raw_error_exported'])
 def test_currentstate_noEOF_malformed_bounds_never_become_complete(self):
  p=TMP/'state-limit.jsonl';raw=json.dumps(dict(task_id='a',padding='x'*200000)).encode()+b'\n'
  with p.open('wb') as f:
   for i in range(85):f.write(raw.replace(b'"a"',('"'+str(i)+'"').encode(),1))
  with self.assertRaisesRegex(ValueError,'STREAM_CURRENT_STATE_BOUND'):reader.fold_current_stream(p,{}, {})
  p.write_bytes(b'{"task_id":"a"}')
  with self.assertRaisesRegex(ValueError,'preengine_snapshot_row_bound_or_incomplete'):reader.fold_current_stream(p,{}, {})
  p.write_bytes(b'[]\n')
  with self.assertRaisesRegex(ValueError,'preengine_snapshot_row_object'):reader.fold_current_stream(p,{}, {})
 def test_distinct_query_failure_and_timeout_no_secrets(self):
  for stage,code,cls in [('SANDBOX_INSTALL','SECCOMP_INSTALL_REFUSED','OSError'),('SQLITE_OPEN','SQLITE_CANTOPEN','SQLITE')]:
   wire=dict(schema='bounded_Hub_query_failure_v2',stage=stage,predicate=code,exception_class=cls,raw_error_exported=False)
   with patch.object(reader.subprocess,'run',return_value=SimpleNamespace(returncode=2,stdout=json.dumps(wire).encode(),stderr=b'')):
    with self.assertRaises(reader.RoutedFailure) as caught:reader.pending_query(TMP)
   self.assertEqual(caught.exception.process['child_failure'],wire)
  with patch.object(reader.subprocess,'run',side_effect=subprocess.TimeoutExpired(['SECRET'],3,stderr=b'PRIVATE')):
   with self.assertRaises(reader.RoutedFailure) as caught:reader.pending_query(TMP)
  self.assertEqual(caught.exception.predicate,'QUERY_TIMEOUT');self.assertNotIn('SECRET',json.dumps(caught.exception.process));self.assertNotIn('PRIVATE',json.dumps(caught.exception.process))
  with patch.object(reader.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'{}',stderr=b'PRIVATE')):
   with self.assertRaises(reader.RoutedFailure) as caught:reader.pending_query(TMP)
  self.assertEqual(caught.exception.predicate,'QUERY_STDERR_PRESENT');self.assertTrue(caught.exception.process['stderr_present']);self.assertNotIn('PRIVATE',json.dumps(caught.exception.process))
 def test_actual_terminal_pathstat_stall_and_clock_rollback_refuse(self):
  path=TMP/'terminal-time.jsonl';path.write_bytes(b'{"task_id":"a"}\n');original_stat=Path.stat;original_open=Path.open;clock=[0.0];eof=[False]
  class MarkEOF:
   def __init__(self,f):self.f=f
   def __enter__(self):return self
   def __exit__(self,*a):self.f.close()
   def fileno(self):return self.f.fileno()
   def readline(self,n):
    value=self.f.readline(n)
    if not value:eof[0]=True
    return value
  def opened(p,*a,**k):
   f=original_open(p,*a,**k);return MarkEOF(f) if p==path else f
  def stalled_stat(p,*a,**k):
   v=original_stat(p,*a,**k)
   if p==path and eof[0]:clock[0]=3.0
   return v
  with patch.object(Path,'open',opened),patch.object(Path,'stat',stalled_stat),patch.object(reader.time,'monotonic',side_effect=lambda:clock[0]):
   with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})
  with patch.object(reader.time,'monotonic',side_effect=[5,5,5,4]):
   with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})
 def test_original_rows_SQL_seccomp_source_preserved(self):
  old=B/'verification/d-first-adopt-paged-streams-source-snapshot-r2/candidate/runtime'
  tree=lambda p:ast.parse(p.read_bytes())
  fn=lambda t,n:next(v for v in t.body if isinstance(v,ast.FunctionDef) and v.name==n)
  self.assertEqual(ast.dump(fn(tree(old/'deterministic_preengine_snapshot.py'),'rows')),ast.dump(fn(tree(S/'deterministic_preengine_snapshot_diagnostic_v2.py'),'rows')))
  sql=lambda t:[v.value for v in ast.walk(t) if isinstance(v,ast.Constant) and isinstance(v.value,str) and (v.value.startswith('SELECT ') or v.value.startswith('PRAGMA ') or v.value=='BEGIN')]
  self.assertEqual(sql(tree(old/'deterministic_snapshot_query.py')),sql(tree(S/'deterministic_snapshot_query_diagnostic_v2.py')))
  self.assertEqual((S/'deterministic_snapshot_sandbox.py').read_bytes(),(old/'deterministic_snapshot_sandbox.py').read_bytes())

class RoutedSource(Independent):
 def observe_main(self,root):
  out=SimpleNamespace(data=b'')
  out.buffer=out
  def write(raw):out.data+=raw;return len(raw)
  out.write=write
  with patch.object(collector,'ROOT',root),patch.object(collector,'RUNTIME',self.source_runtime()),patch.object(sys,'argv',['collector','--worker-generation','gen','--worker-source-sha256','a'*64]),patch.object(sys,'stdout',out):rc=collector.main()
  self.assertEqual(rc,2);result=json.loads(out.data);self.assertEqual(result['status'],'UNKNOWN_NO_WRITE_NO_RETRY');self.assertFalse(result['automatic_retry']);self.assertTrue(result['first_failure_preserved']);self.assertIsNone(result['external_pending_peak_bytes']);self.assertNotIn(str(root),out.data.decode());return result
 def test_projection_lock_source_absence_has_exact_route(self):
  root,db=self.setup_root();(root/'14_ledgers/v8_canonical_core.project.lock').unlink()
  result=self.observe_main(root);self.assertEqual((result['stage'],result['predicate']),('PROJECTION_LOCK_SOURCE','FILE_ABSENT'));self.assertIsNone(result['query_process'])
 def test_SQLite_source_absence_has_distinct_route(self):
  root,db=self.setup_root();db.unlink()
  result=self.observe_main(root);self.assertEqual((result['stage'],result['predicate']),('SQLITE_SOURCE','FILE_ABSENT'));self.assertIsNone(result['query_process'])
 def test_actual_pending_projection_not_empty_and_specific_route(self):
  root,db=self.setup_root();con=sqlite3.connect(db);con.execute('INSERT INTO outbox VALUES(NULL,?)',(str(root/'14_ledgers/tasks.jsonl'),));con.commit();con.close();before=db.read_bytes()
  result=self.observe_main(root);self.assertEqual((result['stage'],result['predicate']),('TASK_PROJECTION','preengine_snapshot_task_projection_unknown'));self.assertEqual(db.read_bytes(),before)
out=io.StringIO();r=unittest.TextTestRunner(stream=out,verbosity=2).run(unittest.TestSuite([RoutedSource(n) for n in ('test_projection_lock_source_absence_has_exact_route','test_SQLite_source_absence_has_distinct_route','test_actual_pending_projection_not_empty_and_specific_route')]))
v=dict(tests_run=r.testsRun,passed=r.testsRun-len(r.failures)-len(r.errors),failures=len(r.failures),errors=len(r.errors),blocked=BLOCKED,readonly_query_children=len(CHILDREN),scratch_DB_connects=len(SCRATCH_DB),network=0,Provider=0,production=0,fixture='Actual fixed reader fold; real file/fd EOF and stat; explicit read wrapper advances monotonic at EOF. No actual sleep/Hub/production. Other selected cases, if present, use actual scratch SQLite and original bounded query subprocess only.')
with (HERE/'RESULTS.json').open('x') as f:json.dump(v,f,indent=2);f.write('\n')
(HERE/'unittest.txt').open('x').write(out.getvalue());print(json.dumps(v));raise SystemExit(not r.wasSuccessful())
