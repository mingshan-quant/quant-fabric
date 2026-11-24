"""Synthetic SQLite/read-only report tests; no network, writer service or keys."""
from pathlib import Path
import ast,copy,hashlib,importlib.util,json,sqlite3,sys,tempfile,unittest
from unittest.mock import patch

C=Path(__file__).resolve().parents[1]
SOURCE=C/'source/executor/reporting_intake_v1.py'
if not SOURCE.is_file():SOURCE=C/'executor/reporting_intake_v1.py'
ASSEMBLER=C/'assemble_snapshot.py'
if not ASSEMBLER.is_file():ASSEMBLER=C/'tools/r44_daily_light_results_assemble.py'
(C/'test-tmp').mkdir(exist_ok=True)
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
activity=C/'tests/source_fixtures/research_activity_v1.py'
assert hashlib.sha256(activity.read_bytes()).hexdigest()=='56897f8b1fda2357f611b4d71c86e4512dfa42ad5b7b4263ed2fed4b452978e1'
ACTIVITY=load('frozen_actual_activity',activity)
def load_helper(name,path):
 # Bind the exact frozen activity implementation without replacing global
 # producer modules that other CI tests may import in the same interpreter.
 tree=ast.parse(path.read_bytes());imports=[n for n in tree.body if isinstance(n,ast.ImportFrom)and n.module=='producer.research_activity_v1']
 assert len(imports)==1 and [a.name for a in imports[0].names]==['evaluate_research_activity']
 tree.body.remove(imports[0])
 from types import ModuleType
 module=ModuleType(name);module.__file__=str(path);module.evaluate_research_activity=ACTIVITY.evaluate_research_activity
 exec(compile(tree,str(path),'exec'),module.__dict__)
 return module
oldpath=C/'tests/source_fixtures/reporting_intake_original.py'
assert hashlib.sha256(oldpath.read_bytes()).hexdigest()=='c082ce679b1481c96402ac4696ace8a1bc6f3d7dea1a77b15f62fdf755c2c5a9'
OLD=load_helper('old_ri',oldpath);M=load_helper('candidate_ri',SOURCE)
START='2026-10-21T22:00:00Z';END='2026-10-22T22:00:00Z';NOW='2026-10-22T22:05:00Z'
def raw(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def sha(x):return hashlib.sha256(x).hexdigest()

class Results(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=C/'test-tmp');self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
  self.db=self.root/'14_ledgers/research_intake_v1/intake.sqlite3';self.db.parent.mkdir(parents=True)
  with sqlite3.connect(self.db)as c:
   c.executescript('''CREATE TABLE producers(producer TEXT PRIMARY KEY,pubkey TEXT,evidence TEXT);
    CREATE TABLE packages(digest TEXT PRIMARY KEY,producer TEXT,receipt TEXT,status TEXT,reason TEXT,checks TEXT,manifest BLOB,archive BLOB);
    CREATE TABLE events(id INTEGER PRIMARY KEY,receipt TEXT,status TEXT,at TEXT,evidence TEXT);
    CREATE TABLE summary_v2_documents(producer TEXT,business_date TEXT,revision INTEGER,body_sha256 TEXT,receipt TEXT,report BLOB,first_received_at TEXT);
    CREATE TABLE summary_v2_heads(producer TEXT,business_date TEXT,revision INTEGER,body_sha256 TEXT,receipt TEXT);
    CREATE TABLE research_results_v1(producer TEXT,digest TEXT,receipt TEXT,result BLOB,first_received_at TEXT,PRIMARY KEY(producer,digest));
    CREATE TABLE research_result_transports_v1(producer TEXT,nonce TEXT,digest TEXT,receipt TEXT,envelope BLOB,received_at TEXT);''')
   c.execute('INSERT INTO producers VALUES(?,?,?)',(M.RI_PRODUCER,'PUBLIC_FIXTURE_ONLY','SYNTHETIC'))
 def add(self,i=1,decision='TEST',received='2026-10-22T21:00:00+00:00',completed='2026-10-22T20:59:00Z',producer=M.RI_PRODUCER,ref=None):
  body=dict(candidate_sha256=sha(str(i).encode()),input_sha256='a'*64,evaluation_sha256='b'*64,result_file_sha256='c'*64,original_decision=decision,completed_at=completed,original_ref='original:'+str(i)if ref is None else ref)
  digest=sha(raw(body));receipt='research-result-'+sha(raw([producer,digest]))
  with sqlite3.connect(self.db)as c:c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',(producer,digest,receipt,raw(body),received))
  return digest,receipt,body
 def collect(self,mod=M,**kw):return mod.collect_research_operating_v1(self.root,window_start=START,window_end=END,observed_at=kw.pop('observed',NOW),**kw)
 def rr(self):return self.collect()['research_result_receipts']
 def assert_unknown(self):
  r=self.rr();self.assertEqual(r['status'],'UNKNOWN');self.assertIsNone(r['window_first_received']);self.assertIsNone(r['window_original_decisions']);self.assertFalse(r['coverage_complete'])
 def test_three_decisions_and_package_summary_semantics_unchanged(self):
  for i,d in enumerate(('KEEP','TEST','REJECT')):self.add(i,d)
  old=self.collect(OLD);v=self.collect();r=v['research_result_receipts']
  self.assertEqual(r['window_first_received'],3);self.assertEqual(r['window_original_decisions'],{'KEEP':1,'TEST':1,'REJECT':1})
  for key in('intake','counts','last_worker_supply_at','research_activity','floor','simulation','live'):self.assertEqual(v[key],old[key])
  self.assertIsNone(v['counts']['effective_bytes']);self.assertIsNone(r['effective_research_bytes']);self.assertEqual(r['execution_qualification'],'NOT_GRANTED')
  self.assertIn('原裁决KEEP/TEST/REJECT=1/1/1',M.render_research_operating_v1({'research_operating_v1':v},frontpage=True))
 def test_complete_empty_is_real_zero(self):
  r=self.rr();self.assertEqual(r['status'],'READ');self.assertEqual(r['accepted_total_as_of_observed'],0);self.assertEqual(r['window_first_received'],0);self.assertIsNone(r['source_at'])
 def test_missing_result_table_is_unknown_and_does_not_degrade_package_intake(self):
  with sqlite3.connect(self.db)as c:c.execute('DROP TABLE research_results_v1')
  self.assert_unknown();self.assertEqual(self.collect()['intake']['status'],'READ')
 def test_missing_database_is_not_created(self):
  self.db.unlink();self.assert_unknown();self.assertFalse(self.db.exists())
 def test_same_name_view_or_wrong_schema_refuses(self):
  with sqlite3.connect(self.db)as c:
   c.execute('ALTER TABLE research_results_v1 RENAME TO other');c.execute('CREATE VIEW research_results_v1 AS SELECT * FROM other')
  self.assert_unknown()
  with sqlite3.connect(self.db)as c:c.execute('DROP VIEW research_results_v1');c.execute('CREATE TABLE research_results_v1(producer TEXT)')
  self.assert_unknown()
 def test_different_producer_does_not_enter_selected_projection(self):
  self.add(producer='different-producer');self.assertEqual(self.rr()['window_first_received'],0)
 def test_result_transports_do_not_change_count_or_first_receipt_or_hash(self):
  digest,receipt,_=self.add();before=self.rr()
  with sqlite3.connect(self.db)as c:
   for i in range(20):c.execute('INSERT INTO research_result_transports_v1 VALUES(?,?,?,?,?,?)',(M.RI_PRODUCER,str(i),digest,receipt,b'UNREAD_TRANSPORT','2026-10-22T22:04:00Z'))
  self.assertEqual(before,self.rr())
 def test_window_boundaries_future_receipt_and_late_completion(self):
  self.add(1,received=START);self.add(2,received=END);self.add(3,received='2026-10-22T22:06:00Z')
  self.add(4,received='2026-10-22T22:01:00Z',completed='2026-10-21T23:00:00Z')
  r=self.rr();self.assertEqual(r['window_first_received'],1);self.assertEqual(r['accepted_total_as_of_observed'],3);self.assertEqual(r['last_first_received_at'],'2026-10-22T22:01:00Z')
  projected=M.project_research_operating_v1(self.collect(),as_of=END)
  self.assertEqual(projected['research_result_receipts']['window_first_received'],1)
 def test_original_legal_completed_ahead_of_receipt_is_not_new_refusal(self):
  self.add(received='2026-10-22T22:04:00+00:00',completed='2026-10-22T22:06:00Z')
  r=self.rr();self.assertEqual(r['status'],'READ');self.assertEqual(r['accepted_total_as_of_observed'],1);self.assertEqual(r['last_receipt']['original_completed_at'],'2026-10-22T22:06:00Z')
 def test_completion_requires_original_UTC_Z_contract(self):
  self.add(completed='2026-10-22T20:59:00+00:00');self.assert_unknown()
 def test_original_ref_unicode_preserves_original_canonical_restrictions(self):
  for value in('original:\ufdd0','original:\ufdef','original:\ufffe','original:\U0001ffff','original:\U0010fffe'):
   with self.subTest(value=repr(value)):
    self.add(ref=value);self.assert_unknown()
    with sqlite3.connect(self.db)as c:c.execute('DELETE FROM research_results_v1')
  self.add(ref='原件:研究结果🙂');self.assertEqual(self.rr()['status'],'READ')
 def test_old_result_stays_old_when_collection_is_new(self):
  self.add(received='2026-10-20T21:00:00+00:00');a=self.collect();b=self.collect(observed='2026-10-23T22:05:00Z')
  for r in(a['research_result_receipts'],b['research_result_receipts']):self.assertEqual(r['source_at'],'2026-10-20T21:00:00Z');self.assertEqual(r['window_first_received'],0)
  self.assertEqual(a['research_result_receipts']['current_health']['state'],'STALE')
  self.assertEqual(a['research_result_receipts']['ledger_projection_sha256'],b['research_result_receipts']['ledger_projection_sha256'])
 def test_only_result_change_updates_its_source_watermark_not_package_source(self):
  a=self.collect();self.add();b=self.collect()
  self.assertNotEqual(a['sources']['research_result_receipts']['ledger_projection_sha256'],b['sources']['research_result_receipts']['ledger_projection_sha256'])
  self.assertNotEqual(a['projection_sha256'],b['projection_sha256']);self.assertEqual(a['sources']['research_intake'],b['sources']['research_intake'])
 def test_fresh_result_recency_does_not_promote_old_package_or_worker_activity(self):
  self.add(received='2026-10-22T22:04:00Z');v=self.collect()
  self.assertEqual(v['research_result_receipts']['current_health']['state'],'FRESH')
  self.assertEqual(v['intake']['current_health']['state'],'UNKNOWN');self.assertEqual(v['research_activity']['state'],'pending')
 def test_read_only_same_transaction_and_original_database_bytes(self):
  self.add();before=self.db.read_bytes();seen=[];real=M._ri_research_result_receipts
  def watch(c,**kw):seen.append((c.in_transaction,c.execute('PRAGMA query_only').fetchone()[0]));return real(c,**kw)
  with patch.object(M,'_ri_research_result_receipts',watch):self.collect()
  self.assertEqual(seen,[(True,1)]);self.assertEqual(before,self.db.read_bytes());self.assertFalse(Path(str(self.db)+'-journal').exists())
 def test_old_frozen_snapshot_both_renderer_paths_are_byte_identical(self):
  v=self.collect(OLD);report={'report_id':'SYNTHETIC_OLD','research_operating_v1':v}
  for front in(False,True):self.assertEqual(M.render_research_operating_v1(report,frontpage=front),OLD.render_research_operating_v1(report,frontpage=front))
  self.assertEqual(M.frontpage_research_operating_v1(report),OLD.frontpage_research_operating_v1(report))
 def test_hash_receipt_decision_json_or_type_corruption_is_whole_source_unknown(self):
  digest,receipt,body=self.add();valid=raw(body)
  cases=[('digest','0'*64),('receipt','wrong'),('result',valid+b' '),('result',b'{}'),('result',valid.decode()),('result',b''),('result',b'{"a":1,"a":2}'),('result',b'['*40+b']'*40)]
  bad=dict(body,original_decision='LIVE');cases.append(('result',raw(bad)))
  for column,value in cases:
   with self.subTest(column=column,value=str(value)[:30]):
    with sqlite3.connect(self.db)as c:c.execute('UPDATE research_results_v1 SET '+column+'=?',(value,))
    self.assert_unknown()
    with sqlite3.connect(self.db)as c:c.execute('UPDATE research_results_v1 SET digest=?,receipt=?,result=?',(digest,receipt,valid))
 def test_duplicate_receipt_or_digest_in_unconstrained_table_refuses(self):
  self.add()
  with sqlite3.connect(self.db)as c:
   c.execute('ALTER TABLE research_results_v1 RENAME TO original');c.execute('CREATE TABLE research_results_v1 AS SELECT * FROM original');c.execute('INSERT INTO research_results_v1 SELECT * FROM original')
  self.assert_unknown()
 def test_4097_results_and_12001_body_and_8MB_read_bound_refuse(self):
  with sqlite3.connect(self.db)as c:
   c.executemany('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',[(M.RI_PRODUCER,str(i),str(i),b'{}',START)for i in range(4097)])
  self.assert_unknown()
  with sqlite3.connect(self.db)as c:c.execute('DELETE FROM research_results_v1');c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',(M.RI_PRODUCER,'x','x',b'x'*12001,START))
  self.assert_unknown()
  with sqlite3.connect(self.db)as c:c.execute('UPDATE research_results_v1 SET result=?',(b'x'*8000001,))
  self.assert_unknown()
 def test_unregistered_selected_producer_is_unknown(self):
  with sqlite3.connect(self.db)as c:c.execute('DELETE FROM producers')
  self.assert_unknown()
 def test_result_source_failure_does_not_clear_existing_research_fault(self):
  v=self.collect(activity_snapshot={'owner':'SYNTHETIC','faults':[{'event_id':'f1','source_at':'2026-10-22T21:59:00Z','ref':'original:f1','reason':'unresolved'}]})
  self.assertEqual(v['research_activity']['color'],'red');self.assertEqual(v['research_result_receipts']['status'],'READ')
 def test_result_SQL_timeout_is_unknown_without_changing_package_projection(self):
  real=M._ri_research_result_receipts
  def time_out(c,**kw):
   class Broken:
    def execute(self,*a,**k):raise sqlite3.OperationalError('interrupted')
   return real(Broken(),**kw)
  before=self.collect(OLD)
  with patch.object(M,'_ri_research_result_receipts',time_out):v=self.collect()
  self.assertEqual(v['intake'],before['intake']);self.assertEqual(v['research_result_receipts']['status'],'UNKNOWN')

class Assembly(unittest.TestCase):
 def setUp(self):self.a=load('snapshot_assembler',ASSEMBLER)
 def test_default_OFF_before_filesystem(self):
  with patch.object(Path,'read_bytes',side_effect=AssertionError('read before seal')),self.assertRaisesRegex(ValueError,'DEFAULT_OFF'):self.a.main()
 def test_whole_W_source_or_missing_closed_member_refuses(self):
  with self.assertRaisesRegex(ValueError,'COMPLETE_ORIGINAL_FIVE_PIN'):self.a.build({},SOURCE.read_bytes())
  with self.assertRaisesRegex(ValueError,'FIXED_SOURCE_PIN'):self.a.adapt(oldpath.read_bytes(),SOURCE.read_bytes())
 def test_exact_ast_replacement_new_watermark_and_unchanged_other_four(self):
  # Source-faithful synthetic closure; only the test's expected full-source
  # pins are patched. The production assembler constants remain fixed.
  hook="\ndef collect_snapshot(view):\n    result={'research_operating_v1':view,'source_watermarks':{}}\n"+self.a.OLD_HOOK+"    result['source_identity']=hashlib.sha256(_ri_dump(result['source_watermarks'])).hexdigest()\n    return result\n"
  snapshot=oldpath.read_bytes()+b'\nimport re\n'+hook.encode()
  captured={n:(snapshot if n=='reporting_snapshot.py'else ('retained-'+n).encode())for n in self.a.EXPECTED}
  expected={n:self.a.pin(b)for n,b in captured.items()};helper=SOURCE.read_bytes()
  with patch.object(self.a,'EXPECTED',expected),patch.object(self.a,'HELPER_SHA256',sha(helper)):
   out=self.a.build(captured,helper)
   with self.assertRaisesRegex(ValueError,'FIXED_SOURCE_PIN'):
    self.a.build(captured,helper+b'\n')
  for n in captured:
   if n!='reporting_snapshot.py':self.assertEqual(out[n],captured[n])
  before=self.a.funcs(snapshot);after=self.a.funcs(out['reporting_snapshot.py'])
  allowed=set(self.a.CHANGED)|{self.a.ADDED,'collect_snapshot'}
  for n,node in before.items():
   if n not in allowed:self.assertEqual(ast.dump(node,include_attributes=False),ast.dump(after[n],include_attributes=False))
  self.assertEqual(out['reporting_snapshot.py'].decode().count(self.a.NEW_HOOK),1)
  fn=after['collect_snapshot'];ns={'hashlib':hashlib,'_ri_dump':raw};exec(compile(ast.Module(body=[fn],type_ignores=[]),'synthetic_hook','exec'),ns)
  first={'sources':{'research_intake':{'status':'READ'},'research_result_receipts':{'ledger_projection_sha256':'a'*64}}}
  later=copy.deepcopy(first);later['sources']['research_result_receipts']['ledger_projection_sha256']='b'*64
  a=ns['collect_snapshot'](first);b=ns['collect_snapshot'](later)
  self.assertNotEqual(a['source_identity'],b['source_identity']);self.assertEqual(a['source_watermarks']['research_operating_v1'],b['source_watermarks']['research_operating_v1'])
  with tempfile.TemporaryDirectory(dir=C/'test-tmp')as temp:
   root=Path(temp);(root/'inputs/current').mkdir(parents=True);(root/'source/executor').mkdir(parents=True)
   for n,data in captured.items():(root/'inputs/current'/n).write_bytes(data)
   (root/'source/executor/reporting_intake_v1.py').write_bytes(helper)
   with patch.object(self.a,'__file__',str(root/'assemble_snapshot.py')),patch.object(self.a,'EXPECTED',expected),patch.object(self.a,'HELPER_SHA256',sha(helper)),patch.object(self.a,'MAIN_CURRENT_CLOSURE_PINS',expected),patch.object(self.a.os,'geteuid',return_value=501),patch.object(self.a.sys,'argv',['assemble_snapshot.py']):
    reply=self.a.main();generated=Path(reply['output']);self.assertFalse(reply['published'])
    self.assertEqual({p.name for p in generated.iterdir()},set(captured)|{'BUILD_RECEIPT.json'})
    for n,data in out.items():self.assertEqual((generated/n).read_bytes(),data)
    with self.assertRaises(FileExistsError):self.a.main()

if __name__=='__main__':unittest.main(verbosity=2)
