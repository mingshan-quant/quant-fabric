"""Real signed receiver, SQLite pagination, physical retention and reopen tests."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from executor.intake_v1 import Intake
from executor import research_result_v1 as R
from executor import reporting_intake_v1 as M
from producer.contract_v1 import canonical, sign, sha256, ContractError


class ResultCapacity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.key = Ed25519PrivateKey.generate()
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.observed = self.now + timedelta(minutes=2)
        self.at = self.now.isoformat().replace('+00:00', 'Z')
        self.policy = R.Capacity(6000, 12000, 20_000_000, 84_000_000, 128_000_000, write_reserve_bytes=1_048_576)
        self.store = Intake(self.root, research_result_capacity=self.policy)
        with self.store.connect() as c:
            c.execute('INSERT INTO producers VALUES(?,?,?)', (M.RI_PRODUCER,
                self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(), 'SYNTHETIC'))

    def receive(self, raw):
        if self.store.research_result_capacity != self.policy:
            self.store = Intake(self.root, research_result_capacity=self.policy)
        return R.receive_for_intake(self.store, raw, self.policy)

    def envelope(self, i, nonce=None):
        body = dict(candidate_sha256=sha256(str(i).encode()), input_sha256='a'*64,
            evaluation_sha256='b'*64, result_file_sha256='c'*64,
            original_decision=('KEEP', 'TEST', 'REJECT')[i % 3],
            completed_at=self.at, original_ref='synthetic:zero-or-failed:'+str(i))
        return canonical(sign(dict(schema_version=1, kind='RESEARCH_RESULT',
            producer_id=M.RI_PRODUCER, result=body, result_sha256=sha256(canonical(body)),
            sent_at=self.at, nonce=nonce or 'n'+str(i)), self.key))

    def report(self):
        with self.store.connect() as c:
            c.execute('BEGIN')
            return M._ri_research_result_receipts(c, start=self.now, end=self.now,
                                                 observed=self.observed)

    def test_real_4201_receipts_retry_report_reopen_and_backup_restore(self):
        keeper = self.store.connect()
        self.addCleanup(keeper.close)
        self.assertEqual(keeper.execute('PRAGMA journal_mode=WAL').fetchone()[0], 'wal')
        for i in range(4201):
            reply = self.receive(self.envelope(i))
            self.assertFalse(reply['duplicate'])
        original = self.envelope(0)
        first = self.receive(original)
        fresh = self.receive(self.envelope(0, 'retry-new-nonce'))
        self.assertEqual(first['receipt_id'], fresh['receipt_id'])
        self.assertTrue(fresh['duplicate'])
        view = self.report()
        reader = M._ri_readonly(self.store.db)
        try:
            self.assertEqual(view, M._ri_research_result_receipts(reader, start=self.now,
                end=self.now, observed=self.observed))
        finally:
            reader.close()
        self.assertEqual(view['status'], 'READ')
        self.assertEqual(view['accepted_total_as_of_observed'], 4201)
        # Empty interval is zero; KEEP/TEST/REJECT all remain in the denominator.
        self.assertEqual(view['window_original_decisions'], dict(KEEP=0, TEST=0, REJECT=0))
        # The readonly report may checkpoint the earlier WAL on close. Create a
        # committed metadata page through the live keeper to measure a real WAL.
        keeper.execute('PRAGMA user_version=1')
        with self.store.connect() as c:
            self.assertEqual(R.retained_usage(c)['result_transports'], 4202)
            before = R.physical_usage(c)
            wal = Path(str(self.store.db)+'-wal')
            self.assertTrue(wal.is_file())
            self.assertGreater(wal.stat().st_size, 0)
            backup = self.root/'retained-backup.sqlite3'
            with sqlite3.connect(backup) as target:
                c.backup(target)
            retained = R.physical_usage(c, (backup,))
            self.assertGreater(retained, before)
            print('R55 WAL/backup physical:', 'db=', self.store.db.stat().st_size,
                  'wal=', wal.stat().st_size, 'backup=', backup.stat().st_size,
                  'allocated_total_with_backup=', retained)
        self.store = Intake(self.root, research_result_capacity=self.policy)
        self.assertEqual(view, self.report())
        restored = self.root/'restored'; restored.mkdir()
        with sqlite3.connect(backup) as source, sqlite3.connect(restored/'intake.sqlite3') as target:
            source.backup(target)
        recovered = Intake(restored, research_result_capacity=self.policy)
        self.assertEqual(recovered.research_result(original)['receipt_id'], first['receipt_id'])
        with recovered.connect() as c:
            self.assertEqual(R.retained_usage(c)['result_documents'], 4201)
            plan = c.execute('EXPLAIN QUERY PLAN SELECT digest FROM research_results_v1 '
                'WHERE producer=? AND digest>? ORDER BY digest LIMIT 128', (M.RI_PRODUCER, '')).fetchall()
            self.assertTrue(any('INDEX' in row[3] for row in plan))
            print('R55 real SQLite:', sqlite3.sqlite_version, 'rows=4201 transports=4202',
                  'db/index+sidecar bytes=', R.physical_usage(c), 'query_plan=', plan)

    def test_eighty_percent_pressure_and_exact_retry(self):
        self.policy = R.Capacity(5, 20, 100000, 200000, 10000000, write_reserve_bytes=1_048_576)
        raw = self.envelope(0); receipt = self.receive(raw)
        for i in (1, 2):
            self.receive(self.envelope(i))
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.receive(self.envelope(3))
        self.assertEqual(self.receive(raw)['receipt_id'], receipt['receipt_id'])
        with self.store.connect() as c:
            self.assertEqual(R.retained_usage(c)['result_documents'], 3)

    def test_physical_budget_includes_wal_journal_indexes_and_backup(self):
        backup = self.root/'backup'; backup.write_bytes(b'x'*100000)
        with self.store.connect() as c:
            journal = Path(str(self.store.db)+'-journal'); journal.write_bytes(b'x'*20000)
            usage = R.physical_usage(c, (backup,))
            self.assertGreaterEqual(usage, self.store.db.stat().st_size + 120000)
            journal.unlink()
            with self.assertRaisesRegex(ContractError, 'backup_inventory'):
                R.physical_usage(c, (self.root/'missing',))
        self.policy = R.Capacity(6000, 12000, 20000000,
            84000000, 100000, backup_paths=(backup,), write_reserve_bytes=1_048_576)
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.receive(self.envelope(0))

    def test_transport_and_logical_pressure_roll_back_without_losing_identity(self):
        self.policy = R.Capacity(100, 2, 100000, 200000, 10000000, write_reserve_bytes=1_048_576)
        raw = self.envelope(0)
        first = self.receive(raw)
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.receive(self.envelope(0, 'second-transport'))
        self.assertEqual(self.receive(raw)['receipt_id'], first['receipt_id'])
        with self.store.connect() as c:
            self.assertEqual(R.retained_usage(c)['result_transports'], 1)
        self.policy = R.Capacity(100, 100, 100, 200000, 10000000, write_reserve_bytes=1_048_576)
        with self.assertRaisesRegex(ContractError, 'capacity_reached'):
            self.receive(self.envelope(1))
        with self.store.connect() as c:
            self.assertEqual(R.retained_usage(c)['result_documents'], 1)

    def test_corruption_after_first_page_is_whole_source_unknown(self):
        with self.store.connect() as c:
            for i in range(140):
                envelope = json.loads(self.envelope(i))
                body = canonical(envelope['result']); digest = sha256(body)
                receipt = 'research-result-' + sha256(canonical([M.RI_PRODUCER, digest]))
                c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',
                    (M.RI_PRODUCER, digest, receipt, body, self.at))
            c.execute("UPDATE research_results_v1 SET result=? WHERE digest="
                "(SELECT MAX(digest) FROM research_results_v1)", (b'{}',))
        view = self.report()
        self.assertEqual(view['status'], 'UNKNOWN')
        self.assertIsNone(view['accepted_total_as_of_observed'])
        self.assertFalse(view['coverage_complete'])

    def test_rates_unknown_refuse_and_seven_day_formula(self):
        with self.store.connect() as c:
            usage = R.retained_usage(c)
        args = dict(daily_results=10, daily_transports=20, daily_logical_bytes=10000,
                    daily_physical_bytes=20000, daily_full_retained_bytes=10000,
                    usage=dict(usage, total_retained_bytes=0), capacity=self.policy,
                    physical_retained_bytes=100000)
        self.assertTrue(R.seven_day_headroom(**args)['below_pressure_point'])
        for unknown in (None, 'UNKNOWN', True, float('nan'), float('inf'), -1):
            with self.subTest(unknown=unknown), self.assertRaisesRegex(ContractError, 'UNKNOWN'):
                R.seven_day_headroom(**dict(args, daily_results=unknown))
        self.assertFalse(R.seven_day_headroom(**dict(args, daily_results=1000))['below_pressure_point'])

    def test_sql_window_counts_and_stream_hash_preserve_original_rows(self):
        for i in range(3): self.receive(self.envelope(i))
        with self.store.connect() as c:
            c.execute('BEGIN')
            view = M._ri_research_result_receipts(c, start=self.now,
                end=self.now.replace(year=self.now.year+1), observed=self.observed)
            self.assertEqual(view['window_original_decisions'], dict(KEEP=1, TEST=1, REJECT=1))
            known = []
            for producer, digest, receipt, raw, received in c.execute(
                    'SELECT * FROM research_results_v1 ORDER BY digest'):
                body = json.loads(raw)
                known.append(dict(producer_id=producer, result_sha256=digest, receipt_id=receipt,
                    first_received_at=M._ri_z(M._ri_time(received)), original_decision=body['original_decision'],
                    original_completed_at=body['completed_at'], completion_is_producer_claim=True))
            self.assertEqual(view['ledger_projection_sha256'], hashlib.sha256(M._ri_dump(known)).hexdigest())


    def test_migrated_explicit_result_route_pressure_keeps_original_receipt(self):
        import asyncio
        from fastapi import FastAPI
        from executor.api_v1 import router
        from test_research_api_v1 import request
        policy=R.Capacity(2,10,100000,200000,10000000,1_048_576)
        store=Intake(self.root,research_result_capacity=policy)
        app=FastAPI();app.include_router(router(store,research_result_capacity=policy))
        def call(raw):return asyncio.run(request(app,'/api/research/result',raw,content_type='application/json'))
        raw=self.envelope(0);code,first=call(raw);self.assertEqual(code,200)
        code,second=call(self.envelope(1));self.assertEqual(code,422)
        self.assertEqual(call(raw)[1]['receipt_id'],first['receipt_id'])

    def test_explicit_missing_policy_preserves_only_exact_old_transport(self):
        raw=self.envelope(0);first=self.receive(raw)
        missing=Intake(self.root,research_result_capacity=None)
        self.assertEqual(missing.research_result(raw)['receipt_id'],first['receipt_id'])
        for fresh in (self.envelope(1),self.envelope(0,nonce='fresh')):
            with self.assertRaisesRegex(ContractError,'capacity_policy_required'):missing.research_result(fresh)
        with self.store.connect()as c:
            self.assertEqual(R.retained_usage(c)['result_documents'],1)
            self.assertEqual(R.retained_usage(c)['result_transports'],1)
        self.assertEqual(R.Capacity.from_document(self.policy.to_document()).to_document(),self.policy.to_document())

    def test_actual_attach_and_direct_store_share_explicit_policy(self):
        import asyncio
        from fastapi import FastAPI
        from executor.api_v1 import attach,router
        from test_research_api_v1 import request
        project=self.root/'project';app=FastAPI();attach(app,project,research_result_capacity=self.policy)
        store=Intake(project/'14_ledgers/research_intake_v1',research_result_capacity=self.policy)
        with store.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',(M.RI_PRODUCER,self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex(),'SYNTHETIC'))
        raw=self.envelope(0);code,reply=asyncio.run(request(app,'/api/research/result',raw,content_type='application/json'))
        self.assertEqual(code,200);self.assertEqual(store.research_result(raw)['receipt_id'],reply['receipt_id'])
        self.assertEqual(app.state.research_result_capacity,self.policy.to_document())
        with self.assertRaisesRegex(ContractError,'policy_mismatch'):router(store,research_result_capacity=None)



WORK=Path(__file__).resolve().parents[1]
REPORT_POLICY=R.Capacity(6000,12000,20_000_000,84_000_000,128_000_000,1_048_576).to_document()
class ExplicitReportScope(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name).resolve()/'source.sqlite3';self.c=sqlite3.connect(self.path);self.addCleanup(self.c.close)
  self.c.executescript('CREATE TABLE producers(producer TEXT PRIMARY KEY);CREATE TABLE research_results_v1(producer TEXT,digest TEXT,receipt TEXT UNIQUE,result BLOB,first_received_at TEXT,PRIMARY KEY(producer,digest));');self.c.execute('INSERT INTO producers VALUES(?)',(M.RI_PRODUCER,));self.start=M._ri_time('2026-10-30T00:00:00Z');self.end=M._ri_time('2026-10-31T00:00:00Z');self.observed=self.end
 def add(self,producer,i):
  body={'candidate_sha256':hashlib.sha256(str(i).encode()).hexdigest(),'input_sha256':'a'*64,'evaluation_sha256':'b'*64,'original_decision':('KEEP','TEST','REJECT')[i%3],'result_file_sha256':'c'*64,'completed_at':'2026-10-30T01:00:00Z','original_ref':'INERT_ONLY/'+str(i)};raw=M._ri_dump(body);digest=hashlib.sha256(raw).hexdigest();receipt='research-result-'+hashlib.sha256(M._ri_dump([producer,digest])).hexdigest();self.c.execute('INSERT INTO research_results_v1 VALUES(?,?,?,?,?)',(producer,digest,receipt,raw,'2026-10-30T02:00:00+00:00'))
 def read(self,policy=False):return M._ri_research_result_receipts(self.c,start=self.start,end=self.end,observed=self.observed,result_capacity=policy)
 def test_two_registered_original_identity_scopes_and_page_boundary(self):
  for i in range(130):self.add(M.RI_PRODUCER,i)
  old=self.read();early=self.read(REPORT_POLICY);self.assertEqual(early['accepted_total_as_of_observed'],130);self.assertEqual(early['ledger_projection_sha256'],old['ledger_projection_sha256'])
  for i in range(130):self.add('research-01',i)
  self.assertEqual(self.read(REPORT_POLICY)['status'],'UNKNOWN');self.c.execute('INSERT INTO producers VALUES(?)',('research-01',));new=self.read(REPORT_POLICY);self.assertEqual(new['accepted_total_as_of_observed'],260);self.assertEqual(new['window_first_received'],260);self.assertEqual(sum(new['window_original_decisions'].values()),260);self.assertNotEqual(new['ledger_projection_sha256'],old['ledger_projection_sha256']);self.assertEqual(self.read()['ledger_projection_sha256'],old['ledger_projection_sha256']);self.assertEqual(self.read(dict(REPORT_POLICY,results=259))['status'],'UNKNOWN');self.assertEqual(self.read(dict(REPORT_POLICY,logical_bytes=1))['status'],'UNKNOWN');self.assertEqual(new['scope']['producer_ids'],['local-01-qfthin','research-01']);self.assertEqual(new['scope']['global_trial_denominator'],'UNKNOWN');self.assertFalse(new['scope']['cross_identity_candidate_dedup'])
  self.c.execute('INSERT INTO producers VALUES(?)',('unrelated',));self.add('unrelated',1000);self.assertEqual(self.read(REPORT_POLICY)['accepted_total_as_of_observed'],260)
 def test_late_selected_corruption_and_missing_old_registration_are_unknown(self):
  self.c.execute('INSERT INTO producers VALUES(?)',('research-01',))
  for p in (M.RI_PRODUCER,'research-01'):
   for i in range(130):self.add(p,i)
  self.c.execute("UPDATE research_results_v1 SET result=? WHERE producer='research-01' AND digest=(SELECT max(digest) FROM research_results_v1 WHERE producer='research-01')",(b'{}',));self.assertEqual(self.read(REPORT_POLICY)['status'],'UNKNOWN');self.c.execute('DELETE FROM producers WHERE producer=?',(M.RI_PRODUCER,));self.assertEqual(self.read(REPORT_POLICY)['status'],'UNKNOWN')
 def test_expanded_missing_or_malformed_policy_unknown_and_physical_cap_shared(self):
  self.add(M.RI_PRODUCER,0);self.c.commit()
  for policy in [None,True,{},dict(REPORT_POLICY,physical_bytes=True),dict(REPORT_POLICY,unexpected=1),dict(REPORT_POLICY,backup_paths=['relative'])]:self.assertEqual(self.read(policy)['status'],'UNKNOWN')
  small=dict(REPORT_POLICY,physical_bytes=self.path.stat().st_size-1)
  with self.assertRaisesRegex(ValueError,'RI_DATABASE_BOUND'):M._ri_readonly(self.path,result_capacity=small)
  c=M._ri_readonly(self.path,result_capacity=REPORT_POLICY);c.close()
  with self.assertRaisesRegex(ValueError,'RI_RESULT_CAPACITY_POLICY'):M._ri_readonly(self.path,result_capacity=None)
 def test_six_thousand_results_fit_original_sql_budget_with_full_coverage(self):
  self.c.execute('INSERT INTO producers VALUES(?)',('research-01',))
  for p in (M.RI_PRODUCER,'research-01'):
   for i in range(3000):self.add(p,i)
  self.c.commit()
  def bounded():
   c=M._ri_readonly(self.path,result_capacity=REPORT_POLICY)
   try:return M._ri_research_result_receipts(c,start=self.start,end=self.end,observed=self.observed,result_capacity=REPORT_POLICY)
   finally:c.close()
  expected=self.read(REPORT_POLICY);view=bounded()
  self.assertEqual(view,expected);self.assertEqual(view['status'],'READ')
  self.assertTrue(view['coverage_complete']);self.assertEqual(view['accepted_total_as_of_observed'],6000)
  self.assertEqual(view['window_original_decisions'],dict(KEEP=2000,TEST=2000,REJECT=2000))
  # A corrupt last page cannot hide behind a successful prefix or an early cursor.
  self.c.execute("UPDATE research_results_v1 SET result=? WHERE producer='research-01' AND digest=(SELECT max(digest) FROM research_results_v1 WHERE producer='research-01')",(b'{}',));self.c.commit()
  self.assertEqual(bounded()['status'],'UNKNOWN')
 def test_active_capacity_pressure_boundary_keeps_complete_reader(self):
  from types import SimpleNamespace

  policy=dict(REPORT_POLICY,results=16384,transports=32768,logical_bytes=64000000,
   full_retained_bytes=192000000,physical_bytes=640000000,write_reserve_bytes=4000000)
  total=policy['results']*80//100
  self.c.execute('INSERT INTO producers VALUES(?)',('research-01',))
  for i in range(3379):self.add('local-01-qfthin',i)
  for i in range(total-3379):self.add('research-01',i)
  self.c.commit()
  expected=self.read(policy)
  self.assertEqual(expected['status'],'READ')
  # Keep the real SQLite instruction budget independent of runner wall time.
  calls=0
  elapsed=0

  def monotonic():
   nonlocal calls
   calls+=1
   return elapsed+calls/1_000_000

  with patch.object(M,'time',SimpleNamespace(monotonic=monotonic)):
   c=M._ri_readonly(self.path,result_capacity=policy)
   try:
    actual=M._ri_research_result_receipts(c,start=self.start,end=self.end,
     observed=self.observed,result_capacity=policy)
   finally:c.close()
   c=M._ri_readonly(self.path,result_capacity=policy)
   try:
    before_expiry=calls
    elapsed=3
    expired=M._ri_research_result_receipts(c,start=self.start,end=self.end,
     observed=self.observed,result_capacity=policy)
   finally:c.close()
  self.assertEqual(calls-before_expiry,1)
  self.assertEqual(actual,expected)
  self.assertEqual(actual['accepted_total_as_of_observed'],total)
  self.assertEqual(expired['status'],'UNKNOWN')
  self.assertEqual(expired['error_class'],'OperationalError')
  self.assertFalse(expired['coverage_complete'])
  self.assertIsNone(expired['accepted_total_as_of_observed'])
  self.assertIsNone(expired['ledger_projection_sha256'])
 def test_generated_snapshot_runs_expanded_policy_and_scope_without_new_global(self):
  import importlib.util,types
  from unittest.mock import patch
  spec=importlib.util.spec_from_file_location('r55_report_test_fixture',WORK/'tests/test_r44_daily_light_results.py');T=importlib.util.module_from_spec(spec);spec.loader.exec_module(T)
  fixture=T.Results('test_complete_empty_is_real_zero');fixture.setUp();self.addCleanup(fixture.doCleanups);fixture.add(1);fixture.add(1,producer='research-01')
  with sqlite3.connect(fixture.db)as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01','INERT_ONLY','SYNTHETIC'))
  assembler=T.load('r55_scope_assembler',WORK/'tools/r44_daily_light_results_assemble.py')
  hook="\ndef collect_snapshot(view):\n    result={'research_operating_v1':view,'source_watermarks':{}}\n"+assembler.OLD_HOOK+"    return result\n"
  snapshot=T.oldpath.read_bytes()+b'\nimport re\n'+hook.encode();captured={n:(snapshot if n=='reporting_snapshot.py'else('retained-'+n).encode())for n in assembler.EXPECTED};expected={n:assembler.pin(b)for n,b in captured.items()}
  helper=(WORK/'executor/reporting_intake_v1.py').read_bytes()
  # Both source pins belong to this synthetic closure; production uses the
  # separately fixed current-report recipe and its real captured sources.
  with patch.object(assembler,'EXPECTED',expected),patch.object(assembler,'HELPER_SHA256',hashlib.sha256(helper).hexdigest()):out=assembler.build(captured,helper)
  module=types.ModuleType('r55_expanded_snapshot_generated');exec(compile(out['reporting_snapshot.py'],'generated_snapshot.py','exec'),module.__dict__)
  view=module.collect_research_operating_v1(fixture.root,window_start=T.START,window_end=T.END,observed_at=T.NOW,result_capacity=REPORT_POLICY)
  self.assertEqual(view['research_result_receipts']['accepted_total_as_of_observed'],2)
  rendered=module.render_research_operating_v1({'research_operating_v1':view})
  self.assertIn('身份范围=local-01-qfthin/research-01',rendered);self.assertIn('非全球试验分母',rendered)
  for n in captured:
   if n!='reporting_snapshot.py':self.assertEqual(out[n],captured[n])


# These are synthetic source-boundary cases; no Mini adoption or research.
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r41_result_delivery as delivery_fixture
import result_delivery as D
import supply_core as S
import pack_new as P

class MiniOutboxCapacity(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=str(Path(tempfile.gettempdir()).resolve()))
        self.root=delivery_fixture.fixture.fixture(Path(self.temp.name))
    tearDown=delivery_fixture.Delivery.tearDown
    make_result=delivery_fixture.Delivery.make_result
    ready=delivery_fixture.Delivery.ready
    queue=delivery_fixture.Delivery.queue

    def expanded(self):
        self.ready()
        self.capacity=R.Capacity(20000,30000,100_000_000,200_000_000,512_000_000,1_048_576)
        policy=S.load(self.root/'freeze/result_delivery.json');policy['capacity']=self.capacity.to_document();S.atomic(self.root/'freeze/result_delivery.json',policy)
        self.hub=Intake(self.hub.directory,research_result_capacity=self.capacity)

    def test_full_writer_uses_same_lock_budget_and_never_resigns_old_package(self):
        self.job,self.result=self.make_result();key=Ed25519PrivateKey.generate();seen=[]
        delivery_fixture.fixture.synthetic_analysis_contract(self.root,self.result)
        S.atomic(self.root/'items'/self.job['item']/'result.json',self.result)
        policy=dict(schema_version=1,enabled=True,path='/api/research/result',compatible_reader_commit='a'*40,authority_ref='SYNTHETIC',capacity=REPORT_POLICY,full_package_candidates={self.result['candidate_hash']:'SYNTHETIC_DIAGNOSTIC'})
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        root=self.root
        class GuardedKey:
            def sign(_,raw):
                try:
                    with S.lock(root/'state/.core-result-queue.lock',wait=False):raise AssertionError('full writer lacked shared queue lock')
                except BlockingIOError:seen.append('LOCKED')
                return key.sign(raw)
        first=P.package(self.root,self.job['item'],self.job['param_id'],GuardedKey());archive=Path(first['zip']).read_bytes();self.assertEqual(seen,['LOCKED'])
        policy['capacity']=None;S.atomic(self.root/'freeze/result_delivery.json',policy)
        self.assertEqual(P.package(self.root,self.job['item'],self.job['param_id'],object()),first)
        self.assertEqual(Path(first['zip']).read_bytes(),archive)

    def test_missing_full_writer_policy_fails_before_signing_or_new_package_files(self):
        self.job,self.result=self.make_result()
        policy=dict(schema_version=1,enabled=True,path='/api/research/result',compatible_reader_commit='a'*40,authority_ref='SYNTHETIC',capacity=None,full_package_candidates={self.result['candidate_hash']:'SYNTHETIC_DIAGNOSTIC'})
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        with self.assertRaisesRegex(ValueError,'capacity_policy_required'):P.package(self.root,self.job['item'],self.job['param_id'],object())
        self.assertFalse(list((self.root/'packages').glob('*')))

    def test_retained_4096_rows_and_8192_signed_transports_cross_old_bounds(self):
        self.expanded()
        # Retained synthetic completed stubs count; none is deleted to pass.
        outbox=self.root/'outbox';outbox.mkdir(exist_ok=True)
        for i in range(4096):(outbox/('retained-'+str(i)+'.result-queued')).write_bytes(canonical({'item':'retained-'+str(i),'status':'VERIFIED'}))
        row=self.queue();self.assertEqual(len(list(outbox.glob('*.result-queued'))),4097)
        directory=outbox/'result_transports';directory.mkdir()
        for i in range(8192):
            env=sign(dict(schema_version=1,kind='RESEARCH_RESULT',producer_id=row['producer_id'],result=row['result'],result_sha256=row['result_sha256'],sent_at='2026-10-31T00:00:00Z',nonce='retained-'+str(i)),self.key)
            raw=canonical(env);(directory/(sha256(raw)+'.json')).write_bytes(raw)
        captured=[]
        reply=D.upload_once(self.root,opener=delivery_fixture.Delivery.opener(self,captured),signer=self.key)
        self.assertEqual(reply['state'],'VERIFIED');self.assertEqual(len(captured),1)
        self.assertEqual(len(list(directory.glob('*.json'))),8193)
        saved=S.load(next(p for p in outbox.glob('*.result-queued')if S.load(p).get('item')==self.job['item']))
        self.assertEqual(saved['result'],row['result']);self.assertEqual(saved['receipt']['result_sha256'],row['result_sha256'])
        with self.hub.connect()as c:self.assertEqual(R.retained_usage(c)['result_documents'],1)

    def test_real_http_two_capacity_failures_resume_same_result_after_budget_change(self):
        import asyncio,io,urllib.error
        from fastapi import FastAPI
        from executor.api_v1 import router
        from test_research_api_v1 import request
        self.expanded();row=self.queue();large=self.capacity
        tiny=R.Capacity(1,10,100000,200000,10000000,1_048_576)
        target=Intake(self.hub.directory,research_result_capacity=tiny);app=FastAPI();app.include_router(router(target));captured=[]
        class Response:
            status=200
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return self.raw[:n]
        class Open:
            def open(_,req,timeout):
                captured.append(req.data);code,body=asyncio.run(request(app,'/api/research/result',req.data,content_type='application/json'))
                if code!=200:raise urllib.error.HTTPError(req.full_url,code,'synthetic ASGI result',{},io.BytesIO(canonical(body)))
                response=Response();response.raw=canonical(body);return response
        path=next((self.root/'outbox').glob('*.result-queued'))
        for _ in range(2):
            self.assertEqual(D.upload_once(self.root,opener=Open,signer=self.key)['state'],'RETRY')
            saved=S.load(path);self.assertEqual(saved['last_error_detail']['category'],'CAPACITY');saved['next_attempt_epoch']=0;S.atomic(path,saved)
        app=FastAPI();app.include_router(router(Intake(self.hub.directory,research_result_capacity=large)))
        self.assertEqual(D.upload_once(self.root,opener=Open,signer=self.key)['state'],'VERIFIED')
        saved=S.load(path);self.assertEqual(saved['result_sha256'],row['result_sha256']);self.assertEqual(len({json.loads(raw)['result_sha256']for raw in captured}),1)
        receipt=saved['receipt']['receipt_id'];self.assertEqual(self.hub.research_result(captured[-1])['receipt_id'],receipt)
        with self.hub.connect()as c:self.assertEqual(R.retained_usage(c)['result_documents'],1)

    def test_missing_expanded_policy_refuses_new_work_but_old_queued_bytes_survive(self):
        self.expanded();row=self.queue();path=next((self.root/'outbox').glob('*.result-queued'));before=path.read_bytes()
        policy=S.load(self.root/'freeze/result_delivery.json');policy['capacity']=None;S.atomic(self.root/'freeze/result_delivery.json',policy)
        self.assertEqual(self.queue()['result_sha256'],row['result_sha256'])
        self.assertEqual(D.upload_once(self.root,signer=object())['state'],'RESULT_CAPACITY_NOT_CONFIGURED');self.assertEqual(path.read_bytes(),before)
        with self.assertRaisesRegex(ValueError,'capacity_policy_required'):D._budget(self.root,None,add_results=1)

    def test_expanded_attempt_reuses_exact_original_trial_and_rejects_conflicts(self):
        self.job,self.result=self.make_result();attempt='a'*64
        self.result.update(attempt_id=attempt,item=self.job['item'],research_status='LOCAL_UNSIGNED_COMPLETE',completed_at='2026-10-31T00:00:00Z')
        source=self.root/'items'/self.job['item']/'result.json';S.atomic(source,self.result);full=S.file_hash(source)
        policy=dict(schema_version=1,enabled=True,path='/api/research/result',compatible_reader_commit='a'*40,authority_ref='SYNTHETIC',capacity=REPORT_POLICY)
        S.atomic(self.root/'freeze/result_delivery.json',policy)
        S.update_job(self.root,self.result['candidate_hash'],status='LOCAL_RESULT_READY',attempt_id=attempt,result_sha256=full,**self.result['input_binding'])
        trial={k:self.result[k]for k in('item','candidate_hash','attempt_id','research_status')};trial.update(classification='RESEARCH_ITEM',result_sha256=full,first_discovery_countable=False)
        ledger=self.root/'records/qfthin_research.jsonl';S.append_once(ledger,trial,'attempt_id',attempt);original=ledger.read_bytes()
        first=self.queue();self.assertEqual(self.queue()['result_sha256'],first['result_sha256']);self.assertEqual(ledger.read_bytes(),original);self.assertEqual(json.loads(original)['result_sha256'],full)
        for wrong in (original+original,b'',canonical(dict(trial,result_sha256='f'*64))+b'\n'):
            ledger.write_bytes(wrong)
            with self.assertRaisesRegex(ValueError,'original_trial_inspect_required'):self.queue()
        ledger.write_bytes(original);S.update_job(self.root,self.result['candidate_hash'],result_sha256='f'*64)
        with self.assertRaisesRegex(ValueError,'original_trial_inspect_required'):self.queue()



import test_r41_capacity as archive_fixture
class ExpandedArchiveBudget(unittest.TestCase):
    setUp=archive_fixture.Capacity.setUp
    tearDown=archive_fixture.Capacity.tearDown
    configure=archive_fixture.Capacity.configure
    fill=archive_fixture.Capacity.fill
    make=archive_fixture.Capacity.make
    rows=archive_fixture.Capacity.rows
    def test_explicit_budget_replaces_shared_64mb_guard_and_preserves_32_turnover_restore(self):
        capacity=R.Capacity(6000,12000,20_000_000,84_000_000,128_000_000,1_048_576)
        self.store=Intake(self.store.directory,research_result_capacity=capacity)
        with patch('executor.intake_v1.MAX_STORED_ARCHIVE_BYTES',1):
            archive_fixture.Capacity.test_actual_32_turnover_preserves_receipts_and_original_consumer_restores(self)
        with self.store.connect()as c:
            from executor.rejected_retention_v1 import retention_usage
            usage=retention_usage(c);self.assertEqual(usage['active_packages'],32)
            self.assertGreater(R.physical_usage(c),usage['recovery_archive_bytes'])

if __name__ == '__main__': unittest.main(verbosity=2)
