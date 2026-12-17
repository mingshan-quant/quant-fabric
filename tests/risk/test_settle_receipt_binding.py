"""An intent is settled only by a receipt that proves its own original order.

AccountGate.settle releases a dispatched intent only for a fresh, original
native reconciliation of this scope that shows the order terminal, the
position flat, the account reconciled and no pending order, and that names
this intent's client order, run, package and order.  settle_zero_fill_target_add
releases a live target ADD whose venue order ended with nothing filled while
the account still holds the Trade: the proof must come from a live gate, name
a terminal venue status, zero quantity and zero fills, this intent's order on
its own pair and Trade, and the current reconciled observation that still
shows exposure on the pair.  Each case changes one input while every other
input stays valid.  Synthetic SQLite only; no key, network or order.
"""
from datetime import timedelta
from pathlib import Path
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_live_target_add_gate as fixture

from executor.account_gate_v1 import AccountGate, GateError, encoded, stamp

PAIR, RUN, PACKAGE, SOURCE, VERSION = fixture.PAIR, fixture.RUN, fixture.PACKAGE, fixture.SOURCE, fixture.VERSION
ADD_ORDER = 'ETHUSDT:102'


class SettleReceipts(fixture.LiveTargetAddGate):
    # Only the shared fixture's helpers are wanted here, not its own tests.
    locals().update({n: None for n in dir(fixture.LiveTargetAddGate) if n.startswith('test')})

    def setUp(self):
        super().setUp()
        self.gate = self.add_gate
        self.put(self.add, 'SUBMITTING')

    def put(self, body, state, order_id=None):
        with self.gate.tx() as c:
            c.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?,?,?,NULL,?,?,?)',
                      (self.gate.scope, body['intent_id'], encoded(body), state, 'FIXTURE', order_id,
                       body['client_order_id'], body['strategy_id'], body['signal_id']))

    def row(self, intent):
        with self.gate.tx() as c:
            return self.gate._row(c, intent)

    def rewrite(self, intent, **columns):
        with self.gate.tx() as c:
            for name, value in columns.items():
                c.execute(f'UPDATE account_gate_intents SET {name}=? WHERE scope=? AND intent_id=?',
                          (encoded(value) if isinstance(value, dict) else value, self.gate.scope, intent))

    def target_change(self, **change):
        body = json.loads(json.dumps(self.add))
        body['position_plan']['live_target_order'].update(change)
        self.rewrite('qf-add', body=body)

    def reobserve(self, **change):
        self.now += timedelta(seconds=1)
        self.gate.observe_account(dict(dict(environment='LIVE', exchange='binance', account_id='fixture',
            source_kind='OWNER_ACCOUNT_ALL_WRITERS', source_sha256=SOURCE, observed_at=stamp(self.now),
            equity='500', position_margin='7', pair_notionals={PAIR: '14'}, unknown_orders=0, reconciled=True,
            execution_version=VERSION, available_balance='100', reflected_client_order_ids=['qf-origin']),
            **change))

    def refused(self, why, call, *args):
        with self.assertRaisesRegex(GateError, why):
            call(*args)

    # --- settle -----------------------------------------------------------

    def receipt(self, intent='qf-add', **change):
        return dict(dict(source='ORIGINAL_NATIVE_ORDER_RECONCILIATION', source_sha256=SOURCE,
                         scope=self.gate.scope, intent_id=intent, client_order_id=intent, order_id=ADD_ORDER,
                         run_id=RUN, package_sha256=PACKAGE, observed_at=stamp(self.now), terminal=True,
                         position_flat=True, pending_orders=0, reconciled=True), **change)

    def test_settle_releases_a_dispatched_intent_and_keeps_its_receipt(self):
        receipt = self.receipt()
        row = self.gate.settle('qf-add', receipt)
        self.assertEqual((row['state'], row['reason'], row['order_id'], row['receipt']),
                         ('SETTLED', 'ORIGINAL_TERMINAL_FLAT', ADD_ORDER, receipt))

    def test_settle_accepts_each_dispatched_state(self):
        for state in ('UNKNOWN', 'ORDER_KNOWN'):
            with self.subTest(state=state):
                self.rewrite('qf-add', state=state, order_id=None, receipt=None)
                self.assertEqual(self.gate.settle('qf-add', self.receipt())['state'], 'SETTLED')

    def test_settle_of_a_settled_intent_returns_it_unchanged(self):
        first = self.gate.settle('qf-add', self.receipt())
        self.now += timedelta(seconds=1)
        self.assertEqual(self.gate.settle('qf-add', self.receipt()), first)
        self.refused('reconciliation_identity_changed', self.gate.settle, 'qf-add',
                     self.receipt(order_id='ETHUSDT:103'))

    def test_settle_needs_an_original_reconciliation_of_this_scope(self):
        good = self.receipt()
        short = dict(good)
        short.pop('reconciled')
        cases = {
            'not a record': list(good.items()),
            'extra field': dict(good, note='x'),
            'missing field': short,
            'other source': dict(good, source='WORKER_RECONCILIATION'),
            'source not a digest': dict(good, source_sha256='C' * 64),
            'other scope': dict(good, scope='other-scope'),
        }
        for name, receipt in cases.items():
            with self.subTest(name):
                self.refused('original_reconciliation_required', self.gate.settle, 'qf-add', receipt)
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')

    def test_settle_receipt_may_be_twenty_seconds_old_but_no_older_and_not_from_the_future(self):
        for at in (self.now - timedelta(seconds=21), self.now + timedelta(seconds=1)):
            with self.subTest(at=stamp(at)):
                self.refused('fresh_reconciliation_required', self.gate.settle, 'qf-add',
                             self.receipt(observed_at=stamp(at)))
        self.assertEqual(self.gate.settle('qf-add', self.receipt(
            observed_at=stamp(self.now - timedelta(seconds=20))))['state'], 'SETTLED')

    def test_settle_needs_terminal_flat_reconciled_and_no_pending_order(self):
        cases = {
            'not terminal': dict(terminal=False),
            'terminal only truthy': dict(terminal=1),
            'not flat': dict(position_flat=False),
            'flat only truthy': dict(position_flat='yes'),
            'not reconciled': dict(reconciled=False),
            'reconciled only truthy': dict(reconciled=1),
            'a pending order': dict(pending_orders=1),
            'pending count as text': dict(pending_orders='0'),
            'pending count as a flag': dict(pending_orders=False),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.refused('unknown_or_open_reservation_retained', self.gate.settle, 'qf-add',
                             self.receipt(**change))
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')

    def test_settle_needs_a_dispatched_intent(self):
        self.refused('no_original_intent', self.gate.settle, 'qf-none', self.receipt('qf-none'))
        self.rewrite('qf-add', state='RESERVED')
        self.refused('no_original_intent', self.gate.settle, 'qf-add', self.receipt())

    def test_settle_needs_this_intents_identity_and_order(self):
        cases = {
            'other intent': dict(intent_id='qf-other'),
            'other client order': dict(client_order_id='qf-other'),
            'other run': dict(run_id='live-' + 'f' * 32),
            'other package': dict(package_sha256='f' * 64),
            'empty order id': dict(order_id=''),
            'order id not text': dict(order_id=102),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.refused('reconciliation_identity_changed', self.gate.settle, 'qf-add', self.receipt(**change))
        self.rewrite('qf-add', state='ORDER_KNOWN', order_id=ADD_ORDER)
        self.refused('reconciliation_identity_changed', self.gate.settle, 'qf-add',
                     self.receipt(order_id='ETHUSDT:103'))
        self.assertEqual(self.gate.settle('qf-add', self.receipt())['state'], 'SETTLED')

    # --- settle_zero_fill_target_add --------------------------------------

    def zp(self, **change):
        return dict(dict(source='ORIGINAL_LIVE_ZERO_FILL_ADD', scope=self.gate.scope, source_sha256=SOURCE,
            intent_id='qf-add', client_order_id='qf-add', run_id=RUN, package_sha256=PACKAGE, pair=PAIR,
            order_id=ADD_ORDER, trade_id=7, observed_at=self.gate.snapshot()['account']['observation']['observed_at'],
            held_quantity='0.007', terminal_status='CANCELED', executed_quantity='0', fill_count=0,
            venue_receipt_sha256='1' * 64, native_snapshot_sha256='2' * 64, worker_wire_sha256='3' * 64), **change)

    def zero(self, proof=None):
        return self.gate.settle_zero_fill_target_add('qf-add', proof or self.zp())

    def test_zero_fill_add_is_settled_with_its_proof(self):
        proof = self.zp()
        row = self.zero(proof)
        self.assertEqual((row['state'], row['reason'], row['order_id'], row['receipt']),
                         ('SETTLED', 'VENUE_TERMINAL_ZERO_FILL_ADD', ADD_ORDER, proof))

    def test_each_terminal_venue_status_and_dispatched_state_settles(self):
        for state in ('SUBMITTING', 'UNKNOWN', 'ORDER_KNOWN'):
            for status in ('CANCELED', 'EXPIRED', 'EXPIRED_IN_MATCH', 'REJECTED'):
                with self.subTest(state=state, status=status):
                    self.rewrite('qf-add', state=state, order_id=None, receipt=None)
                    self.assertEqual(self.zero(self.zp(terminal_status=status))['state'], 'SETTLED')

    def test_zero_fill_add_settled_again_must_repeat_the_same_proof(self):
        proof = self.zp()
        first = self.zero(proof)
        self.now += timedelta(seconds=30)
        self.assertEqual(self.zero(proof), first)
        self.refused('zero_fill_add_already_settled_differently', self.zero,
                     dict(proof, venue_receipt_sha256='4' * 64))
        self.rewrite('qf-add', reason='ORIGINAL_TERMINAL_FLAT')
        self.refused('zero_fill_add_already_settled_differently', self.zero, proof)

    def test_zero_fill_add_proof_needs_a_live_gate(self):
        other = self.path.with_name('test-gate.sqlite3')
        with sqlite3.connect(other) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        other.chmod(0o600)
        gate = AccountGate(other, environment='TEST', exchange='binance', account_id='fixture',
                           policy=self.policy, clock=lambda: self.now)
        self.refused('original_live_zero_fill_add_required', gate.settle_zero_fill_target_add, 'qf-add',
                     self.zp(scope=gate.scope))

    def test_zero_fill_add_proof_must_show_nothing_filled_at_a_terminal_status(self):
        good = self.zp()
        short = dict(good)
        short.pop('fill_count')
        cases = {
            'not a record': list(good.items()),
            'extra field': dict(good, note='x'),
            'missing field': short,
            'other source': dict(good, source='ORIGINAL_LIVE_FILL'),
            'other scope': dict(good, scope='other-scope'),
            'other intent': dict(good, intent_id='qf-other'),
            'trade id as text': dict(good, trade_id='7'),
            'trade id zero': dict(good, trade_id=0),
            'open order': dict(good, terminal_status='NEW'),
            'filled order': dict(good, terminal_status='FILLED'),
            'quantity executed': dict(good, executed_quantity='0.001'),
            'quantity written another way': dict(good, executed_quantity='0.0'),
            'one fill': dict(good, fill_count=1),
            'fill count as text': dict(good, fill_count='0'),
            'fill count as false': dict(good, fill_count=False),
            'trade id as true': dict(good, trade_id=True),
            'source not a digest': dict(good, source_sha256='x'),
            'venue receipt not a digest': dict(good, venue_receipt_sha256='x'),
            'native snapshot not a digest': dict(good, native_snapshot_sha256='x'),
            'worker wire not a digest': dict(good, worker_wire_sha256='x'),
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.refused('original_live_zero_fill_add_required', self.zero, proof)
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')

    def test_zero_fill_add_needs_this_dispatched_intent(self):
        self.refused('zero_fill_add_intent_changed', self.gate.settle_zero_fill_target_add, 'qf-none',
                     self.zp(intent_id='qf-none'))
        for name, change in {'other client order': dict(client_order_id='qf-other'),
                             'other run': dict(run_id='live-' + 'f' * 32),
                             'other package': dict(package_sha256='f' * 64),
                             'other pair': dict(pair='BTC/USDT:USDT')}.items():
            with self.subTest(name):
                self.refused('zero_fill_add_intent_changed', self.zero, self.zp(**change))
        self.rewrite('qf-add', state='RESERVED')
        self.refused('zero_fill_add_intent_changed', self.zero, self.zp())

    def test_zero_fill_add_order_must_be_this_live_order(self):
        for name, order in {'other pair prefix': 'BTCUSDT:102', 'not a venue number': 'ETHUSDT:0102',
                            'no number': 'ETHUSDT:', 'not text': 102}.items():
            with self.subTest(name):
                self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp(order_id=order))
        self.rewrite('qf-add', order_id='ETHUSDT:103')
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp())
        self.rewrite('qf-add', order_id=ADD_ORDER)
        self.assertEqual(self.zero()['state'], 'SETTLED')

    def test_zero_fill_add_target_must_be_a_non_reducing_add_to_this_trade(self):
        cases = {
            'an open': dict(action='OPEN'),
            'other pair': dict(pair='BTC/USDT:USDT'),
            'other client order': dict(client_order_id='qf-other'),
            'trade id as text': dict(trade_id='7'),
            'other trade': dict(trade_id=8),
            'reducing': dict(reduce_only=True),
            'reduce flag only falsy': dict(reduce_only=None),
            'selling into a long': dict(side='sell'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.target_change(**change)
                self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp())
        self.rewrite('qf-add', body=self.add)
        self.assertEqual(self.zero()['state'], 'SETTLED')

    def test_zero_fill_add_needs_a_held_quantity_even_on_the_sell_side(self):
        # A short-side ADD with zero held quantity passes the side check
        # ('sell' for a quantity that is not above zero); only the non-zero
        # check refuses it.
        self.target_change(side='sell')
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp(held_quantity='0'))
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp(held_quantity='-0'))
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')
        self.assertEqual(self.zero(self.zp(held_quantity='-0.007'))['state'], 'SETTLED')

    def test_zero_fill_add_side_follows_the_held_quantity(self):
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp(held_quantity='0'))
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp(held_quantity='-0.007'))
        self.target_change(side='sell')
        self.refused('zero_fill_add_original_order_trade_changed', self.zero, self.zp())
        self.assertEqual(self.zero(self.zp(held_quantity='-0.007'))['state'], 'SETTLED')

    def test_zero_fill_add_needs_the_current_observation_holding_the_pair(self):
        cases = {
            'unreconciled': dict(reconciled=False),
            'unknown order': dict(unknown_orders=1),
            'other version': dict(execution_version='9' * 40),
            'no exposure on the pair': dict(pair_notionals={PAIR: '0'}),
            'pair missing': dict(pair_notionals={}),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.reobserve(**change)
                self.refused('zero_fill_add_current_held_exposure_required', self.zero, self.zp())
        self.reobserve()
        stale = self.zp()
        self.now += timedelta(seconds=1)
        self.reobserve()
        self.refused('zero_fill_add_current_held_exposure_required', self.zero, stale)
        self.refused('zero_fill_add_current_held_exposure_required', self.zero, self.zp(source_sha256='9' * 64))
        self.assertEqual(self.zero()['state'], 'SETTLED')

    def test_zero_fill_add_observation_may_be_twenty_seconds_old_but_no_older(self):
        proof = self.zp()
        self.now += timedelta(seconds=21)
        self.refused('zero_fill_add_current_held_exposure_required', self.zero, proof)
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.zero(proof)['state'], 'SETTLED')


if __name__ == '__main__':
    import unittest
    unittest.main()
