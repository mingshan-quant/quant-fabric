"""Finite source routing; scratch-only native Linux readonly subprocess smoke."""
import ast,importlib.util,json,os,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/'candidate/runtime/d_hub_commitment_cut_r2'
def load(name,file):
 spec=importlib.util.spec_from_file_location(name,DIR/file);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
reader=load('reader_r2','deterministic_preengine_snapshot_diagnostic_v2.py')
sys.path.insert(0,str(DIR))
collector=load('collector_r2','collect_D_Hub_commitment_cut_r2.py')
class Cases(unittest.TestCase):
 def reply(self,rc=2,out=None,err=b''):
  return SimpleNamespace(returncode=rc,stdout=json.dumps(out).encode() if out is not None else b'',stderr=err)
 def runquery(self,res):
  with patch.object(reader.subprocess,'run',return_value=res):return reader.pending_query(Path('/synthetic'),include_legacy=True)
 def test_distinct_child_failures(self):
  for stage,code,cls in [('SANDBOX_INSTALL','SECCOMP_INSTALL_REFUSED','OSError'),('SQLITE_OPEN','SQLITE_CANTOPEN','SQLITE'),('SQLITE_READONLY_QUERY','SQLITE_SCHEMA','SQLITE')]:
   wire=dict(schema='bounded_Hub_query_failure_v2',stage=stage,predicate=code,exception_class=cls,raw_error_exported=False)
   with self.assertRaises(reader.RoutedFailure) as got:self.runquery(self.reply(out=wire))
   self.assertEqual(got.exception.process['child_failure'],wire)
 def test_timeout_separate(self):
  with patch.object(reader.subprocess,'run',side_effect=subprocess.TimeoutExpired(['SECRET_ARG'],3,output=b'SECRET')):
   with self.assertRaises(reader.RoutedFailure) as got:reader.pending_query(Path('/synthetic'))
  self.assertEqual(got.exception.predicate,'QUERY_TIMEOUT');self.assertNotIn('SECRET',json.dumps(got.exception.process))
 def test_stderr_never_exported(self):
  with self.assertRaises(reader.RoutedFailure) as got:self.runquery(self.reply(rc=0,out={},err=b'SECRET_TRACE'))
  self.assertEqual(got.exception.predicate,'QUERY_STDERR_PRESENT');self.assertNotIn('SECRET',json.dumps(got.exception.process))
 def test_untrusted_child_fields(self):
  for v in [dict(schema='bounded_Hub_query_failure_v2',stage=[],predicate='SQLITE_CANTOPEN',exception_class='SQLITE',raw_error_exported=False),dict(schema='bounded_Hub_query_failure_v2',stage='SQLITE_OPEN',predicate='SECRET_ERROR',exception_class='SQLITE',raw_error_exported=False)]:
   with self.assertRaises(reader.RoutedFailure) as got:self.runquery(self.reply(out=v))
   self.assertIsNone(got.exception.process['child_failure'])
 def test_bound_and_invalid_reply(self):
  for value,p in [(SimpleNamespace(returncode=2,stderr=b'',stdout=b'x'*4097),'QUERY_REPLY_BOUND'),(self.reply(),'QUERY_REPLY_INVALID')]:
   with self.assertRaises(reader.RoutedFailure) as got:self.runquery(value)
   self.assertEqual(got.exception.predicate,p)
 def test_reader_codes_preserved(self):
  for c in ['preengine_snapshot_task_projection_unknown','preengine_snapshot_ledger_bound','preengine_snapshot_node_projection_unknown']:
   self.assertEqual(reader.classify(ValueError(c)),c)
  self.assertEqual(reader.classify(FileNotFoundError('/SECRET')),'FILE_ABSENT')
  self.assertEqual(reader.classify(BlockingIOError('SECRET')),'LOCK_BUSY')
  self.assertEqual(reader.classify(ValueError(['SECRET'])),'READER_UNMAPPED')
 def test_legacy_absent_distinct(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir();(ledger/'v8_canonical_core.project.lock').touch();(ledger/'v8_canonical_core.sqlite3').touch()
   with patch.object(reader,'pending_query',return_value=dict(pending=False)):
    with self.assertRaises(reader.RoutedFailure) as got:reader.task_snapshot(root,include_legacy=True)
   self.assertEqual((got.exception.stage,got.exception.predicate),('LEGACY_LEDGER','FILE_ABSENT'))
 def test_pending_projection_still_denies(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir();(ledger/'v8_canonical_core.project.lock').touch();(ledger/'v8_canonical_core.sqlite3').touch()
   with patch.object(reader,'pending_query',return_value=dict(pending=True)):
    with self.assertRaises(reader.RoutedFailure) as got:reader.task_snapshot(root)
   self.assertEqual((got.exception.stage,got.exception.predicate),('TASK_PROJECTION','preengine_snapshot_task_projection_unknown'))
 def test_collector_schema_and_no_raw(self):
  collector.ORIGINAL_MODULE=reader;collector.STAGE='TASK_SNAPSHOT'
  class Capture:
   def __init__(self):self.data=b'';self.buffer=self
   def write(self,b):self.data+=b
  for error in [reader.RoutedFailure('LEGACY_LEDGER','FILE_ABSENT'),ValueError(['SECRET']),BlockingIOError('SECRET')]:
   stream=Capture()
   with patch.object(collector,'collect',side_effect=error),patch.object(sys,'argv',['collector','--worker-generation','g','--worker-source-sha256','a'*64]),patch.object(sys,'stdout',stream):
    self.assertEqual(collector.main(),2)
   value=json.loads(stream.data);self.assertTrue(value['first_failure_preserved']);self.assertIsNone(value['external_pending_growth_bytes']);self.assertNotIn('SECRET',stream.data.decode())
 def test_query_sql_unchanged(self):
  old=ast.parse((ROOT/'candidate/runtime/deterministic_snapshot_query.py').read_text());new=ast.parse((DIR/'deterministic_snapshot_query_diagnostic_v2.py').read_text())
  literals=lambda t:[n.value for n in ast.walk(t) if isinstance(n,ast.Constant) and isinstance(n.value,str) and (n.value.startswith('SELECT ') or n.value.startswith('PRAGMA ') or n.value=='BEGIN')]
  self.assertEqual(literals(old),literals(new))
  self.assertEqual((DIR/'deterministic_snapshot_sandbox.py').read_bytes(),(ROOT/'candidate/runtime/deterministic_snapshot_sandbox.py').read_bytes())
 def test_local_readonly_child(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir();db=ledger/'v8_canonical_core.sqlite3'
   con=sqlite3.connect(db);con.executescript('CREATE TABLE outbox(projected_at TEXT,ledger_path TEXT);CREATE INDEX outbox_pending_idx ON outbox(projected_at,ledger_path);');con.close()
   before=db.read_bytes();value=reader.pending_query(root,include_legacy=True)
   self.assertFalse(value['pending']);self.assertEqual(value['guard'],reader.GUARD_ID);self.assertEqual(db.read_bytes(),before)
 def test_real_sqlite_error_has_code(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir();con=sqlite3.connect(ledger/'v8_canonical_core.sqlite3');con.execute('CREATE TABLE incompatible(x)');con.close()
   with self.assertRaises(reader.RoutedFailure) as got:reader.pending_query(root)
   child=got.exception.process['child_failure'];self.assertEqual(child['stage'],'SQLITE_READONLY_QUERY');self.assertEqual(child['predicate'],'SQLITE_ERROR')
 def test_57mib_history_complete_without_materialization(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'tasks.jsonl'
   raw=json.dumps(dict(task_id='task-a',status='pending',padding='x'*130000)).encode()+b'\n'
   with path.open('wb') as f:
    for _ in range(442):f.write(raw)
    f.write(b'{"task_id":"task-a","status":"failed"}\n')
   self.assertGreater(path.stat().st_size,57428236)
   with self.assertRaisesRegex(ValueError,'preengine_snapshot_ledger_bound'):reader.rows(path)
   states={};sizes={};fact=reader.fold_current_stream(path,states,sizes)
   self.assertEqual(states,{'task-a':{'task_id':'task-a','status':'failed'}})
   self.assertEqual(fact['bytes_scanned'],path.stat().st_size);self.assertTrue(fact['complete_eof'])
   self.assertFalse(fact['history_materialized']);self.assertLess(fact['current_state_bytes'],100)
 def test_fold_equivalent_original_latest_order(self):
  with tempfile.TemporaryDirectory() as d:
   paths=[Path(d)/n for n in ('legacy','canonical')]
   rows=[[dict(task_id='a',status='pending',params={}),dict(task_id='b',status='running')],
         [dict(task_id='a',status='failed'),dict(task_id='a',status='completed'),dict(no_task='ignored')]]
   states={};sizes={};reference={}
   for path,values in zip(paths,rows):
    path.write_bytes(b''.join(json.dumps(v).encode()+b'\n' for v in values))
    for row in reader.rows(path):
     if row.get('task_id'):reference[row['task_id']]=row
    reader.fold_current_stream(path,states,sizes)
   self.assertEqual(states,reference)
 def test_stream_missing_and_malformed_never_empty(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'ledger'
   with self.assertRaises(FileNotFoundError):reader.fold_current_stream(path,{}, {})
   for raw,expected in [(b'{}','preengine_snapshot_row_bound_or_incomplete'),(b'[]\n','preengine_snapshot_row_object'),(b'{"task_id":1}\n','preengine_snapshot_task_id')]:
    path.write_bytes(raw)
    with self.assertRaisesRegex(ValueError,expected):reader.fold_current_stream(path,{}, {})
 def test_stream_resource_bounds_never_truncated_pass(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'ledger';path.write_bytes(b'{"task_id":"a","status":"pending"}\n')
   for name,limit,expected in [('MAX_HISTORY_SCAN_BYTES',1,'STREAM_HISTORY_SCAN_BOUND'),('MAX_CURRENT_STATE_BYTES',1,'STREAM_CURRENT_STATE_BOUND'),('MAX_ROWS',0,'preengine_snapshot_row_bound_or_incomplete')]:
    with patch.object(reader,name,limit):
     with self.assertRaisesRegex(ValueError,expected):reader.fold_current_stream(path,{}, {})
   with patch.object(reader.time,'monotonic',side_effect=[0,3]):
    with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})
 def test_real_streamed_task_snapshot_keeps_db_and_ledgers(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir();(root/'02_tasks').mkdir()
   db=ledger/'v8_canonical_core.sqlite3';con=sqlite3.connect(db)
   con.executescript('CREATE TABLE outbox(projected_at TEXT,ledger_path TEXT);CREATE INDEX outbox_pending_idx ON outbox(projected_at,ledger_path);');con.close()
   (ledger/'v8_canonical_core.project.lock').touch()
   legacy=root/'02_tasks/tasks.jsonl';canonical=ledger/'tasks.jsonl'
   legacy.write_bytes(b'{"task_id":"a","status":"pending"}\n');canonical.write_bytes(b'{"task_id":"a","status":"failed"}\n')
   before=[p.read_bytes() for p in (db,legacy,canonical)]
   self.assertEqual(reader.task_snapshot(root,include_legacy=True),{'a':{'task_id':'a','status':'failed'}})
   self.assertEqual(before,[p.read_bytes() for p in (db,legacy,canonical)])
 def test_python311_grammar_and_query_source_binding(self):
  for path in DIR.glob('*.py'):ast.parse(path.read_bytes(),feature_version=(3,11))
  self.assertEqual(collector.DIAGNOSTIC_READER_SHA,__import__('hashlib').sha256((DIR/'deterministic_preengine_snapshot_diagnostic_v2.py').read_bytes()).hexdigest())
 def test_terminal_eof_or_stat_time_must_refuse(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'ledger';path.write_bytes(b'{"task_id":"a"}\n')
   # Began, before real first row, before real EOF, then after all terminal I/O.
   with patch.object(reader.time,'monotonic',side_effect=[0,0,0,3]):
    with self.assertRaisesRegex(ValueError,'STREAM_SCAN_TIME_BOUND'):reader.fold_current_stream(path,{}, {})
 def test_lock_and_database_source_failures_are_distinct(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=root/'14_ledgers';ledger.mkdir()
   with self.assertRaises(reader.RoutedFailure) as got:reader.task_snapshot(root)
   self.assertEqual((got.exception.stage,got.exception.predicate),('PROJECTION_LOCK_SOURCE','FILE_ABSENT'))
   (ledger/'v8_canonical_core.project.lock').touch()
   with self.assertRaises(reader.RoutedFailure) as got:reader.task_snapshot(root)
   self.assertEqual((got.exception.stage,got.exception.predicate),('SQLITE_SOURCE','FILE_ABSENT'))
if __name__=='__main__':unittest.main()
