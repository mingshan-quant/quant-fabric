"""An intent is released without an order only on proof that none was made.

AccountGate.settle_confirmed_no_create releases an intent that holds no
order on a fresh original native proof that the worker aborted before
creating it and the venue ledger has no matching order.
AccountGate.settle_venue_no_order releases a live intent after its frozen
request window has expired, on an independent venue query that found no
such order: either with the pair flat, or for a target ADD with the
account still holding that Trade, in which case the current reconciled
observation must still show exposure on the pair.  The live switch takes
only a boolean on a live gate.  Each case changes one input while every
other input stays valid.  Synthetic SQLite only; no key, network or order.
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
DAY_MS = 86_400_000


class NoCreateAndNoOrder(fixture.LiveTargetAddGate):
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

    def other_gate(self):
        other = self.path.with_name('test-gate.sqlite3')
        with sqlite3.connect(other) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        other.chmod(0o600)
        return AccountGate(other, environment='TEST', exchange='binance', account_id='fixture',
                           policy=self.policy, clock=lambda: self.now)

    # --- settle_confirmed_no_create ---------------------------------------

    def no_create(self, **change):
        return dict(dict(source='ORIGINAL_NATIVE_CONFIRMED_NO_CREATE', source_sha256=SOURCE, scope=self.gate.scope,
                         intent_id='qf-add', client_order_id='qf-add', run_id=RUN, package_sha256=PACKAGE,
                         observed_at=stamp(self.now), worker_phase='ABORTED_BEFORE_CREATE',
                         native_dispatch_state='ABSENT', native_matching_orders=0), **change)

    def test_no_create_releases_each_orderless_state_and_keeps_its_proof(self):
        for state in ('RESERVED', 'SUBMITTING', 'UNKNOWN'):
            for dispatch in ('ABSENT', 'NO_CREATE'):
                with self.subTest(state=state, dispatch=dispatch):
                    self.rewrite('qf-add', state=state, receipt=None)
                    proof = self.no_create(native_dispatch_state=dispatch)
                    row = self.gate.settle_confirmed_no_create('qf-add', proof)
                    self.assertEqual((row['state'], row['reason'], row['receipt']),
                                     ('NO_CREATE', 'ORIGINAL_CONFIRMED_NO_CREATE', proof))

    def test_no_create_of_a_released_intent_returns_it_unchanged(self):
        first = self.gate.settle_confirmed_no_create('qf-add', self.no_create())
        self.now += timedelta(seconds=1)
        self.assertEqual(self.gate.settle_confirmed_no_create('qf-add', self.no_create()), first)

    def test_no_create_proof_must_be_original_fresh_and_show_no_order(self):
        good = self.no_create()
        short = dict(good)
        short.pop('worker_phase')
        cases = {
            'not a record': list(good.items()),
            'extra field': dict(good, note='x'),
            'missing field': short,
            'other source': dict(good, source='WORKER_NO_CREATE'),
            'source not a digest': dict(good, source_sha256='x'),
            'other scope': dict(good, scope='other-scope'),
            'other worker phase': dict(good, worker_phase='CREATED'),
            'dispatched natively': dict(good, native_dispatch_state='DISPATCHED'),
            'a matching order': dict(good, native_matching_orders=1),
            'order count as text': dict(good, native_matching_orders='0'),
            'order count as a flag': dict(good, native_matching_orders=False),
            'twenty one seconds old': dict(good, observed_at=stamp(self.now - timedelta(seconds=21))),
            'from the future': dict(good, observed_at=stamp(self.now + timedelta(seconds=1))),
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.refused('explicit_original_no_create_proof_required',
                             self.gate.settle_confirmed_no_create, 'qf-add', proof)
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')
        old = dict(good, observed_at=stamp(self.now - timedelta(seconds=20)))
        self.assertEqual(self.gate.settle_confirmed_no_create('qf-add', old)['state'], 'NO_CREATE')

    def test_no_create_needs_this_orderless_intent(self):
        self.refused('no_create_identity_or_order_conflict', self.gate.settle_confirmed_no_create, 'qf-none',
                     self.no_create(intent_id='qf-none'))
        for name, change in {'other intent': dict(intent_id='qf-other'),
                             'other client order': dict(client_order_id='qf-other'),
                             'other run': dict(run_id='live-' + 'f' * 32),
                             'other package': dict(package_sha256='f' * 64)}.items():
            with self.subTest(name):
                self.refused('no_create_identity_or_order_conflict', self.gate.settle_confirmed_no_create,
                             'qf-add', self.no_create(**change))
        self.rewrite('qf-add', order_id='ETHUSDT:102')
        self.refused('no_create_identity_or_order_conflict', self.gate.settle_confirmed_no_create,
                     'qf-add', self.no_create())
        self.rewrite('qf-add', order_id=None, state='ORDER_KNOWN')
        self.refused('no_create_identity_or_order_conflict', self.gate.settle_confirmed_no_create,
                     'qf-add', self.no_create())

    # --- settle_venue_no_order --------------------------------------------

    def now_ms(self):
        return int(self.now.timestamp() * 1000)

    def no_order(self, held=False, **change):
        proof = dict(scope=self.gate.scope, intent_id='qf-add', client_order_id='qf-add', run_id=RUN,
                     package_sha256=PACKAGE, observed_at=stamp(self.now), source_sha256=SOURCE,
                     request_timestamp=self.now_ms() - 10_000, recvWindow=5000, venue_code=-2013,
                     pair_flat=not held, pair=PAIR, native_order_absent=True)
        if held:
            proof.update(trade_id=7, held_quantity='0.007', native_snapshot_sha256='1' * 64,
                         worker_wire_sha256='2' * 64, venue_query_sha256='3' * 64)
        proof.update(change)
        return proof

    def venue(self, proof):
        return self.gate.settle_venue_no_order('qf-add', proof)

    def test_flat_no_order_releases_each_dispatched_state_after_the_window(self):
        for state in ('SUBMITTING', 'UNKNOWN'):
            with self.subTest(state=state):
                self.rewrite('qf-add', state=state, receipt=None)
                proof = self.no_order()
                row = self.venue(proof)
                self.assertEqual((row['state'], row['reason'], row['receipt']),
                                 ('NO_CREATE', 'VENUE_CONFIRMED_NO_ORDER_AFTER_REQUEST_WINDOW', proof))
        self.assertEqual(self.venue(self.no_order(venue_code=-2013)), row)

    def test_held_add_no_order_releases_and_must_repeat_its_proof(self):
        proof = self.no_order(held=True)
        row = self.venue(proof)
        self.assertEqual((row['state'], row['receipt']), ('NO_CREATE', proof))
        self.now += timedelta(seconds=10)
        self.assertEqual(self.venue(proof), row)
        self.refused('held_add_already_settled_differently', self.venue,
                     dict(proof, venue_query_sha256='4' * 64))

    def test_no_order_needs_a_live_gate_and_a_record(self):
        gate = self.other_gate()
        self.refused('live_no_order_scope', gate.settle_venue_no_order, 'qf-add', self.no_order(scope=gate.scope))
        self.refused('live_no_order_scope', self.venue, list(self.no_order().items()))

    def test_no_order_proof_must_be_an_independent_query_for_this_intent(self):
        good = self.no_order()
        short = dict(good)
        short.pop('pair')
        held = self.no_order(held=True)
        held_short = dict(held)
        held_short.pop('venue_query_sha256')
        cases = {
            'extra field': dict(good, note='x'),
            'held fields on a flat proof': dict(good, trade_id=7),
            'missing field': short,
            'held proof missing a field': held_short,
            'other scope': dict(good, scope='other-scope'),
            'other intent': dict(good, intent_id='qf-other'),
            'source not a digest': dict(good, source_sha256='x'),
            'other venue code': dict(good, venue_code=-2011),
            'flatness unknown': dict(good, pair_flat=None),
            'absence only truthy': dict(good, native_order_absent=1),
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.refused('independent_venue_no_order_required', self.venue, proof)
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')

    def test_held_add_proof_must_name_the_trade_holding_and_evidence(self):
        cases = {
            'trade id as text': dict(trade_id='7'),
            'trade id zero': dict(trade_id=0),
            'nothing held': dict(held_quantity='0'),
            'snapshot not a digest': dict(native_snapshot_sha256='x'),
            'worker wire not a digest': dict(worker_wire_sha256='x'),
            'venue query not a digest': dict(venue_query_sha256='x'),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.refused('independent_held_add_no_order_required', self.venue, self.no_order(True, **change))

    def test_request_must_carry_the_frozen_window(self):
        for name, change in {'timestamp as text': dict(request_timestamp=str(self.now_ms() - 10_000)),
                             'timestamp as a float': dict(request_timestamp=float(self.now_ms() - 10_000)),
                             'other receive window': dict(recvWindow=6000)}.items():
            with self.subTest(name):
                self.refused('frozen_request_window_required', self.venue, self.no_order(**change))

    def test_request_window_must_have_expired_twice_over_but_less_than_three_days_ago(self):
        for age in (9_999, 3 * DAY_MS):
            with self.subTest(age=age):
                self.refused('expired_request_current_venue_query_required', self.venue,
                             self.no_order(request_timestamp=self.now_ms() - age))
        for name, at in {'twenty one seconds old': self.now - timedelta(seconds=21),
                         'from the future': self.now + timedelta(seconds=1)}.items():
            with self.subTest(name):
                self.refused('expired_request_current_venue_query_required', self.venue,
                             self.no_order(observed_at=stamp(at)))
        self.assertEqual(self.venue(self.no_order(request_timestamp=self.now_ms() - 3 * DAY_MS + 1,
            observed_at=stamp(self.now - timedelta(seconds=20))))['state'], 'NO_CREATE')

    def test_no_order_needs_this_orderless_dispatched_intent(self):
        self.refused('original_no_order_intent', self.gate.settle_venue_no_order, 'qf-none',
                     self.no_order(intent_id='qf-none'))
        for name, change in {'other client order': dict(client_order_id='qf-other'),
                             'other run': dict(run_id='live-' + 'f' * 32),
                             'other package': dict(package_sha256='f' * 64),
                             'other pair': dict(pair='BTC/USDT:USDT')}.items():
            with self.subTest(name):
                self.refused('original_no_order_intent', self.venue, self.no_order(**change))
        for state in ('RESERVED', 'ORDER_KNOWN'):
            with self.subTest(state=state):
                self.rewrite('qf-add', state=state)
                self.refused('original_no_order_intent', self.venue, self.no_order())
        self.rewrite('qf-add', state='SUBMITTING', order_id='ETHUSDT:102')
        self.refused('original_no_order_intent', self.venue, self.no_order())

    def test_held_add_target_must_be_a_non_reducing_add_to_this_trade(self):
        cases = {
            'an open': dict(action='OPEN'),
            'other trade': dict(trade_id=8),
            'other client order': dict(client_order_id='qf-other'),
            'other pair': dict(pair='BTC/USDT:USDT'),
            'selling into a long': dict(side='sell'),
            'reducing': dict(reduce_only=True),
            'reduce flag only falsy': dict(reduce_only=None),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.target_change(**change)
                self.refused('original_held_add_no_order_intent', self.venue, self.no_order(True))
        self.target_change(side='sell')
        self.assertEqual(self.venue(self.no_order(True, held_quantity='-0.007'))['state'], 'NO_CREATE')

    def test_held_add_needs_the_current_observation_holding_the_pair(self):
        cases = {
            'unreconciled': dict(reconciled=False),
            'unknown order': dict(unknown_orders=1),
            'other source': dict(source_sha256='9' * 64),
            'other version': dict(execution_version='9' * 40),
            'no exposure on the pair': dict(pair_notionals={PAIR: '0'}),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.reobserve(**change)
                self.refused('held_add_no_order_current_exposure_required', self.venue,
                             self.no_order(True, request_timestamp=self.now_ms() - 10_000))
        self.reobserve()
        self.now += timedelta(seconds=21)
        self.refused('held_add_no_order_current_exposure_required', self.venue, self.no_order(True))
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.venue(self.no_order(True, observed_at=stamp(self.now)))['state'], 'NO_CREATE')

    def test_held_add_observation_from_the_future_is_refused(self):
        # The query proof stays current; only the account observation is one
        # second ahead of the clock, so only the observation age check refuses.
        self.reobserve()
        self.now -= timedelta(seconds=1)
        self.refused('held_add_no_order_current_exposure_required', self.venue,
                     self.no_order(True, observed_at=stamp(self.now)))
        self.assertEqual(self.row('qf-add')['state'], 'SUBMITTING')
        self.now += timedelta(seconds=1)
        self.assertEqual(self.venue(self.no_order(True, observed_at=stamp(self.now)))['state'], 'NO_CREATE')

    # --- the live switch --------------------------------------------------

    def test_live_switch_takes_only_a_boolean_on_a_live_gate(self):
        self.refused('live_switch_scope', self.other_gate().set_live_enabled, True)
        for value in (1, 'true', None):
            with self.subTest(value=value):
                self.refused('live_switch_scope', self.gate.set_live_enabled, value)
        self.gate.set_live_enabled(True)
        self.assertIs(self.gate.snapshot()['live_enabled'], True)
        self.gate.set_live_enabled(False)
        self.assertIs(self.gate.snapshot()['live_enabled'], False)
        self.gate.set_live_enabled(True)
        self.assertIs(self.gate.snapshot()['live_enabled'], True)


if __name__ == '__main__':
    import unittest
    unittest.main()
