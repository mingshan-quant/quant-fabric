"""A timed-exit plan is built only for a reconciled account and one managed long.

LiveAccountRoot._timed_rule_plan returns a one-pair reduce or close plan when
timed exits are on, the gate control is reconciled for this snapshot and venue
source, the run and revision are current, the venue reading is fresh, the
worker cursor is at this revision, no order for the pair is unresolved or
open, and owned stock has a due reduction.  Each condition is broken alone
while the rest stays valid; the stock, ownership and due-reduction readers are
stand-ins, and the worker and gate reads use small sqlite files.
"""
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402

ETH, BTC = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
RUN, SCOPE, PACKAGE = 'run-1', 'scope-a', 'a' * 64
REV, SNAP, VSRC = '1' * 64, '4' * 64, '5' * 64
NOW = datetime(2026, 12, 15, 6, 0, 17, tzinfo=timezone.utc)


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


class TimedRulePlan(unittest.TestCase):

    def setUp(self):
        self.clock = NOW
        self.trades = [dict(id=7, pair=ETH, is_open=True, is_short=False),
                       dict(id=8, pair=BTC, is_open=True, is_short=False)]
        self.orders = [dict(order_id=101, ft_trade_id=7, ft_is_open=False)]
        self.snapshot = {'snapshot_sha256': SNAP, 'trades': self.trades, 'orders': self.orders}
        self.control = {'reconciliation': 'PASS', 'live_rule_execution': 'SIGNED_NET_TARGET_V1',
                        'snapshot_sha256': SNAP, 'live_rule_revision_sha256': REV, 'valid_until': at(30),
                        'live_venue': {'source_sha256': VSRC, 'observed_at': at(-3)}}
        self.loaded = {'run_id': RUN, 'live_rule_timed_exit_v1': True}
        self.managed = {7}
        self.owned_unknown = set()
        self.stock = {'lot': {'package': 'p1'}}
        self.due = ({'target_quantity': '0.001', 'quantity': '0.002'}, ['lot'])
        self.revision_current = True

        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.worker_path = Path(work.name) / 'worker.sqlite3'
        worker = sqlite3.connect(self.worker_path, isolation_level=None)
        worker.executescript('''
            CREATE TABLE live_rule_cursor(run_id TEXT, revision_sha256 TEXT);
            CREATE TABLE live_wire_v1(client_id TEXT, state TEXT, body TEXT);
            CREATE TABLE account_native_requests(client_id TEXT, phase TEXT, body TEXT);
        ''')
        worker.execute('INSERT INTO live_rule_cursor VALUES (?,?)', (RUN, REV))
        worker.close()
        self.gate_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.gate_db.close)
        self.gate_db.execute('CREATE TABLE account_gate_intents(scope TEXT, state TEXT, body TEXT)')

        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN, 'package_sha256': PACKAGE, 'pairs': [ETH, BTC]}
        account.gate = type('Gate', (), {'scope': SCOPE})()
        account.base = Path(work.name)
        account.uid = 65532
        account.reconciled = True
        account.venue_source_sha256 = VSRC
        account.venue = {'open_orders': [], 'quantities': {ETH: '0.003', BTC: '1'}}
        account.clock = lambda: self.clock
        account._rule_entry_records = Mock(return_value={'records': True})
        account._pricing_revision_current = Mock(side_effect=lambda *a: self.revision_current)
        account._target_owned_trades = Mock(side_effect=lambda *a: (set(self.managed), set(self.owned_unknown)))
        account._owned_rule_lots = Mock(side_effect=lambda *a: self.stock)
        self.account = account
        for target, value in (
                ('executor.account_native_client.check_entry_control', Mock()),
                ('executor.account_native_root.connect_ro',
                 Mock(side_effect=lambda path, uid: sqlite3.connect(self.worker_path, isolation_level=None))),
                ('executor.live_timed_exit.due_reduction', Mock(side_effect=lambda *a: self.due))):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)

    def plan(self, **kwargs):
        return self.account._timed_rule_plan(self.gate_db, self.snapshot, self.control, self.loaded, **kwargs)

    def worker(self, sql, *args):
        db = sqlite3.connect(self.worker_path, isolation_level=None)
        db.execute(sql, args)
        db.close()

    def test_builds_a_reduce_plan_for_the_first_due_pair(self):
        plan = self.plan()
        boundary = stamp(NOW.replace(second=0))
        proof = {'target_quantity': '0.001', 'quantity': '0.002', 'pair': ETH, 'trade_id': 7,
                 'holding': '0.003', 'boundary': boundary}
        pin = digest(proof)
        body = {k: v for k, v in plan.items() if k != 'net_plan_sha256'}
        self.assertEqual(plan['net_plan_sha256'], digest(body))
        self.assertEqual(body, {
            'run_id': RUN, 'writer_package_sha256': PACKAGE, 'revision_sha256': REV, 'decision_sha256': pin,
            'targets_sha256': pin, 'boundary': boundary, 'valid_until': at(17), 'native_snapshot_sha256': SNAP,
            'venue_source_sha256': VSRC, 'validation_basis_sha256': pin, 'timed_exit': proof,
            'exit_lots': ['lot'],
            'pairs': {ETH: {'state': 'REDUCE', 'trade_id': 7, 'order_ids': [], 'position_quantity': '0.003',
                            'target_quantity': '0.001', 'effective_target_quantity': '0.001',
                            'in_flight_quantity': '0', 'residual_quantity': '-0.002'}}})
        self.assertEqual(self.account._rule_entry_records.call_args.args[2], {ETH, BTC})

    def test_zero_target_closes(self):
        self.due = ({'target_quantity': '0', 'quantity': '0.003'}, ['lot'])
        self.assertEqual(self.plan()['pairs'][ETH]['state'], 'CLOSE')

    def test_entry_guard(self):
        changes = {
            'timed off': lambda: self.loaded.__setitem__('live_rule_timed_exit_v1', 1),
            'not reconciled control': lambda: self.control.__setitem__('reconciliation', 'FAIL'),
            'not reconciled root': lambda: setattr(self.account, 'reconciled', False),
            'execution': lambda: self.control.__setitem__('live_rule_execution', 'SIGNED_RULE_V1'),
            'retirement': lambda: self.control.__setitem__('live_retirement', {'x': 1}),
            'retirement hold': lambda: self.control.__setitem__('live_retirement_hold', True),
            'retirement error': lambda: self.control.__setitem__('live_retirement_error', 'x'),
            'snapshot': lambda: self.control.__setitem__('snapshot_sha256', '9' * 64),
            'venue source': lambda: self.control['live_venue'].__setitem__('source_sha256', '9' * 64),
            'no long': lambda: [t.__setitem__('is_short', True) for t in self.trades],
            'none open': lambda: [t.__setitem__('is_open', False) for t in self.trades],
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertIsNone(self.plan())
                self.account._rule_entry_records.assert_not_called()

    def test_only_open_longs_are_read(self):
        self.trades.append(dict(id=9, pair='SOL/USDT:USDT', is_open=True, is_short=True))
        self.trades.append(dict(id=10, pair='ADA/USDT:USDT', is_open=False, is_short=False))
        self.plan()
        self.assertEqual(self.account._rule_entry_records.call_args.args[2], {ETH, BTC})

    def test_needs_entry_records_run_and_revision(self):
        changes = {
            'records': lambda: setattr(self.account._rule_entry_records, 'return_value', {}),
            'run': lambda: self.loaded.__setitem__('run_id', 'run-2'),
            'revision': lambda: setattr(self, 'revision_current', False),
            'cursor': lambda: self.worker('UPDATE live_rule_cursor SET revision_sha256=?', '9' * 64),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertIsNone(self.plan())
                self.account._owned_rule_lots.assert_not_called()

    def test_venue_reading_window(self):
        cases = (('venue in future', dict(source=1), False), ('at venue reading', dict(source=0), True),
                 ('before control deadline', dict(valid=1, clock=0), True),
                 ('at control deadline', dict(valid=0, clock=0), False),
                 ('before venue deadline', dict(clock=16), True), ('at venue deadline', dict(clock=17), False))
        for name, case, accepted in cases:
            with self.subTest(case=name):
                self.setUp()
                if 'source' in case:
                    self.control['live_venue']['observed_at'] = at(case['source'])
                if 'valid' in case:
                    self.control['valid_until'] = at(case['valid'] + case['clock'])
                if 'clock' in case:
                    self.clock = NOW + timedelta(seconds=case['clock'])
                plan = self.plan()
                self.assertEqual(plan is not None, accepted)

    def test_valid_until_is_the_earlier_deadline(self):
        self.control['valid_until'] = at(5)
        self.assertEqual(self.plan()['valid_until'], at(5))

    def test_unresolved_orders_block_their_pair(self):
        changes = {
            'owned uncertain': lambda: self.owned_unknown.add(ETH),
            'wire': lambda: self.worker("INSERT INTO live_wire_v1 VALUES ('c','SUBMITTING',?)",
                                        encoded({'symbol': ETH})),
            'native request': lambda: self.worker("INSERT INTO account_native_requests VALUES ('c','ARMED',?)",
                                                  encoded({'pair': ETH})),
            'gate intent': lambda: self.gate_db.execute("INSERT INTO account_gate_intents VALUES (?,?,?)",
                                                        (SCOPE, 'ORDER_KNOWN', encoded({'pair': ETH}))),
            'venue open order': lambda: self.account.venue['open_orders'].append({'symbol': 'ETHUSDT'}),
            'freqtrade open order': lambda: self.orders[0].__setitem__('ft_is_open', True),
            'not managed': lambda: self.managed.discard(7),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.setUp()
                change()
                self.assertIsNone(self.plan())

    def test_settled_orders_do_not_block(self):
        self.worker("INSERT INTO live_wire_v1 VALUES ('c','FILLED',?)", encoded({'symbol': ETH}))
        self.worker("INSERT INTO account_native_requests VALUES ('c','DONE',?)", encoded({'pair': ETH}))
        self.gate_db.execute("INSERT INTO account_gate_intents VALUES (?,?,?)",
                             ('scope-b', 'ORDER_KNOWN', encoded({'pair': ETH})))
        self.assertEqual(list(self.plan()['pairs']), [ETH])

    def test_unknown_pair_outside_the_run_refuses_everything(self):
        self.owned_unknown.add('SOL/USDT:USDT')
        self.assertIsNone(self.plan())
        self.account._owned_rule_lots.assert_not_called()

    def test_unknown_pairs_may_cover_every_run_pair(self):
        self.account.record['pairs'] = [BTC]
        self.owned_unknown.add(BTC)
        self.assertEqual(list(self.plan()['pairs']), [ETH])

    def test_next_pair_when_first_has_nothing_due(self):
        self.managed = {7, 8}
        cases = {
            'no stock': lambda: setattr(self.account._owned_rule_lots, 'side_effect',
                                        lambda c, s, symbol, *a: {} if symbol == BTC else self.stock),
            'nothing due': lambda: setattr(self, 'due', None),
        }
        # BTC sorts first; with BTC skipped the plan is for ETH, with both skipped there is none.
        self.assertEqual(list(self.plan()['pairs']), [BTC])
        self.setUp()
        self.managed = {7, 8}
        cases['no stock']()
        self.assertEqual(list(self.plan()['pairs']), [ETH])
        self.setUp()
        self.managed = {7, 8}
        cases['nothing due']()
        self.assertIsNone(self.plan())

    def test_pair_name_and_refused_pins(self):
        self.managed = {7, 8}
        self.assertEqual(list(self.plan(pair_name=ETH)['pairs']), [ETH])
        first = self.plan()
        self.assertEqual(list(first['pairs']), [BTC])
        self.assertEqual(list(self.plan(refused={first['decision_sha256']})['pairs']), [ETH])


if __name__ == '__main__':
    unittest.main()
