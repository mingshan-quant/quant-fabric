"""Original selection/CAS with real files/SQLite; host and venue are isolated seams."""
from contextlib import ExitStack, nullcontext
from dataclasses import asdict
from datetime import datetime, timezone
from functools import partialmethod
import json
import base64
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
from executor import freqtrade_consumer as C, freqtrade_native_supervisor as N
from executor import native_test_rotation as T, native_recovery_v1 as R
from executor import live_account_v1 as L, live_selection_v1 as S, live_ctl
from executor.position_policy import dynamic_policy
from producer.contract_v1 import ContractError, canonical, sha256
from test_native_supervisor import limits


class ForecastDeclaration(unittest.TestCase):
    def test_missing_wrong_dynamic_or_duplicate_horizon_is_not_a_forecast(self):
        scope = {'account_policy': dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)}
        for body in ('pass', 'trade_horizon = 15', 'trade_horizon = True',
                     'trade_horizon = int("60")', 'trade_horizon = 60\n    trade_horizon = 15',
                     'trade_horizon = 60\n    trade_horizon: int = 15',
                     'trade_horizon = 60\n    trade_horizon += 15',
                     'trade_horizon = 60\n    del trade_horizon',
                     'trade_horizon = 60\n    (trade_horizon, other) = (15, 0)',
                     'trade_horizon = 60\n    del (trade_horizon, other)',
                     'trade_horizon = 60\n    def trade_horizon(self): return 15'):
            with self.subTest(body=body), self.assertRaisesRegex(ContractError, 'policy_strategy_mismatch'):
                C._policy_strategy('class Actual:\n    '+body, 'Actual', scope)
        C._policy_strategy('class Actual:\n    trade_horizon = 60', 'Actual', scope)
        C._policy_strategy('class Actual:\n    trade_horizon: int = 60', 'Actual', scope)
        with self.assertRaisesRegex(ContractError,'policy_strategy_mismatch'):
            C._policy_strategy('class Other:\n    trade_horizon = 60', 'Actual', scope)
        C._policy_strategy('class Rule:\n    pass', 'Rule', {'account_policy': dynamic_policy()})

    def test_actual_prepare_rejects_before_filesystem_or_run_insert_without_import(self):
        from test_freqtrade_consumer import IntakeFixture, NOW
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); intake = IntakeFixture(root/'intake.db')
            consumer = C.Consumer(intake, root/'consumer')
            source = b'raise RuntimeError("MUST_NOT_EXECUTE")\nclass DiagnosticStrategy:\n    pass\n'
            digest, _, _ = intake.add(strategy=source)
            scope = {'account_policy': dynamic_policy(algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60)}
            with patch.object(C, 'verify'), patch('executor.native_prepare_profile.prepare_profile',
                    return_value=({'account_gate_scope': scope}, {})):
                with self.assertRaisesRegex(ContractError, 'native_forecast_policy_strategy_mismatch'):
                    consumer.prepare(digest, now=NOW, native_profile=root/'protected-profile')
            self.assertFalse((consumer.directory/digest).exists())
            with consumer.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM runs').fetchone()[0], 0)

    def test_preexisting_prepared_mismatch_is_not_reused_but_loaded_history_stays_manageable(self):
        from test_freqtrade_consumer import IntakeFixture, NOW
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();intake=IntakeFixture(root/'intake.db')
            consumer=C.Consumer(intake,root/'consumer')
            digest,_,_=intake.add(strategy=b'class DiagnosticStrategy:\n    pass\n')
            with patch.object(C,'verify'):
                record=consumer.prepare(digest,now=NOW)
                record['account_gate_scope']={'environment':'TEST','account_policy':dynamic_policy(
                    algorithm='FORECAST_HORIZON_EXPOSURE_V1',horizon_minutes=60)}
                with consumer.connect()as c:
                    c.execute('UPDATE runs SET record=? WHERE digest=?',(json.dumps(record),digest))
                before=(consumer.directory/digest/'input/strategies/strategy.py').read_bytes()
                with self.assertRaisesRegex(ContractError,'policy_strategy_mismatch'):
                    consumer.prepare(digest,now=NOW)
                with consumer.connect()as c:c.execute("UPDATE runs SET status='RUNNING' WHERE digest=?",(digest,))
                self.assertTrue(consumer.prepare(digest,now=NOW)['resumed'])
                self.assertEqual((consumer.directory/digest/'input/strategies/strategy.py').read_bytes(),before)


class FailedUninitializedSelection(unittest.TestCase):
    def setUp(self):
        from test_freqtrade_consumer import IntakeFixture
        from test_live_first_entry_v1 import LiveFirstPreparation, install_holdout_receipt

        signed = LiveFirstPreparation()
        self.addCleanup(signed.doCleanups)
        signed.setUp()
        self.c = signed.consumer
        self.root, self.db = self.c.directory, self.c.db
        profile = json.loads(signed.profile.read_bytes())
        profile.update(account_id='same', source_commit='c'*40, account_policy=dynamic_policy(
            algorithm='FORECAST_HORIZON_EXPOSURE_V1', horizon_minutes=60))
        signed.profile.write_bytes(canonical(profile))
        source = b'class DiagnosticStrategy:\n    trade_horizon = 60\n'
        with patch.object(IntakeFixture, 'add', partialmethod(IntakeFixture.add, strategy=source)):
            self.new, files = signed.package()
        self.receipt, _ = install_holdout_receipt(self.c, self.new, signed.profile, files, signed.now, signed.expiry)
        self.following = self.c._authoritative(signed.prepare(self.new))
        self.old = 'a'*64
        self.record = dict(mode='LIVE', account_execution_role='ORIGINAL_STRATEGY', package_sha256=self.old,
                           run_id='live-old', account_gate_scope=dict(self.following['account_gate_scope'],
                           package_sha256=self.old, run_id='live-old'))
        with self.c.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)', (self.old, self.record['run_id'], 'UNVERIFIED',
                      signed.now.isoformat(), canonical(self.record)))
            c.execute('CREATE TABLE account_gate_intents(scope TEXT, state TEXT, body TEXT)')
            c.execute('CREATE TABLE retained(value BLOB)'); c.execute('INSERT INTO retained VALUES(?)', (b'unchanged account/failed denominator',))
        # The failed predecessor predates this fixture's signed archive. Its retained record is still authoritative.
        check_prepared = self.c._check_prepared
        def check_input(record):
            if record['package_sha256'] != self.old:
                check_prepared(record)
        self.c._check_prepared = check_input
        self.base = self.root/self.old
        (self.base/'control').mkdir(parents=True); (self.base/'state').mkdir()
        (self.root/'single_bot.lock').write_bytes(b'original lock')
        self.limits = N.NativeLimits(**asdict(limits()))
        self.supervisor = N.NativeSupervisor(self.c, self.limits)
        self.supervisor._quota = Mock()
        self.proof = dict(schema='native_current_LIVE_runtime_v1', plan_sha256='d'*64)
        self.attempt = self.base/'control/native_current_start_attempt.json'
        self.attempt.write_bytes(N._json(dict(schema_version=1, reason='CURRENT_TEST_PACKAGE',
            run_id='live-old', package_sha256=self.old, plan_sha256=self.proof['plan_sha256'],
            preflight_sha256=sha256(N._json(self.proof)))))
        self.fault = self.base/'control/native_supervisor_fault.json'
        self.fault.write_bytes(N._json(dict(run_id='live-old', start_failures=8, start_branch_paused=True,
            start_identity_sha256=N._start_identity(self.limits,self.proof))))
        self.before_attempt, self.before_fault = self.attempt.read_bytes(), self.fault.read_bytes()
        self.cfg = self.root/'runtime.json'
        self.before_cfg = N._json(dict(selected_package_sha256=self.old, limits=asdict(self.limits),
                                    preflight=self.proof, commission_source={'preserve':True}))
        self.cfg.write_bytes(self.before_cfg)
        self.now = datetime(2026,11,17,tzinfo=timezone.utc)
        self.reader = NS(snapshot=Mock(return_value=dict(modes_ok=True, positions=[], open_orders=[],
            observed_at=self.now.isoformat())), sources=[dict(endpoint='TEST_GET_ONLY', body_base64='W10=')],
            require_no_conditional_orders=Mock(return_value={'endpoint':'/fapi/v1/openAlgoOrders'}))
        self.account = NS(enabled=Mock(return_value=True), cfg=dict(credentials_file='TEST_NOT_OPENED',
            credentials_identity={}), gate=NS(scope='same', tx=self.c.connect), reader_factory=Mock(return_value=self.reader))
        self.next_supervisor = NS(plan=Mock(return_value={'plan_sha256':'e'*64}))
        stack = ExitStack(); self.addCleanup(stack.close)
        stack.enter_context(patch.object(N,'CONFIG',self.cfg))
        stack.enter_context(patch.object(N,'EXECUTION_ENVIRONMENT','LIVE'))
        stack.enter_context(patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()))
        self.quiet = stack.enter_context(patch.object(R,'_quiet',return_value={'uid_empty':True}))
        self.candidate = stack.enter_context(patch.object(T,'_candidate',return_value=self.following))
        self.prepare = stack.enter_context(patch.object(T,'_prepare_state'))
        stack.enter_context(patch.object(N,'NativeSupervisor',return_value=self.next_supervisor))
        stack.enter_context(patch.object(L,'LiveAccountRoot',return_value=self.account))
        stack.enter_context(patch.object(live_ctl.Controller,'deployment',return_value={'release_root':str(ROOT)}))
        stack.enter_context(patch.object(S,'selection_lock',return_value=nullcontext()))
        self.sync = stack.enter_context(patch.object(T,'sync_live_selection'))

    def call(self):return T.consider_uninitialized_failure(self.supervisor,self.record,self.proof,now=self.now)
    def assert_retained(self, selected=False):
        self.assertEqual(self.attempt.read_bytes(),self.before_attempt)
        self.assertEqual(self.fault.read_bytes(),self.before_fault)
        with self.c.connect() as c:
            self.assertEqual(c.execute('SELECT value FROM retained').fetchone()[0],b'unchanged account/failed denominator')
            self.assertEqual(c.execute('SELECT status FROM runs WHERE digest=?',(self.old,)).fetchone()[0],
                             'STOPPED' if selected else 'UNVERIFIED')
        self.assertFalse((self.base/'state/loaded_runtime.json').exists())
        if not selected:self.assertEqual(self.cfg.read_bytes(),self.before_cfg)

    def test_real_sql_config_selection_preserves_old_attempt_fault_and_account(self):
        real_check = self.c.check_live_selection
        def check_at_commit(digest, *, predecessor, connection):
            self.assertEqual((digest, predecessor), (self.new, self.old))
            self.assertTrue(connection.in_transaction)
            self.assertEqual(connection.execute('SELECT status FROM runs WHERE digest=?', (predecessor,)).fetchone(),
                             ('UNVERIFIED',))
            return real_check(digest, predecessor=predecessor, connection=connection)
        with patch.object(self.c, 'check_live_selection', side_effect=check_at_commit) as selection:
            record,cfg = self.call()
        selection.assert_called_once()
        self.assertEqual(record,self.following); self.assertEqual(cfg['commission_source'],{'preserve':True})
        self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'],self.new)
        event=json.loads(T.transition_path(self.root).read_bytes())
        self.assertEqual(event['phase'],'SELECTED'); self.assertEqual(event['reason'],'FAILED_UNINITIALIZED_START')
        self.assertEqual(event['live_entry_admission_sha256'], sha256(canonical(self.following['live_entry_admission'])))
        raw=Path(event['venue_original']['path']).read_bytes()
        self.assertEqual(sha256(raw),event['venue_original']['sha256'])
        self.sync.assert_called_once_with(self.c,self.new)
        self.assert_retained(selected=True)

    def test_withdrawn_admission_keeps_both_runs_and_failed_start_originals(self):
        with self.c.connect() as c:
            before = c.execute('SELECT * FROM runs ORDER BY digest').fetchall()
        self.receipt.unlink()
        with self.assertRaisesRegex(ContractError, 'live_first_entry_admission_required'):
            self.call()
        self.assertFalse(T.transition_path(self.root).exists())
        self.sync.assert_not_called()
        self.assert_retained()
        with self.c.connect() as c:
            self.assertEqual(c.execute('SELECT * FROM runs ORDER BY digest').fetchall(), before)

    def test_any_existing_native_fact_or_sidecar_keeps_failed_slot(self):
        for name in ('loaded_runtime.json','trades.live.sqlite','trades.live.sqlite-wal',
                     'entry_attempts.sqlite3-shm','trades.dryrun.sqlite-journal'):
            with self.subTest(name=name):
                path=self.base/'state'/name;path.write_bytes(b'preserved unknown fact')
                self.assertIsNone(self.call());self.candidate.assert_not_called()
                path.unlink();self.supervisor._rotation_retry_at=0
        self.assert_retained()

    def initialized_journal(self):
        from executor.freqtrade_bootstrap import EntryGuard
        from executor.account_native_client import WorkerPermit
        with self.c.connect()as c:
            c.execute('UPDATE runs SET run_id=?, record=? WHERE digest=?',
                      (self.record['run_id'],canonical(self.record),self.old))
        guard=EntryGuard(self.record,self.base/'control/entry_gate.json',self.base/'state')
        WorkerPermit(self.record,guard,control_owner=os.getuid())
        os.chown(guard.db,self.limits.uid,self.limits.uid)
        return guard.db

    def test_empty_real_initializer_can_retire_without_deleting_its_original_journal(self):
        path=self.initialized_journal();before=path.read_bytes()
        result=self.call()
        self.assertIsNotNone(result)
        self.assertEqual(path.read_bytes(),before)
        packet=json.loads((self.base/'control/backup_never_loaded_retirement.json').read_bytes())
        import base64
        self.assertEqual(base64.b64decode(packet['originals']['journal']['raw_b64']),before)
        T.finish_committed_selection(self.c)
        self.assertEqual(json.loads((self.base/'control/backup_never_loaded_retirement.json').read_bytes()),packet)
        self.assert_retained(selected=True)

    def test_journal_change_after_venue_is_not_committed(self):
        path=self.initialized_journal()
        def change():
            with sqlite3.connect(path)as c:c.execute('INSERT INTO signals VALUES(?,?)',('late','original'))
            return dict(modes_ok=True,positions=[],open_orders=[],observed_at=self.now.isoformat())
        self.reader.snapshot.side_effect=change
        with self.assertRaisesRegex(Exception,'HUB_EMPTY_JOURNAL_HISTORY'):self.call()
        self.assert_retained()

    def test_fault_change_after_venue_is_not_overwritten_or_committed(self):
        def change():
            value=json.loads(self.before_fault);value['start_failures']+=1
            self.fault.write_bytes(N._json(value))
            return dict(modes_ok=True,positions=[],open_orders=[],observed_at=self.now.isoformat())
        self.reader.snapshot.side_effect=change
        self.assertIsNone(self.call())
        self.assertEqual(json.loads(self.fault.read_bytes())['start_failures'],9)
        self.assertEqual(self.cfg.read_bytes(),self.before_cfg)
        self.assertEqual(self.attempt.read_bytes(),self.before_attempt)

    def test_real_serve_keeps_concurrent_fault_instead_of_its_cached_budget(self):
        from executor.keyless_test_incident_v1 import load_optional
        class Stop:
            stopped=False
            def is_set(self):return self.stopped
            def wait(self,seconds):self.stopped=True
        def change():
            value=json.loads(self.before_fault);value['start_failures']=9
            self.fault.write_bytes(N._json(value))
            return dict(modes_ok=True,positions=[],open_orders=[],observed_at=self.now.isoformat())
        self.reader.snapshot.side_effect=change
        with patch('executor.keyless_test_incident_v1.load_optional',return_value=None),\
             patch.object(self.supervisor,'_inspect',return_value=None),\
             patch.object(self.supervisor,'_existing_live_management',return_value=False),\
             patch.object(self.supervisor,'observe_once'),\
             patch.object(self.supervisor,'start_or_resume')as start:
            self.supervisor.serve(self.record,Stop(),local_preflight=self.proof)
        start.assert_not_called()
        self.assertEqual(json.loads(self.fault.read_bytes())['start_failures'],9)
        self.assertEqual(self.cfg.read_bytes(),self.before_cfg)
        self.assertEqual(self.attempt.read_bytes(),self.before_attempt)

    def test_full_initializer_rejects_trigger_sidecar_wrong_owner_and_hardlink(self):
        from producer import macos_backup_v1 as B
        path=self.initialized_journal()
        B.hub_empty_native_journal(path,self.limits.uid)
        with self.assertRaisesRegex(B.Refusal,'OWNER'):B.hub_empty_native_journal(path,self.limits.uid+1)
        link=path.with_suffix('.retained');os.link(path,link)
        with self.assertRaisesRegex(B.Refusal,'OWNER'):B.hub_empty_native_journal(path,self.limits.uid)
        link.unlink();side=Path(str(path)+'-wal');side.write_bytes(b'unknown')
        with self.assertRaisesRegex(B.Refusal,'SIDECAR'):B.hub_empty_native_journal(path,self.limits.uid)
        side.unlink()
        with sqlite3.connect(path)as c:c.execute('CREATE TRIGGER unknown AFTER INSERT ON signals BEGIN SELECT 1; END')
        with self.assertRaisesRegex(B.Refusal,'SCHEMA'):B.hub_empty_native_journal(path,self.limits.uid)

    @unittest.skipUnless(sys.platform=='linux'and os.getuid()==0,'private Linux Root layout only')
    def test_real_selection_packet_reaches_canonical_reader_in_private_root_layout(self):
        from producer import macos_backup_v1 as B
        import shutil
        root=Path('/opt/quant-fabric')
        if root.exists():self.skipTest('never touch an existing project root')
        target=root/'14_ledgers/research_live_consumer_v1'
        target.parent.mkdir(parents=True);self.addCleanup(shutil.rmtree,root)
        shutil.copytree(self.root,target)
        self.root=target;self.db=target/'consumer.sqlite3';self.c.directory=target
        self.c.db=self.db
        self.base=target/self.old;self.attempt=self.base/'control/native_current_start_attempt.json'
        self.fault=self.base/'control/native_supervisor_fault.json';self.cfg=target/'runtime.json'
        N.CONFIG=self.cfg
        self.record.update(run_id='live-'+'a'*32,loaded_runtime='UNKNOWN')
        self.record['account_gate_scope']['run_id']=self.record['run_id']
        self.proof.update(run_id=self.record['run_id'],package_sha256=self.old,uid=self.limits.uid,live=True)
        self.before_attempt=N._json(dict(schema_version=1,reason='CURRENT_TEST_PACKAGE',run_id=self.record['run_id'],
            package_sha256=self.old,plan_sha256=self.proof['plan_sha256'],preflight_sha256=sha256(N._json(self.proof))))
        self.attempt.write_bytes(self.before_attempt)
        self.before_fault=N._json(dict(run_id=self.record['run_id'],reason='live_same_run_restart_intent',
            start_failures=2,start_branch_paused=True,start_identity_sha256=N._start_identity(self.limits,self.proof),
            existing_management_restart=False,new_entries_allowed=False))
        self.fault.write_bytes(self.before_fault)
        self.before_cfg=N._json(dict(selected_package_sha256=self.old,limits=asdict(self.limits),preflight=self.proof))
        self.cfg.write_bytes(self.before_cfg)
        path=self.initialized_journal();original=path.read_bytes()
        self.reader.sources=[]
        for endpoint,value in(('/fapi/v3/positionRisk',[]),('/fapi/v1/openOrders',[]),
            ('/fapi/v1/positionSide/dual',{'dualSidePosition':False}),
            ('/fapi/v1/multiAssetsMargin',{'multiAssetsMargin':False}),('/fapi/v3/account',{})):
            raw=canonical(value);self.reader.sources.append(dict(endpoint=endpoint,bytes=len(raw),
                sha256=sha256(raw),body_base64=base64.b64encode(raw).decode()))
        self.assertIsNotNone(self.call())
        packet=(self.base/'control/backup_never_loaded_retirement.json').read_bytes()
        with self.c.connect()as c:raw=c.execute('SELECT record FROM runs WHERE digest=?',(self.old,)).fetchone()[0]
        checked=B.hub_retirement_proof(packet,self.record['run_id'],self.old,sha256(raw))
        self.assertEqual(base64.b64decode(checked['originals']['journal']['raw_b64']),original)
        self.assertEqual(path.read_bytes(),original)

    def test_initialized_signal_is_still_history_not_an_empty_bootstrap(self):
        path=self.initialized_journal()
        with sqlite3.connect(path)as c:c.execute('INSERT INTO signals VALUES(?,?)',('original','2026-11-17T00:00:00Z'))
        before=path.read_bytes();self.assertIsNone(self.call())
        self.assertEqual(path.read_bytes(),before);self.candidate.assert_not_called();self.assert_retained()

    def test_unknown_initialized_schema_does_not_release_the_failed_slot(self):
        path=self.initialized_journal()
        with sqlite3.connect(path)as c:c.execute('CREATE TABLE unknown_original(value TEXT)')
        before=path.read_bytes();self.assertIsNone(self.call())
        self.assertEqual(path.read_bytes(),before);self.candidate.assert_not_called();self.assert_retained()

    def test_missing_mount_current_writer_or_changed_attempt_never_selects(self):
        for failure in ('mount','writer','attempt'):
            with self.subTest(failure=failure):
                self.supervisor._quota.side_effect=ContractError('mount missing') if failure=='mount' else None
                self.quiet.side_effect=ContractError('writer alive') if failure=='writer' else None
                if failure=='attempt':self.attempt.write_bytes(b'{}')
                with self.assertRaises((ContractError,KeyError)):self.call()
                self.candidate.assert_not_called();self.attempt.write_bytes(self.before_attempt)
                self.supervisor._rotation_retry_at=0
        self.assert_retained()

    def test_unknown_or_nonempty_venue_and_account_mode_never_means_flat(self):
        for value in (None,{},dict(modes_ok=False,positions=[],open_orders=[]),
                      dict(modes_ok=True,positions=[{'real':'position'}],open_orders=[]),
                      dict(modes_ok=True,positions=[],open_orders=[{'unknown':'order'}])):
            with self.subTest(value=value):
                self.reader.snapshot.return_value=value
                with self.assertRaises((ContractError,TypeError,KeyError)):self.call()
                self.assert_retained();self.supervisor._rotation_retry_at=0
        self.sync.assert_not_called()

    def test_unseen_conditional_order_preserves_the_failed_run_and_original_state(self):
        from executor.live_venue_v1 import ReadError
        self.reader.require_no_conditional_orders.side_effect=ReadError('live_venue_conditional_orders_present')
        with self.assertRaisesRegex(ReadError,'conditional_orders_present'):
            self.call()
        self.reader.snapshot.assert_not_called()
        self.sync.assert_not_called()
        self.assert_retained()

    def test_even_terminal_intent_for_old_run_proves_it_was_not_unused(self):
        with self.c.connect() as c:
            c.execute('INSERT INTO account_gate_intents VALUES(?,?,?)',
                      ('same','RELEASED',json.dumps({'run_id':'live-old','package_sha256':self.old})))
        with self.assertRaisesRegex(ContractError,'has_intent_history'):self.call()
        self.reader.snapshot.assert_not_called();self.assert_retained()

    def test_foreign_pending_intent_blocks_and_late_intent_is_rechecked(self):
        for late in (False,True):
            with self.subTest(late=late):
                def add():
                    with self.c.connect() as c:c.execute('INSERT INTO account_gate_intents VALUES(?,?,?)',
                        ('same','UNKNOWN',json.dumps({'run_id':'other'})))
                    return dict(modes_ok=True,positions=[],open_orders=[],observed_at=self.now.isoformat())
                if late:self.reader.snapshot.side_effect=add
                else:add()
                with self.assertRaisesRegex(ContractError,'unsettled_intent'):self.call()
                self.assert_retained();self.supervisor._rotation_retry_at=0
                with self.c.connect() as c:c.execute('DELETE FROM account_gate_intents')

    def test_no_package_waits_without_retiring_or_resetting(self):
        self.candidate.return_value=None
        self.assertIsNone(self.call());self.assert_retained()
        self.assertEqual(json.loads(T.transition_path(self.root).read_bytes())['phase'],'WAIT_PACKAGE')
        self.reader.snapshot.assert_not_called()

    def test_repair_cannot_migrate_account_policy_or_arming_source(self):
        self.record['account_gate_scope']['source_commit']='f'*40
        with self.c.connect() as c:
            c.execute('UPDATE runs SET record=? WHERE digest=?',(canonical(self.record),self.old))
        with self.assertRaisesRegex(ContractError,'account_policy_changed'):self.call()
        self.prepare.assert_not_called();self.assert_retained()

    def test_original_sql_config_recovery_after_rename_failure_does_not_resend(self):
        real_atomic=T.atomic
        def fail(path,raw,**kw):
            if Path(path)==self.cfg:raise OSError('known config rename failure')
            return real_atomic(path,raw,**kw)
        with patch.object(T,'atomic',side_effect=fail):
            with self.assertRaises(OSError):self.call()
        self.assert_retained(selected=True)
        self.assertEqual(self.cfg.read_bytes(),self.before_cfg)
        self.receipt.unlink()  # Recovery must use the admission pinned by the committed transaction.
        T.finish_committed_selection(self.c)
        self.assertEqual(json.loads(self.cfg.read_bytes())['selected_package_sha256'],self.new)
        self.assertEqual(self.reader.snapshot.call_count,1)
        self.assert_retained(selected=True)


if __name__ == '__main__':unittest.main()
