from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from unittest.mock import Mock, patch

from executor.account_gate_v1 import GateError, encoded
from test_drawdown_external_flows import Fixture, SOURCE, T0, flow, ms
from test_rebuild_drawdown_peak import H, T0 as REPLAY_START, capture, income
from tools.rebuild_drawdown_peak import rebuild
from tools.repair_legacy_drawdown import RECEIPT_TABLE, correct, fresh_account, reviewed_history


class LegacyDrawdownRepair(Fixture):
    def setUp(self):
        super().setUp()
        self.package = 'b' * 64
        scope = dict(environment='LIVE', exchange='binance', account_id='fixture', run_id='incumbent',
                     package_sha256=self.package, account_policy=self.gate.policy,
                     signal_ttl_seconds=self.gate.policy['signal_ttl_seconds'])
        record = dict(mode='LIVE', run_id='incumbent', account_gate_scope=scope)
        self.observe('1000', wallet=T0-timedelta(hours=1))
        with self.gate.tx() as conn:
            conn.execute('INSERT INTO runs VALUES(?,?,?,?)', (self.package, 'incumbent', 'RUNNING', encoded(record)))
            conn.execute("INSERT INTO order_events VALUES('original-order-receipt')")
            self.gate._save(conn, dict(self.gate._state(conn), live_enabled=True, drawdown_halt=True))
        self.manifest = {'run_id': 'incumbent', 'package_sha256': self.package,
                         'policy_sha256': self.gate.policy_hash,
                         'scope_sha256': sha256(self.gate.scope.encode()).hexdigest()}
        self.pin = 'a' * 64
        self.historical = [flow(1, T0-timedelta(hours=2), '-100'), flow(2, T0-timedelta(hours=1), '100')]
        self.replay = {'verdict': 'transfers', 'start_ms': ms(T0-timedelta(days=1)),
                       'end_ms': ms(T0-timedelta(minutes=20)), 'max_drawdown': '0.05', 'line': '0.20',
                       'rebuilt_peak_equity': '1018.22', 'wallet_now': '1000', 'transfers': 2}
        self.fresh = {'source_sha256': SOURCE, 'observed_at_ms': ms(T0), 'wallet_clock_ms': self.historical[-1]['time'],
                      'equity': '1000', 'tail_end_ms': ms(T0)+100, 'tail_sha256': 'c' * 64}
        self.now = T0 + timedelta(milliseconds=110)

    def repair(self, *, apply=False):
        return correct(self.gate, self.manifest, self.pin, self.replay, self.historical, self.fresh, apply=apply)

    def counts(self):
        with self.gate.tx() as conn:
            counts = {}
            for table in ('account_gate_flows', 'account_gate_peaks', RECEIPT_TABLE):
                if conn.execute('SELECT 1 FROM sqlite_schema WHERE name=?', (table,)).fetchone():
                    counts[table] = conn.execute('SELECT count(*) FROM '+table).fetchone()[0]
            return counts

    def test_preview_rolls_back_and_commit_keeps_identity_and_original_orders(self):
        before = self.gate.snapshot()['account']
        counts = self.counts()
        preview = self.repair()
        self.assertEqual(preview['state'], 'PREVIEW_ROLLED_BACK')
        self.assertEqual(self.gate.snapshot()['account'], before)
        self.assertEqual(self.counts(), counts)
        applied = self.repair(apply=True)
        self.assertEqual(applied['receipt'], preview['receipt'])
        expected = dict(before, peak_equity='1018.22', drawdown_halt=False)
        self.assertEqual(self.gate.snapshot()['account'], expected)
        self.assertEqual(self.counts()['account_gate_flows'], 2)
        self.assertEqual(self.counts()[RECEIPT_TABLE], 1)
        with self.gate.tx() as conn:
            self.assertEqual(conn.execute('SELECT run_id,status FROM runs').fetchall(), [('incumbent', 'RUNNING')])
            self.assertEqual(conn.execute('SELECT event_id FROM order_events').fetchall(), [('original-order-receipt',)])
        self.assertEqual(self.repair(apply=True), {'state': 'ALREADY_RECORDED', 'receipt_sha256': applied['receipt_sha256']})

    def test_late_deposit_uses_the_wallet_clock_and_does_not_hide_a_real_loss(self):
        self.repair(apply=True)
        late_at = T0 - timedelta(seconds=30)
        transfers = self.historical + [flow(3, late_at, '100')]
        after = self.observe('1100', transfers, at=T0 + timedelta(seconds=25), wallet=late_at)
        self.assertEqual(Decimal(after['peak_equity']), Decimal('1120.042'))
        self.assertEqual(self.counts()['account_gate_flows'], 3)
        settled = self.settled('890', transfers, at=T0 + timedelta(seconds=45))
        self.assertTrue(settled['drawdown_halt'])
        self.assertEqual(self.repair(apply=True)['state'], 'ALREADY_RECORDED')
        self.assertTrue(self.gate.snapshot()['account']['drawdown_halt'])
        self.assertEqual(self.counts()[RECEIPT_TABLE], 1)

    def test_moved_observation_or_unavailable_wallet_clock_leave_no_receipt(self):
        before = self.gate.snapshot()['account']
        counts = self.counts()
        self.fresh['source_sha256'] = 'e' * 64
        with self.assertRaisesRegex(GateError, 'legacy_repair_observation_changed'):
            self.repair(apply=True)
        self.fresh.update(source_sha256=SOURCE, wallet_clock_ms=0)
        with self.assertRaisesRegex(GateError, 'legacy_repair_wallet_clock'):
            self.repair(apply=True)
        self.fresh['wallet_clock_ms'] = self.historical[-1]['time'] + 1
        with self.assertRaisesRegex(GateError, 'legacy_repair_wallet_clock_unbound'):
            self.repair(apply=True)
        self.assertEqual(self.gate.snapshot()['account'], before)
        self.assertEqual(self.counts(), counts)

    def test_numeric_risk_or_conflicting_flow_cannot_partially_commit(self):
        before = self.gate.snapshot()['account']
        counts = self.counts()
        self.replay['rebuilt_peak_equity'] = '1300'
        with self.assertRaisesRegex(GateError, 'legacy_repair_current_drawdown'):
            self.repair(apply=True)
        self.assertEqual(self.counts(), counts)
        self.replay['rebuilt_peak_equity'] = '1018.22'
        with self.gate.tx() as conn:
            self.gate._flows(conn, [dict(self.historical[0], income='-101')], 0, ms(T0))
        with self.assertRaisesRegex(GateError, 'legacy_repair_flow_rows_changed'):
            self.repair(apply=True)
        self.assertEqual(self.gate.snapshot()['account'], before)
        self.assertEqual(self.counts()['account_gate_flows'], 1)
        self.assertNotIn(RECEIPT_TABLE, self.counts())

    def test_fresh_balance_checks_income_overlap_and_original_binding(self):
        now = datetime.now(timezone.utc)
        observed = now - timedelta(seconds=2)
        old_end = ms(now - timedelta(minutes=15))
        before_cutoff = old_end - 5_000
        config = dict(environment='LIVE', exchange='binance', account_id='fixture', credentials_file='unused',
                      credentials_identity={'inode': 12}, run_id='incumbent', package_sha256=self.package)
        venue = dict(modes_ok=True, positions=[], open_orders=[], quantities={}, pair_notionals={},
                     position_margin='0', equity='1000', observed_at=observed.isoformat().replace('+00:00','Z'),
                     account={'assets': [{'asset':'USDT','walletBalance':'1000','updateTime':before_cutoff}]})
        source = dict(venue=venue, reconciliation={'reconciled':True, 'unknown_orders':0})
        reader = Mock(sources=[{'sha256': 'f' * 64}])
        reader.read.return_value = []
        binding = Mock(return_value=(None, None, 'same-original'))
        matched = {'type': 'TRANSFER', 'asset': 'USDT', 'time_ms': before_cutoff, 'transaction': '1', 'amount': '4'}
        raw = dict(flow(1, now-timedelta(minutes=15,seconds=5), '4'), time=before_cutoff)
        result = dict(self.replay, start_ms=old_end - 900_000, end_ms=old_end)
        with (patch('tools.repair_legacy_drawdown.account._reader_for', return_value=(reader, config, binding, 'same-original')),
              patch('tools.repair_legacy_drawdown.account.read_window', return_value={'rows':[matched]}) as read):
            evidence = fresh_account(config, source, result, [raw])
            self.assertEqual(evidence['wallet_clock_ms'], before_cutoff)
            self.assertEqual(evidence['protected_sources']['wallet'], source)
            reader.read.return_value = [{}]
            with self.assertRaisesRegex(GateError, 'legacy_repair_live_orders_present'):
                fresh_account(config, source, result, [raw])
            reader.read.return_value = []
            read.return_value = {'rows': [matched, dict(matched, transaction='2', time_ms=old_end+1)]}
            with self.assertRaisesRegex(GateError, 'legacy_repair_income_tail_changed'):
                fresh_account(config, source, result, [raw])
            read.return_value = {'rows':[matched]}
            binding.return_value = (None, None, 'moved')
            with self.assertRaisesRegex(GateError, 'legacy_repair_income_tail_changed'):
                fresh_account(config, source, result, [raw])

    def test_opening_proof_binds_replay_and_compares_fraction_numerically(self):
        document = capture([income(1, REPLAY_START + H, '-300')], '700')
        expected = rebuild(document)
        opening = {'early_max_drawdown_upper': '0.01', 'flat_ms': document['start_ms'],
                   'early_equity_upper': document['start_peak'], 'unchanged_tool_suffix': expected}
        policy = dict(self.gate.policy, drawdown_fraction='0.20')
        config = dict(account_policy=policy, signal_ttl_seconds=policy['signal_ttl_seconds'])
        manifest = dict(self.manifest, opening_drawdown_upper='0.01')
        result, _, transfers = reviewed_history(config, manifest, opening, document)
        self.assertEqual(result['line'], '0.20')
        self.assertEqual(len(transfers), 1)
        opening['unchanged_tool_suffix'] = dict(expected, rebuilt_peak_equity='650')
        with self.assertRaisesRegex(GateError, 'legacy_repair_replay_mismatch'):
            reviewed_history(config, manifest, opening, document)
