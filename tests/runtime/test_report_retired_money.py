"""Only private SQLite/filesystem fixtures; real complete retirement reader, no transport."""
from pathlib import Path
import ast,base64,copy,hashlib,importlib.util,json,os,re,sqlite3,stat,sys,unittest
from contextlib import closing
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from producer import macos_backup_v1 as B
from executor.reporting_intake_v1 import _ri_json,_ri_readonly,_ri_time
spec=importlib.util.spec_from_file_location('original_backup_fixture',ROOT/'tests/test_hub_backup_in_existing_entry.py')
F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
from tools import r55_current_report_assemble as A
PIN=A.pin((ROOT/'producer/macos_backup_v1.py').read_bytes())
assert {'bytes':len((ROOT/'producer/macos_backup_v1.py').read_bytes()),'sha256':hashlib.sha256((ROOT/'producer/macos_backup_v1.py').read_bytes()).hexdigest()}==PIN
NAMES={'_OwnerMoneyConsumer','_current_document','_owner_retired_money_missing','_owner_test_archive','_owner_venue_original','_owner_live_round_cost','_owner_daily_money','_owner_scale_markdown'}
class Classification(unittest.TestCase):
 def setUp(self):
  self.f=F.HubBackupTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
  self.ns=dict(Path=Path,sqlite3=sqlite3,re=re,os=os,stat=stat,json=json,hashlib=hashlib,_ri_json=_ri_json,_ri_readonly=_ri_readonly,_ri_time=_ri_time,
   )
  tree=ast.parse(A.compose_retirement_reader(A.ADDON.read_bytes(),(ROOT/'producer/macos_backup_v1.py').read_bytes()))
  selected=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))and n.name in NAMES|{'_owner_bound_retirement_reader'} or isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id in {'_owner_retired_missing_reader','_owner_retirement_reader_pin'}for t in n.targets)]
  exec(compile(ast.Module(body=selected,type_ignores=[]),'actual-assembled-retirement-reader','exec'),self.ns)
 def fixture(self,kind='R187_IMPORT_FAILED'):
  self.path,self.packet,self.ref=self.f.retired_fixture(kind)
  self.digest=self.packet['package_sha256'];self.run=self.packet['run_id']
  # Original backup fixture uses live-synthetic; model the report's real run-id contract.
  oldrun=self.f.run;self.f.run='live-'+'a'*32
  with sqlite3.connect(self.f.paths[1])as c:
   raw=c.execute('SELECT record FROM runs WHERE run_id=?',(oldrun,)).fetchone()[0];record=B.decode(raw);record['run_id']=self.f.run
   c.execute('UPDATE runs SET run_id=?,record=? WHERE run_id=?',(self.f.run,B.wire(record),oldrun))
  path=self.f.root/'09_configs/research_executor_v1/native_live_runtime.json'
  path.write_bytes(B.wire(dict(selected_package_sha256=self.f.digest,preflight={'run_id':self.f.run})));path.chmod(0o600)
  self.engine=dict(selected_stable=True,selected_run_id=self.f.run,selected_package_sha256=self.f.digest,
   selected_source=self.ns['_current_document'](path,16384)[1])
 def classify(self):
  with _ri_readonly(self.f.paths[1])as c:
   row=c.execute('SELECT digest,status,record FROM runs WHERE run_id=?',(self.run,)).fetchone()
   return self.ns['_owner_retired_money_missing'](self.f.root,c,*row,self.engine)
 def money_fixture(self):
  # Keep an executed ledger with an actual closed round but missing cost evidence.
  with sqlite3.connect(self.f.paths[-1])as c:
   c.executescript('DROP TABLE orders;DROP TABLE trades;CREATE TABLE orders(filled REAL,order_filled_date TEXT);CREATE TABLE trades(id INTEGER,pair TEXT,funding_fees REAL,is_open INTEGER,close_date TEXT);')
   c.execute('INSERT INTO orders VALUES(1,"2026-11-16T01:00:00Z")')
   c.execute('INSERT INTO trades VALUES(1,"ETH/USDT:USDT",NULL,0,"2026-11-16T01:00:00Z")')
 def money(self):return self.ns['_owner_daily_money'](self.f.root,'LIVE','2026-11-16T00:00:00Z','2026-11-17T00:00:00Z',self.engine)
 def test_both_original_protocols_are_reused_without_writing_originals(self):
  for kind in ('R187_IMPORT_FAILED','FAILED_UNINITIALIZED_START'):
   if hasattr(self,'packet'):self.f.doCleanups();self.f=F.HubBackupTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
   self.fixture(kind);before=self.path.read_bytes();v=self.classify()
   self.assertEqual(v['status'],'NOT_APPLICABLE');self.assertEqual(v['retirement_packet']['sha256'],B.sha(before));self.assertEqual(self.path.read_bytes(),before)
 def test_no_certificate_keeps_unknown(self):
  self.fixture();self.path.unlink();self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_full_retained_initialized_journal_uses_actual_assembled_reader(self):
  self.fixture('FAILED_UNINITIALIZED_START')
  # A fresh independent fixture keeps the original historical protocol intact.
  other=F.HubBackupTests();other.setUp();self.addCleanup(other.doCleanups)
  path,packet,journal=other.initialized_retired_fixture()
  target=self.f.missing.with_name('entry_attempts.sqlite3');target.write_bytes(journal.read_bytes())
  event=B.decode(base64.b64decode(packet['originals']['rotation']['raw_b64']))
  event['initialized_journal']=B.hub_empty_native_journal(target,os.getuid())
  packet['originals']['rotation']=self.ref(event);self.path.write_bytes(B.wire(packet))
  self.assertEqual(self.classify()['status'],'NOT_APPLICABLE')
  with sqlite3.connect(target)as c:c.execute('INSERT INTO signals VALUES("late","fact")')
  self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_original_packet_without_journal_cannot_exclude_an_empty_journal_on_disk(self):
  self.fixture('FAILED_UNINITIALIZED_START')
  other=F.HubBackupTests();other.setUp();self.addCleanup(other.doCleanups)
  _,_,journal=other.initialized_retired_fixture()
  self.f.missing.with_name('entry_attempts.sqlite3').write_bytes(journal.read_bytes())
  result=self.classify()
  self.assertEqual((result['status'],result['reason']),('UNKNOWN','HUB_MISSING_TRADES_LOAD_EVIDENCE'))
 def test_unloaded_binding_success_for_prepared_is_not_retirement(self):
  self.fixture()
  with sqlite3.connect(self.f.paths[1])as c:
   c.execute('UPDATE runs SET status="PREPARED" WHERE run_id=?',(self.run,))
   self.assertEqual(B.hub_unloaded_binding(c,self.run,self.digest)['status'],'PREPARED')
  self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_current_stopped_run_cannot_be_excluded(self):
  self.fixture();self.engine.update(selected_run_id=self.run,selected_package_sha256=self.digest)
  self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_bad_original_identity_order_funding_or_load_evidence_keeps_unknown(self):
  self.fixture();before=self.path.read_bytes()
  bad=copy.deepcopy(self.packet);bad['record_sha256']='0'*64;self.path.write_bytes(B.wire(bad));self.assertEqual(self.classify()['status'],'UNKNOWN');self.path.write_bytes(before)
  for marker in ('loaded_runtime.json','trades.live.sqlite-wal','entry_attempts.sqlite3'):
   path=self.f.missing.with_name(marker);path.write_bytes(b'present');self.assertEqual(self.classify()['status'],'UNKNOWN');path.unlink()
  with sqlite3.connect(self.f.paths[1])as c:c.execute('INSERT INTO order_events VALUES(?,?,?)',('original',self.run,b'{}'))
  self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_missing_reader_binding_keeps_unknown(self):
  self.fixture();self.ns.pop('_owner_retirement_reader_pin');self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_changed_current_selection_keeps_unknown(self):
  self.fixture();p=Path(self.engine['selected_source']['path']);p.write_bytes(p.read_bytes()+b' ')
  self.assertEqual(self.classify()['status'],'UNKNOWN')
 def test_one_bad_run_does_not_stop_later_full_protocol_or_clear_cost_gap(self):
  self.fixture();self.money_fixture()
  bad='0'*64;run='live-'+'0'*32
  with sqlite3.connect(self.f.paths[1])as c:c.execute('INSERT INTO runs VALUES(?,?,?,?)',(run,B.wire(dict(run_id=run,package_sha256=bad,mode='LIVE',loaded_runtime='UNKNOWN')),bad,'STOPPED'))
  v=self.money();self.assertEqual(v['status'],'UNKNOWN');self.assertIsNone(v['filled_orders']);self.assertIsNone(v['fees']);self.assertIsNone(v['funding']);self.assertIsNone(v['net_profit'])
  retired={row['run_id']:row for row in v['never_loaded_not_applicable']}
  self.assertEqual(set(retired),{self.run})
  self.assertEqual((retired[self.run]['package_sha256'],retired[self.run]['reason']),
                   (self.digest,'HISTORICAL_COMPLETE_NEVER_LOADED_RETIREMENT'))
  gaps={g['package_sha256']:g for g in v['cost_gaps']};self.assertIn(bad,gaps);self.assertEqual(gaps[bad]['run_id'],run)
  self.assertEqual(gaps[bad]['retirement_classification']['status'],'UNKNOWN')
  self.assertNotIn(self.digest,gaps)
  self.assertIn(self.f.digest,gaps);self.assertEqual(v['databases'],[str(self.f.paths[-1])])
  text=self.ns['_owner_scale_markdown']({'scheduled_at':'2026-11-17T00:00:00Z'},{'owner_scale_v1':{'LIVE':v,'TEST':dict(v,never_loaded_not_applicable=[])},'engine':{},'feedback':{}},{'window':{'start':'2026-11-16T00:00:00Z','end':'2026-11-17T00:00:00Z'}},False)
  self.assertIn('全日净额 UNKNOWN USDT',text);self.assertIn('不补零',text)
 def test_live_sql_budget_excludes_time_between_consumer_queries(self):
  tick = [0.0]
  query = ('WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<512) '
           'SELECT n FROM seq')
  with patch('time.monotonic', side_effect=lambda: tick[0]):
   with closing(self.ns['_OwnerMoneyConsumer'](self.f.paths[1])) as c:
    rows = c.execute(query)
    self.assertEqual(next(rows), (1,))
    tick[0] += 3.0
    self.assertEqual(sum(n for n, in rows), sum(range(2, 513)))
    def active_sql(value):
     tick[0] += .01
     return value
    c._connection.create_function('qf_active_sql', 1, active_sql)
    with self.assertRaisesRegex(sqlite3.OperationalError, 'interrupted'):
     c.execute(query.replace('SELECT n FROM seq', 'SELECT SUM(qf_active_sql(n)) FROM seq'))
 def test_rejected_retirement_does_not_discard_its_gap_or_later_valid_database(self):
  self.fixture();self.money_fixture();self.path.unlink();v=self.money()
  self.assertEqual(v['status'],'UNKNOWN');self.assertEqual(v['never_loaded_not_applicable'],[])
  self.assertIn(self.digest,{g['package_sha256']for g in v['cost_gaps']});self.assertEqual(len(v['databases']),1)
if __name__=='__main__':unittest.main(verbosity=2)
