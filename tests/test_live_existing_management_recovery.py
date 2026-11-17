"""Isolated systemd seam + real FT ORM/journals; no keys, venue or live fault."""
from contextlib import ExitStack
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
from executor import freqtrade_native_supervisor as N, native_recovery_v1 as R
from executor import account_native_client as A, native_prepare_profile as P
from executor.freqtrade_supervisor import collect_native
from executor.live_orders_v1 import WireJournal
from executor.live_venue_v1 import reconcile
import test_live_execution as L
import test_native_supervisor as T
from test_live_execution import PAIR
from test_native_supervisor import limits
from test_r55_ft10_execution import profile


class ExistingManagement(unittest.TestCase):
    tearDown = L.Wire.tearDown
    submit = L.Wire.submit

    def setUp(self):
        L.Wire.setUp(self)
        self.root = self.root.resolve()
        self.base = self.root/('a'*64)
        for name in ('control', 'state'): (self.base/name).mkdir(parents=True)
        # Put both original journals in their final physical paths before any
        # ORM/wire activity; moving a live SQLite main file loses its WAL.
        self.db.rename(self.base/'state/entry_attempts.sqlite3')
        self.db = self.base/'state/entry_attempts.sqlite3'
        self.j.db = self.db
        from freqtrade.persistence import init_db, Trade
        init_db('sqlite:///'+str(self.base/'state/trades.live.sqlite'))
        self.addCleanup(lambda: Trade.session.remove())
        self.seed['trade'] = dict(pair=PAIR, base_currency='ETH', stake_currency='USDT', stake_amount=20.,
            amount=0., amount_requested=.01, is_open=True, fee_open=.0005, fee_close=.0005,
            open_rate=2000., open_rate_requested=2000., open_date='2026-11-06T09:00:00Z',
            exchange='binance', strategy='SyntheticOnly', timeframe=60, leverage=1., is_short=False,
            trading_mode='futures', funding_fees=0., amount_precision=3, price_precision=2,
            precision_mode=4, precision_mode_price=4, contract_size=1.)
        self.order = self.submit()
        self.j.recover(NS(), NS(db=self.db), NS(returned=Mock()))
        self.record = dict(mode='LIVE', package_sha256='a'*64, strategy_class='SyntheticOnly',
            strategy_sha256='b'*64, params_sha256='c'*64, pairs=[PAIR], account_execution_role='ORIGINAL_STRATEGY',
            freqtrade_version_required='2026.10', execution_profile=profile(), native_profile_sha256='d'*64,
            native_account_adapter_status=P.LIVE_ADAPTER, daily_support_sha256={'original': 'e'*64},
            account_gate_config_sha256='f'*64)
        self.record['run_id'] = P.execution_run_id('a'*64, '2026.10', 'LIVE')
        self.record['execution_profile_sha256'] = N.sha256(N.canonical(self.record['execution_profile']))
        self.record['account_gate_scope'] = dict(environment='LIVE', live_enabled=True, exchange='binance',
            account_id='synthetic', legacy_run_ids=[], source_commit='a'*40, live_switch_file=str(self.root/'switch.json'),
            execution_profile_sha256=self.record['execution_profile_sha256'])
        Trade.session.remove()
        for name in ('trades.live.sqlite', 'entry_attempts.sqlite3'):
            (self.base/'state'/name).chmod(0o600)
        consumer = NS(directory=self.root, _authoritative=lambda r: r)
        consumer.connect = lambda: sqlite3.connect(self.root/'consumer.sqlite')
        self.consumer = consumer
        with consumer.connect() as c:
            c.execute('CREATE TABLE runs(digest TEXT,run_id TEXT,status TEXT,record TEXT)')
            c.execute('INSERT INTO runs VALUES(?,?,?,?)', (self.record['package_sha256'], self.record['run_id'],
                'RUNNING', json.dumps(self.record)))
        self.s = N.NativeSupervisor(consumer, limits(uid=os.getuid()), runner=Mock())
        self.proof = dict(schema='native_current_LIVE_runtime_v1')
        self.cfg = dict(selected_package_sha256=self.record['package_sha256'], limits=asdict(self.s.limits), preflight=self.proof)
        self.switch = dict(manage_existing=True, enabled=False, source_commit='a'*40,
            run_id=self.record['run_id'], package_sha256=self.record['package_sha256'])
        self.loaded = dict(self.record, dry_run=False, exchange_credentials_present=True, freqtrade_version='2026.10',
            account_gate_source_commit='a'*40, started_at=datetime.now(timezone.utc).isoformat())
        self.loaded_path = self.base/'state/loaded_runtime.json'
        self.loaded_path.write_bytes(N._json(self.loaded)); self.loaded_path.chmod(0o600)
        self.failed = dict(LoadState='loaded', ActiveState='failed', MainPID='0', ControlPID='0')
        self.fault = self.base/'control/native_supervisor_fault.json'
        self.original_fault = dict(reason='original_failure_kept', run_id=self.record['run_id'], start_failures=2,
            start_branch_paused=True, retry_not_before=0, start_identity_sha256=N._start_identity(self.s.limits, self.proof))
        N._atomic(self.fault, self.original_fault)
        self.attempt = self.base/'control/native_current_start_attempt.json'
        self.attempt.write_bytes(N._json(dict(schema_version=1, reason='CURRENT_TEST_PACKAGE', run_id=self.record['run_id'],
            package_sha256=self.record['package_sha256'], plan_sha256='1'*64, preflight_sha256=N.sha256(N._json(self.proof)))))
        self.attempt.chmod(0o600)

    def scope(self):
        stack = ExitStack()
        read = N._read
        stack.enter_context(patch.object(N, '_read', side_effect=lambda p, **kw: read(p, **dict(kw, owner=os.getuid()))))
        stack.enter_context(patch.object(N, '_configuration', side_effect=lambda: self.cfg))
        stack.enter_context(patch.object(A, 'read_fixed', side_effect=lambda *_: self.switch))
        stack.enter_context(patch.object(R, '_quiet', return_value={'uid_empty': True, 'cgroup_empty': True}))
        return stack

    def eligible(self):
        return self.s._existing_live_management(self.record, self.failed, self.proof)

    def test_exact_duty_restarts_same_unit_and_original_orders_reconcile(self):
        before_attempt = self.attempt.read_bytes()
        row = dict(self.failed); starts = []
        plan = {'unit': 'qf-native-'+self.record['run_id']+'.service', 'plan_sha256': '1'*64}
        def command(argv):
            if argv[1] == 'start':
                self.assertFalse(json.loads((self.base/'control/entry_gate.json').read_bytes())['new_entries_allowed'])
                starts.append(argv[-1]); row.update(ActiveState='active', MainPID='123')
            return NS(returncode=0)
        def observe(record):
            if row['ActiveState'] != 'active':
                N._atomic(self.base/'control/entry_gate.json', {'new_entries_allowed': False})
                return {'native_snapshot': None, 'control': {'reconciliation': 'UNKNOWN'}}
            snapshot = collect_native(self.base/'state', record)
            checked = reconcile(snapshot, dict(quantities={PAIR: '.01'}, open_orders=[], modes_ok=True))
            self.assertTrue(checked['reconciled'])
            return {'native_snapshot': snapshot, 'control': {'reconciliation': 'PASS'}}
        with self.scope(), patch.object(self.s, '_inspect', side_effect=lambda _: row), \
             patch.object(self.s, '_preflight'), patch.object(self.s, '_firewall'), \
             patch.object(self.s, '_verify_unit'), patch.object(self.s, '_command', side_effect=command), \
             patch.object(self.s, 'observe_once', side_effect=observe), \
             patch.object(self.s, 'start_or_resume', side_effect=lambda r, **kw: self.s._start_current_test(r, plan, kw['local_preflight'])):
            self.s.serve(self.record, T.Receipts.Stop(2), local_preflight=self.proof)
        self.assertEqual(starts, [plan['unit']])
        saved = json.loads(self.fault.read_bytes())
        self.assertEqual(saved['start_failures'], 3)
        self.assertEqual(saved['exhausted_start_fault'], self.original_fault)
        self.assertEqual(self.attempt.read_bytes(), before_attempt)
        snapshot = collect_native(self.base/'state', self.record)
        self.assertEqual([e['order_id'] for e in snapshot['events']], [self.order['id']])
        self.assertEqual(self.api.calls, 1)
        # Synthetic exit loses its reply, then the original wire recovery reads
        # that order into the same real ORM. A second recovery cannot post again.
        from freqtrade.persistence import Trade
        trade = Trade.get_open_trades()[0]
        self.api.create_order = self.j.create
        wire = WireJournal(self.db, self.record, self.api); wire.install()
        self.api.timeout = True; self.api.missing = True
        seed = dict(kind='EXIT', pair=PAIR, trade_id=trade.id, rate='2000', signal_at=self.seed['signal_at'])
        with wire.operation('qf-original-exit', seed), self.assertRaisesRegex(ValueError, 'no_resubmit'):
            self.api.create_order(PAIR, 'limit', 'sell', .01, 2000, {'reduceOnly': True})
        other = L.FakeApi(); other.orders = self.api.orders
        recovered = WireJournal(self.db, self.record, other); recovered.install()
        self.assertEqual(recovered.recover(NS(), NS(db=self.db), NS(returned=Mock())), [])
        self.assertEqual(recovered.recover(NS(), NS(db=self.db), NS(returned=Mock())), [])
        snapshot = collect_native(self.base/'state', self.record)
        self.assertTrue(reconcile(snapshot, dict(quantities={}, open_orders=[], modes_ok=True))['reconciled'])
        self.assertEqual((len(snapshot['trades']), len(snapshot['orders']), snapshot['completed_rounds']), (1, 2, 1))
        self.assertEqual((self.api.calls, other.calls), (2, 0))

    def test_clean_stop_missing_masked_unknown_or_second_writer_never_qualify(self):
        with self.scope():
            for row in (None, dict(self.failed, ActiveState='inactive'), dict(self.failed, LoadState='masked')):
                self.assertFalse(self.s._existing_live_management(self.record, row, self.proof))
            with patch.object(R, '_quiet', side_effect=N.ContractError('dedicated_uid_not_quiet')):
                with self.assertRaisesRegex(N.ContractError, 'dedicated_uid_not_quiet'): self.eligible()
            self.switch['manage_existing'] = False
            with self.assertRaisesRegex(N.ContractError, 'not_armed'): self.eligible()
            self.switch['manage_existing'] = True
            with self.consumer.connect() as c: c.execute("UPDATE runs SET status='STOPPED'")
            with self.assertRaisesRegex(N.ContractError, 'current_record_changed'): self.eligible()

    def test_stale_selection_changed_loaded_or_missing_order_identity_refuses(self):
        with self.scope():
            self.assertTrue(self.eligible())
            self.cfg['selected_package_sha256'] = '9'*64
            with self.assertRaisesRegex(N.ContractError, 'selection_changed'): self.eligible()
            self.cfg['selected_package_sha256'] = self.record['package_sha256']
            self.loaded_path.write_bytes(N._json(dict(self.loaded, dry_run=True)))
            with self.assertRaisesRegex(N.ContractError, 'loaded_identity'): self.eligible()
            self.loaded_path.write_bytes(N._json(self.loaded))
            with sqlite3.connect(self.db) as c: c.execute('DELETE FROM order_bindings')
            with self.assertRaisesRegex(N.ContractError, 'order_identity'): self.eligible()

    def test_flat_history_is_not_management_and_missing_db_remains_unknown(self):
        with self.scope():
            path = self.base/'state/trades.live.sqlite'
            with sqlite3.connect(path) as c:
                c.execute('UPDATE orders SET filled=0')
                c.execute('UPDATE trades SET amount=0,is_open=0')
            self.assertFalse(self.eligible())
            path.rename(path.with_suffix('.missing'))
            with self.assertRaises(OSError): self.eligible()

    def test_selection_or_stop_changed_after_probe_is_checked_again_under_original_lock(self):
        plan = {'unit': 'qf-native-'+self.record['run_id']+'.service', 'plan_sha256': '1'*64}
        for changed in ('selection', 'switch', 'attempt'):
            with self.subTest(changed=changed), self.scope(), \
                 patch.object(self.s, '_inspect', return_value=self.failed), \
                 patch.object(self.s, '_preflight'), patch.object(self.s, '_command') as command:
                self.assertTrue(self.eligible())
                original = self.attempt.read_bytes()
                N._atomic(self.fault, dict(self.original_fault, existing_management_restart=True))
                if changed == 'selection': self.cfg['selected_package_sha256'] = '9'*64
                elif changed == 'switch': self.switch['manage_existing'] = False
                else: self.attempt.write_bytes(b'unknown original attempt')
                with self.assertRaises(N.ContractError): self.s._start_current_test(self.record, plan, self.proof)
                command.assert_not_called()
                self.cfg['selected_package_sha256'] = self.record['package_sha256']
                self.switch['manage_existing'] = True
                self.attempt.write_bytes(original)

    def test_other_same_account_run_and_corrupt_native_order_are_not_adopted(self):
        other = dict(self.record, package_sha256='9'*64, run_id=P.execution_run_id('9'*64, '2026.10', 'LIVE'))
        with self.scope():
            with self.consumer.connect() as c:
                c.execute('INSERT INTO runs VALUES(?,?,?,?)', (other['package_sha256'], other['run_id'], 'RUNNING', json.dumps(other)))
            with self.assertRaisesRegex(N.ContractError, 'slot_occupied'): self.eligible()
            with self.consumer.connect() as c: c.execute('DELETE FROM runs WHERE digest=?', (other['package_sha256'],))
            with sqlite3.connect(self.base/'state/trades.live.sqlite') as c: c.execute("UPDATE orders SET ft_pair='SOL/USDT:USDT'")
            with self.assertRaisesRegex(N.ContractError, 'order_binding'): self.eligible()

    def test_probe_exception_through_serve_retains_the_original_fault_without_recursive_nesting(self):
        self.loaded_path.write_bytes(N._json(dict(self.loaded, dry_run=True)))
        original = dict(self.original_fault, original_detail='original pre-existing failure evidence')
        N._atomic(self.fault, original)
        with self.scope(), patch.object(self.s, '_inspect', return_value=self.failed), \
             patch.object(self.s, 'start_or_resume') as start:
            self.s.serve(self.record, T.Receipts.Stop(2), local_preflight=self.proof)
        saved = json.loads(self.fault.read_bytes())
        self.assertEqual(saved['reason'], 'native_management_loaded_identity')
        self.assertEqual(saved['start_failures'], 2)
        self.assertEqual(saved['exhausted_start_fault'], original)
        self.assertNotIn('exhausted_start_fault', saved['exhausted_start_fault'])
        start.assert_not_called()


if __name__ == '__main__': unittest.main()
