"""One net-target lot is frozen into the account book only when every input binds.

LiveAccountRoot.retain_rule_net_order is the last step before a net-target
order is offered to the account gate.  It checks the control, plan, snapshot
and venue source; the original trade; the market quote; an optional stored
pricing proof; the offer deadline; the published targets; requests still in
flight in the worker and the gate; the reconciled delta; an offer already
frozen under the same client id; and the retained live source file.

The collaborators that size, price, reconcile and prove legs are replaced with
small stand-ins so each of those checks can be broken alone while the rest
stays valid.  Existing integration tests drive the accepted paths.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import digest, encoded, stamp  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

PAIR = 'ETH/USDT:USDT'
RUN, PACKAGE, SCOPE = 'run-1', 'a' * 64, 'scope-a'
REV, DECISION, BASIS = '1' * 64, '2' * 64, '3' * 64
SNAP, QUOTE_SRC = '4' * 64, '5' * 64
RAW = b'{"venue":"source"}'
VSRC = sha256(RAW)
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
CLIENT = 'qf-net-1'


def at(seconds):
    return stamp(NOW + timedelta(seconds=seconds))


def adopted(action='OPEN'):
    return {'state': 'ADOPTED', 'seed': {'live_target_order': {'action': action}}}


class RetainRuleNetOrder(unittest.TestCase):

    def setUp(self):
        self.clock = NOW
        self.trade = dict(id=7, pair=PAIR, is_open=True, is_short=False, strategy='net',
                          open_date='2026-12-14T00:00:00', exchange='binance', leverage=2)
        self.snapshot = {'snapshot_sha256': SNAP, 'trades': [self.trade],
                         'orders': [dict(id=3, order_id='101', ft_trade_id=7, ft_pair=PAIR, ft_order_side='buy',
                                         amount=0.004)]}
        self.delta = {'state': 'REDUCE', 'trade_id': 7, 'residual_quantity': '-0.002'}
        self.plan = {'run_id': RUN, 'revision_sha256': REV, 'decision_sha256': DECISION, 'targets_sha256': None,
                     'validation_basis_sha256': BASIS, 'native_snapshot_sha256': SNAP, 'venue_source_sha256': VSRC,
                     'pairs': {PAIR: self.delta}}
        self.control = {'run_id': RUN, 'package_sha256': PACKAGE, 'reconciliation': 'PASS',
                        'live_rule_revision_sha256': REV, 'new_entries_allowed': True, 'snapshot_sha256': SNAP,
                        'live_venue': {'source_sha256': VSRC}}
        self.quote = {'pair': PAIR, 'side': 'sell', 'source_sha256': QUOTE_SRC, 'observed_at': at(-5),
                      'valid_until': at(30), 'order_type': 'limit', 'rate': '2000'}
        self.lot = {'state': 'READY', 'amount': '0.002', 'minimum_amount': '0.001'}
        self.protected = None
        self.worker_rows = []
        self.leg = adopted()
        self.raw = RAW

        self.gate_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.gate_db.close)
        self.gate_db.executescript('''
            CREATE TABLE account_gate_intents(scope TEXT, client_order_id TEXT, state TEXT, body TEXT);
            CREATE TABLE live_rule_publications(scope TEXT, run_id TEXT, revision INTEGER, revision_sha256 TEXT);
            CREATE TABLE live_rule_net_targets(scope TEXT, run_id TEXT, revision INTEGER, boundary TEXT,
                                               targets_sha256 TEXT, body TEXT);
        ''')
        self.publish_targets()
        self.consumer_db = sqlite3.connect(':memory:', isolation_level=None)
        self.addCleanup(self.consumer_db.close)
        self.consumer_db.executescript('''
            CREATE TABLE live_rule_pricing_requests(scope TEXT, run_id TEXT, pricing_sha256 TEXT, body TEXT);
            CREATE TABLE live_rule_pricing_results(scope TEXT, run_id TEXT, pricing_sha256 TEXT, state TEXT,
                                                   body TEXT);
        ''')

        @contextmanager
        def tx():
            yield self.gate_db

        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN, 'package_sha256': PACKAGE}
        account.gate = SimpleNamespace(scope=SCOPE, tx=tx)
        account.consumer = SimpleNamespace(directory=work.name, connect=lambda: self.consumer_db)
        account.base = Path(work.name)
        account.owner = 0
        account.uid = 65532
        account.venue_source_sha256 = VSRC
        account.clock = lambda: self.clock
        account._target_entry_leg = Mock(side_effect=lambda *a: self.leg)
        account._reconcile_rule_decision = Mock(side_effect=lambda *a, **k: (
            {PAIR: self.delta}, {'contributions': {}}, {}))
        account._entry_attribution_basis = Mock(return_value=None)
        account._rule_limit_quote = Mock(side_effect=lambda *a: (dict(self.quote), ('original',)))
        account._retain_rule_limit_originals = Mock(return_value=['kept'])
        account._timed_rule_plan = Mock(side_effect=lambda *a, **k: self.plan)
        account._priced_open_entry = Mock(return_value={'position_plan': {}})
        account.require_decision_endorsed = Mock()
        self.account = account

        self.offer_calls = []
        for target, value in (
                ('executor.account_native_client.check_entry_control', Mock()),
                ('executor.account_native_root.connect_ro', Mock(side_effect=self.worker)),
                ('executor.live_net_targets.target_order_offer', Mock(side_effect=self.offer)),
                ('executor.position_policy.live_net_order_quantity', Mock(side_effect=lambda *a, **k: self.lot)),
                ('executor.position_policy.replay_live_limit_lot', Mock())):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)
        for name, value in (('read_fixed', Mock(side_effect=lambda *a: self.protected or self.control)),
                            ('read_fixed_bytes', Mock(side_effect=lambda *a: self.raw)),
                            ('atomic_bytes', Mock())):
            started = patch.object(L, name, value)
            started.start()
            self.addCleanup(started.stop)

    def publish_targets(self, **over):
        payload = {'decision_sha256': DECISION, 'validation_basis_sha256': BASIS}
        payload.update(over)
        body = dict(payload, targets_sha256=digest(payload))
        self.plan['targets_sha256'] = body['targets_sha256']
        if getattr(self, 'request', None) is not None:
            self.request['targets_sha256'] = body['targets_sha256']
        self.gate_db.execute('DELETE FROM live_rule_publications')
        self.gate_db.execute('DELETE FROM live_rule_net_targets')
        self.gate_db.execute('INSERT INTO live_rule_publications VALUES (?,?,1,?)', (SCOPE, RUN, REV))
        self.gate_db.execute('INSERT INTO live_rule_net_targets VALUES (?,?,1,?,?,?)',
                             (SCOPE, RUN, 'b', body['targets_sha256'], encoded(body)))
        return body

    def worker(self, path, uid):
        db = sqlite3.connect(':memory:')
        db.executescript('CREATE TABLE live_wire_v1(client_id TEXT, body TEXT, state TEXT);'
                         'CREATE TABLE account_native_requests(client_id TEXT, phase TEXT, body TEXT);')
        for table, row in self.worker_rows:
            db.execute(f'INSERT INTO {table} VALUES (?,?,?)', row)
        db.commit()
        return db

    def offer(self, plan, symbol, lot, *, trade, rate, leverage, quote_until, now):
        self.offer_calls.append(dict(trade=trade, quote_until=quote_until, now=now))
        action = plan['pairs'][symbol]['state']
        return {'run_id': plan['run_id'], 'revision_sha256': plan['revision_sha256'],
                'decision_sha256': plan['decision_sha256'], 'targets_sha256': plan['targets_sha256'],
                'client_order_id': CLIENT, 'trade_id': plan['pairs'][symbol]['trade_id'], 'pair': symbol,
                'action': action, 'reduce_only': action in ('REDUCE', 'CLOSE'), 'amount': lot['amount'],
                'valid_until': quote_until}

    def retain(self, **over):
        args = dict(exchange=None, quote=self.quote, leverage='2', stoploss='-0.1')
        args.update(over)
        return self.account.retain_rule_net_order(self.snapshot, self.control, self.plan, PAIR, **args)

    def refused(self, name, change, error):
        with self.subTest(name):
            self.setUp()
            change()
            with self.assertRaisesRegex(ContractError, error):
                self.retain()

    # accepted paths

    def test_reduce_is_frozen_once_with_its_source(self):
        got = self.retain()
        self.assertEqual((got['state'], got['order']['client_order_id'], got['entry']), ('READY', CLIENT, None))
        stored = self.gate_db.execute('SELECT client_id,order_sha256,body,source FROM live_rule_net_order_offers'
                                      ).fetchall()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0][:3], (CLIENT, digest(got['order']), encoded(got['order'])))
        source = json.loads(stored[0][3])
        self.assertEqual((source['quote'], source['quantity'], source['entry']), (self.quote, self.lot, None))
        self.assertEqual(self.offer_calls[0]['trade']['entry_order_id'], '101')
        self.assertEqual(self.retain(), {'state': 'READY', 'order': got['order'], 'entry': None})

    def test_not_an_order_state_offers_nothing(self):
        for state in ('HOLD', 'WAIT'):
            with self.subTest(state):
                self.delta['state'] = state
                self.assertIsNone(self.retain())

    def test_lot_that_is_not_ready_is_returned_unfrozen(self):
        self.lot = {'state': 'BELOW_MINIMUM'}
        self.assertEqual(self.retain(), {'state': 'BELOW_MINIMUM', 'decision_sha256': DECISION, 'lot': self.lot})
        self.assertIsNone(self.gate_db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name='live_rule_net_order_offers'").fetchone())

    # control, plan and snapshot

    def test_control_plan_snapshot_and_venue_source_must_agree(self):
        error = 'live_net_offer_original_account_changed'
        self.refused('not reconciled', lambda: self.control.update(reconciliation='FAIL'), error)
        self.refused('other revision', lambda: self.control.update(live_rule_revision_sha256='f' * 64), error)
        for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'):
            self.refused(key, lambda key=key: self.control.update({key: True}), error)
        self.refused('plan snapshot', lambda: self.plan.update(native_snapshot_sha256='f' * 64), error)
        self.refused('native snapshot', lambda: self.snapshot.update(snapshot_sha256='f' * 64), error)
        self.refused('control snapshot', lambda: self.control.update(snapshot_sha256='f' * 64), error)
        self.refused('plan venue source', lambda: self.plan.update(venue_source_sha256='f' * 64), error)
        self.refused('control venue source', lambda: self.control['live_venue'].update(source_sha256='f' * 64),
                     error)
        self.refused('account venue source', lambda: setattr(self.account, 'venue_source_sha256', 'f' * 64), error)

    def test_new_entries_flag_only_stops_opens_and_adds(self):
        self.control['new_entries_allowed'] = False
        self.assertEqual(self.retain()['state'], 'READY')
        for state in ('ADD', 'OPEN'):
            with self.subTest(state):
                self.setUp()
                self.control['new_entries_allowed'] = False
                self.delta['state'] = state
                if state == 'OPEN':
                    self.delta['trade_id'] = None
                    self.snapshot['trades'] = []
                with self.assertRaisesRegex(ContractError, 'live_net_offer_original_account_changed'):
                    self.retain()

    # original trade

    def test_trade_must_be_the_single_open_trade_named_by_the_delta(self):
        error = 'live_net_offer_original_trade_changed'
        self.refused('no open trade', lambda: self.trade.update(is_open=False), error)
        self.refused('other trade id', lambda: self.trade.update(id=8), error)
        self.refused('two open trades', lambda: self.snapshot['trades'].append(dict(self.trade, id=8)), error)
        self.refused('no entry of the trade', lambda: self.snapshot['orders'][0].update(ft_trade_id=8), error)
        self.refused('entry on the exit side', lambda: self.snapshot['orders'][0].update(ft_order_side='sell'),
                     error)
        self.refused('open delta beside an open trade', lambda: self.delta.update(trade_id=None, state='OPEN'),
                     error)
        self.refused('birth leg not adopted', lambda: setattr(self, 'leg', {'state': 'PENDING',
                                                                          'seed': adopted()['seed']}), error)
        self.refused('birth leg is an add', lambda: setattr(self, 'leg', adopted('ADD')), error)

    def test_birth_is_the_lowest_entry_of_the_trade_side(self):
        self.snapshot['orders'].insert(0, dict(self.snapshot['orders'][0], id=9, order_id='909', amount=0.009))
        self.snapshot['orders'].append(dict(self.snapshot['orders'][0], id=1, order_id='100', ft_trade_id=8))
        self.retain()
        self.assertEqual(self.offer_calls[0]['trade']['entry_order_id'], '101')
        self.assertEqual(self.account._target_entry_leg.call_args.args[2:4], ('101', Decimal('0.004')))

    def test_decision_endorsement_is_only_for_priced_ordinary_offers(self):
        self.retain(timed_loaded={'live_rule_timed_exit_v1': False})
        self.account.require_decision_endorsed.assert_not_called()

    def test_short_trade_takes_its_sell_entry(self):
        self.trade['is_short'] = True
        self.snapshot['orders'][0]['ft_order_side'] = 'sell'
        self.delta['residual_quantity'] = '0.002'
        self.quote['side'] = 'buy'
        self.assertEqual(self.retain()['state'], 'READY')

    # market quote

    def test_quote_must_be_this_pair_side_source_and_fresh(self):
        error = 'live_net_offer_market_source'
        self.refused('other pair', lambda: self.quote.update(pair='SOL/USDT:USDT'), error)
        self.refused('other side', lambda: self.quote.update(side='buy'), error)
        self.refused('source not hex', lambda: self.quote.update(source_sha256='Z' * 64), error)
        self.refused('no source', lambda: self.quote.pop('source_sha256'), error)
        self.refused('older than 20s', lambda: self.quote.update(observed_at=at(-21)), error)
        self.refused('in the future', lambda: self.quote.update(observed_at=at(1)), error)
        with self.subTest('observed now is fine'):
            self.setUp()
            self.quote['observed_at'] = at(0)
            self.assertEqual(self.retain()['state'], 'READY')
        with self.subTest('exactly 20s old passes the quote check but leaves no time to offer'):
            self.setUp()
            self.quote['observed_at'] = at(-20)
            with self.assertRaisesRegex(ContractError, 'live_net_offer_original_account_changed'):
                self.retain()

    def test_missing_quote_is_read_and_its_originals_retained(self):
        got = self.retain(quote=None)
        self.assertEqual(self.account._rule_limit_quote.call_args.args[:2], (PAIR, 'sell'))
        source = json.loads(self.gate_db.execute('SELECT source FROM live_rule_net_order_offers').fetchone()[0])
        self.assertEqual(source['limit_market_originals'], ['kept'])
        self.assertEqual(got['state'], 'READY')

    def test_open_uses_the_initial_quote_and_needs_the_minimum_lot(self):
        self.delta.update(state='OPEN', trade_id=None, residual_quantity='0.002')
        self.snapshot['trades'] = []
        self.quote['side'] = 'buy'
        self.plan['initial_order_quotes'] = {PAIR: dict(self.quote)}
        self.lot['amount'] = self.lot['minimum_amount'] = '0.001'
        got = self.retain(quote=None)
        self.assertEqual(got['state'], 'READY')
        self.account._rule_limit_quote.assert_not_called()
        with self.subTest('different given quote'):
            self.gate_db.execute('DELETE FROM live_rule_net_order_offers')
            with self.assertRaisesRegex(ContractError, 'live_net_offer_initial_quote_changed'):
                self.retain(quote=dict(self.quote, rate='2001'))
        with self.subTest('lot above the minimum'):
            self.lot['amount'] = '0.002'
            with self.assertRaisesRegex(ContractError, 'live_net_pricing_initial_minimum_changed'):
                self.retain()
        with self.subTest('a reduce ignores the initial minimum'):
            self.setUp()
            self.plan['initial_order_quotes'] = {}
            self.lot['amount'] = '0.002'
            self.assertEqual(self.retain()['state'], 'READY')

    # deadline

    def test_offer_deadline_is_the_earliest_of_quote_and_sources(self):
        self.retain()
        self.assertEqual(self.offer_calls[-1]['quote_until'], at(15))
        for name, quote, sources, expected in (
                ('quote valid_until first', dict(valid_until=at(5)), None, at(5)),
                ('entry source first', {}, {'a': {'received_at': at(-10)}, 'b': {'received_at': at(-1)}}, at(10))):
            with self.subTest(name):
                self.setUp()
                self.quote.update(quote)
                if sources is not None:
                    self.delta['state'] = 'REDUCE'
                self.retain(entry_sources=sources)
                self.assertEqual(self.offer_calls[-1]['quote_until'], expected)

    def test_offer_must_still_be_valid_and_control_unchanged_in_the_book(self):
        error = 'live_net_offer_original_account_changed'
        self.refused('protected control changed', lambda: setattr(self, 'protected', dict(self.control, x=1)),
                     error)
        self.refused('expired exactly now', lambda: self.quote.update(valid_until=at(0)), 'live_net_offer')
        with self.subTest('one microsecond left is fine'):
            self.setUp()
            self.quote['valid_until'] = stamp(NOW + timedelta(microseconds=1))
            self.assertEqual(self.retain()['state'], 'READY')

    # published targets

    def test_offer_must_follow_the_newest_published_targets(self):
        error = 'live_net_offer_decision_changed'
        self.refused('no publication', lambda: self.gate_db.execute('DELETE FROM live_rule_publications'), error)
        self.refused('other revision', lambda: self.gate_db.execute(
            'UPDATE live_rule_publications SET revision_sha256=?', ('f' * 64,)), error)
        self.refused('other targets pin', lambda: self.gate_db.execute(
            'UPDATE live_rule_net_targets SET targets_sha256=?', ('f' * 64,)), error)
        self.refused('text not canonical', lambda: self.gate_db.execute(
            "UPDATE live_rule_net_targets SET body=body||' '"), error)

        def stored_body(**over):
            def change():
                body = {'decision_sha256': DECISION, 'validation_basis_sha256': BASIS,
                        'targets_sha256': self.plan['targets_sha256']}
                body.update(over)
                self.gate_db.execute('UPDATE live_rule_net_targets SET body=?', (encoded(body),))
            return change
        self.refused('body pin differs', stored_body(targets_sha256='e' * 64), error)
        self.refused('payload digest differs', stored_body(extra=1), error)

        for name, over in (('other decision', dict(decision_sha256='e' * 64)),
                           ('other validation basis', dict(validation_basis_sha256='e' * 64))):
            with self.subTest(name):
                self.setUp()
                body = self.publish_targets(**over)
                self.assertEqual(self.plan['targets_sha256'], body['targets_sha256'])
                with self.assertRaisesRegex(ContractError, error):
                    self.retain()

    def test_only_the_newest_revision_and_last_boundary_count(self):
        newer = {'decision_sha256': 'e' * 64, 'validation_basis_sha256': BASIS}
        newer = dict(newer, targets_sha256=digest(newer))
        self.gate_db.execute("INSERT INTO live_rule_net_targets VALUES (?,?,1,'a',?,?)",
                             (SCOPE, RUN, newer['targets_sha256'], encoded(newer)))
        self.assertEqual(self.retain()['state'], 'READY')
        self.gate_db.execute('DELETE FROM live_rule_net_order_offers')
        self.gate_db.execute("INSERT INTO live_rule_publications VALUES (?,?,2,?)", (SCOPE, RUN, REV))
        with self.assertRaisesRegex(ContractError, 'live_net_offer_decision_changed'):
            self.retain()

    # requests in flight

    def test_requests_in_flight_for_the_pair_block_the_offer(self):
        error = 'live_net_offer_original_request_pending'
        wire = encoded({'symbol': PAIR})
        for state in ('PREPARED', 'SUBMITTING', 'UNKNOWN', 'RETURNED'):
            self.refused(f'wire {state}', lambda state=state: self.worker_rows.append(
                ('live_wire_v1', ('c', wire, state))), error)
        for phase in ('REQUESTED', 'ARMED', 'CREATE_ATTEMPTED', 'UNKNOWN'):
            self.refused(f'native {phase}', lambda phase=phase: self.worker_rows.append(
                ('account_native_requests', ('c', phase, encoded({'pair': PAIR})))), error)
        for state in ('RESERVED', 'SUBMITTING', 'UNKNOWN'):
            self.refused(f'gate {state}', lambda state=state: self.gate_db.execute(
                'INSERT INTO account_gate_intents VALUES (?,?,?,?)', (SCOPE, 'c', state, encoded({'pair': PAIR}))),
                error)

    def test_finished_or_other_pair_requests_do_not_block(self):
        self.worker_rows += [('live_wire_v1', ('c', encoded({'symbol': PAIR}), 'ADOPTED')),
                             ('live_wire_v1', ('d', encoded({'symbol': 'SOL/USDT:USDT'}), 'PREPARED')),
                             ('account_native_requests', ('c', 'ORDER_RETURNED', encoded({'pair': PAIR}))),
                             ('account_native_requests', ('d', 'REQUESTED', encoded({'pair': 'SOL/USDT:USDT'})))]
        self.gate_db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?)',
                             (SCOPE, 'c', 'SETTLED', encoded({'pair': PAIR})))
        self.gate_db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?)',
                             ('scope-b', 'c', 'UNKNOWN', encoded({'pair': PAIR})))
        self.assertEqual(self.retain()['state'], 'READY')

    def test_the_approved_target_request_itself_may_be_waiting(self):
        target = {'client_order_id': CLIENT, 'action': 'REDUCE'}
        self.control['live_target_order'] = target
        self.worker_rows.append(('account_native_requests', (CLIENT, 'REQUESTED',
                                                             encoded({'pair': PAIR, 'position_plan':
                                                                      {'live_target_order': target}}))))
        self.gate_db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?)',
                             (SCOPE, CLIENT, 'RESERVED', encoded({'pair': PAIR})))
        self.assertEqual(self.retain()['state'], 'READY')
        error = 'live_net_offer_original_request_pending'
        for name, row in (('approved client created', (CLIENT, 'CREATE_ATTEMPTED', encoded(
                              {'pair': PAIR, 'position_plan': {'live_target_order': target}}))),
                          ('approved client other target', (CLIENT, 'ARMED', encoded(
                              {'pair': PAIR, 'position_plan': {'live_target_order': dict(target, x=1)}}))),
                          ('approved client no plan', (CLIENT, 'ARMED', encoded({'pair': PAIR}))),
                          ('other client', ('qf-other', 'REQUESTED', encoded(
                              {'pair': PAIR, 'position_plan': {'live_target_order': target}})))):
            with self.subTest(name):
                self.setUp()
                self.control['live_target_order'] = target
                self.worker_rows.append(('account_native_requests', row))
                with self.assertRaisesRegex(ContractError, error):
                    self.retain()
        for name, row in (('gate approved unknown', (SCOPE, CLIENT, 'UNKNOWN', encoded({'pair': PAIR}))),
                          ('gate other client', (SCOPE, 'qf-other', 'RESERVED', encoded({'pair': PAIR})))):
            with self.subTest(name):
                self.setUp()
                self.control['live_target_order'] = target
                self.gate_db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?)', row)
                with self.assertRaisesRegex(ContractError, error):
                    self.retain()
        with self.subTest('control names another client'):
            self.setUp()
            self.control['live_target_order'] = dict(target, client_order_id='qf-other')
            self.gate_db.execute('INSERT INTO account_gate_intents VALUES (?,?,?,?)',
                                 (SCOPE, CLIENT, 'RESERVED', encoded({'pair': PAIR})))
            with self.assertRaisesRegex(ContractError, error):
                self.retain()

    def test_reconciled_delta_must_be_the_planned_delta(self):
        self.account._reconcile_rule_decision.side_effect = lambda *a, **k: (
            {PAIR: dict(self.delta, residual_quantity='-0.001')}, {}, {})
        with self.assertRaisesRegex(ContractError, 'live_net_offer_reconciled_delta_changed'):
            self.retain()

    # an offer already frozen under the same client id

    def frozen(self, change=None, source_change=None):
        first = self.retain()
        if change or source_change:
            frozen = dict(first['order'])
            source = json.loads(self.gate_db.execute('SELECT source FROM live_rule_net_order_offers').fetchone()[0])
            if change:
                change(frozen)
            if source_change:
                source_change(source)
            self.gate_db.execute('UPDATE live_rule_net_order_offers SET order_sha256=?,body=?,source=?',
                                 (digest(frozen), encoded(frozen), encoded(source)))
        return first

    def test_frozen_offer_bytes_must_be_intact(self):
        error = 'live_net_offer_original_bytes_changed'
        for name, sql in (('pin', "UPDATE live_rule_net_order_offers SET order_sha256='%s'" % ('f' * 64)),
                          ('body', "UPDATE live_rule_net_order_offers SET body=body||' '"),
                          ('source', "UPDATE live_rule_net_order_offers SET source=source||' '")):
            with self.subTest(name):
                self.setUp()
                self.retain()
                self.gate_db.execute(sql)
                with self.assertRaisesRegex(ContractError, error):
                    self.retain()

    def test_frozen_offer_is_reused_only_while_the_same_and_in_time(self):
        first = self.frozen()
        self.clock = NOW + timedelta(seconds=1)
        self.assertEqual(self.retain(), {'state': 'READY', 'order': first['order'], 'entry': None})
        wait = {'state': 'WAIT_ORIGINAL_NET_OFFER', 'client_order_id': CLIENT}
        with self.subTest('frozen differs from the new offer'):
            self.setUp()
            self.frozen(lambda frozen: frozen.update(amount='0.001'))
            self.assertEqual(self.retain(), wait)
        with self.subTest('frozen expired exactly now'):
            self.setUp()
            self.frozen(lambda frozen: frozen.update(valid_until=at(0)))
            self.assertEqual(self.retain(), wait)
        with self.subTest('frozen outlives the new deadline'):
            self.setUp()
            self.frozen(lambda frozen: frozen.update(valid_until=at(16)))
            self.assertEqual(self.retain(), wait)
        with self.subTest('frozen ends exactly at the new deadline'):
            self.setUp()
            self.frozen(lambda frozen: frozen.update(valid_until=at(15)))
            self.assertEqual(self.retain()['state'], 'READY')

    # retained live source file

    def test_live_source_file_must_be_the_reconciled_source(self):
        error = 'live_net_offer_original_account_changed'
        self.refused('latest changed', lambda: setattr(self, 'raw', b'{}'), error)
        self.refused('account pin not hex', lambda: (setattr(self.account, 'venue_source_sha256', 'Z' * 64),
                                                     self.plan.update(venue_source_sha256='Z' * 64),
                                                     self.control['live_venue'].update(source_sha256='Z' * 64)),
                     error)
        self.setUp()
        retained = Path(self.account.consumer.directory) / 'live_sources'
        retained.mkdir()
        (retained / (VSRC + '.json')).write_bytes(RAW)
        self.assertEqual(self.retain()['state'], 'READY')
        L.atomic_bytes.assert_not_called()


class RetainPricedRuleNetOrder(RetainRuleNetOrder):
    """The same offer from a stored pricing request and proof."""

    def setUp(self):
        super().setUp()
        self.request = {'pricing_sha256': '6' * 64, 'pair': PAIR, 'delta': self.delta, 'quote': self.quote,
                        'leverage': '2', 'valid_until': at(25),
                        **{k: self.plan[k] for k in ('run_id', 'revision_sha256', 'decision_sha256',
                                                     'targets_sha256', 'validation_basis_sha256')}}
        self.auto_store = True
        self.store_pricing()

    def store_pricing(self, *, state='READY', proof=None, pin=None):
        proof = proof if proof is not None else {'pricing_sha256': self.request['pricing_sha256'],
                                                 'quantity': self.lot}
        pin = pin or digest(proof)
        self.quantity_pin = digest(proof)
        self.consumer_db.execute('DELETE FROM live_rule_pricing_requests')
        self.consumer_db.execute('DELETE FROM live_rule_pricing_results')
        self.consumer_db.execute('INSERT INTO live_rule_pricing_requests VALUES (?,?,?,?)',
                                 (SCOPE, RUN, self.request['pricing_sha256'], encoded(self.request)))
        self.consumer_db.execute('INSERT INTO live_rule_pricing_results VALUES (?,?,?,?,?)',
                                 (SCOPE, RUN, self.request['pricing_sha256'], state,
                                  encoded(dict(proof, quantity_sha256=pin))))

    def retain(self, **over):
        if self.auto_store:
            # The request shares the delta and quote; store what the caller would have priced.
            self.store_pricing()
        over.setdefault('priced', (self.request, self.quantity_pin))
        return super().retain(**over)

    def test_open_uses_the_initial_quote_and_needs_the_minimum_lot(self):
        self.skipTest('the unpriced class covers the initial quote; priced opens need risk sources')

    def test_frozen_offer_is_reused_only_while_the_same_and_in_time(self):
        super().test_frozen_offer_is_reused_only_while_the_same_and_in_time()
        with self.subTest('frozen from another pricing request'):
            self.setUp()
            self.frozen(source_change=lambda source: source.update(pricing_sha256='e' * 64))
            self.assertEqual(self.retain(), {'state': 'WAIT_ORIGINAL_NET_OFFER', 'client_order_id': CLIENT})

    def test_offer_deadline_is_the_earliest_of_quote_and_sources(self):
        super().test_offer_deadline_is_the_earliest_of_quote_and_sources()
        with self.subTest('pricing request first'):
            self.setUp()
            self.request['valid_until'] = at(3)
            self.store_pricing()
            self.retain()
            self.assertEqual(self.offer_calls[-1]['quote_until'], at(3))

    def test_decision_endorsement_is_only_for_priced_ordinary_offers(self):
        self.retain()
        self.account.require_decision_endorsed.assert_not_called()
        self.gate_db.execute('DELETE FROM live_rule_net_order_offers')
        self.retain(timed_loaded={'live_rule_timed_exit_v1': False})
        self.account.require_decision_endorsed.assert_called_once()

    def entry_case(self, state, *, initial=False):
        self.setUp()
        self.delta.update(state=state, residual_quantity='0.002')
        self.quote['side'] = 'buy'
        if state == 'OPEN':
            self.delta['trade_id'] = None
            self.snapshot['trades'] = []
        if initial:
            self.plan['initial_order_quotes'] = {PAIR: self.quote}
            self.lot['amount'] = self.lot['minimum_amount']
            if state == 'OPEN':
                self.request['initial_minimum'] = True
        self.account._check_target_account_fee = Mock(return_value={'fee_rate': '0.0005'})
        self.account._signed_add_risk = Mock(return_value=(
            {'stop_price': '1800', 'liquidation_price': '900', 'other': 1}, None, None))
        self.account._priced_entry_plan = Mock(return_value={'position_plan': {'kind': 'add'}})
        self.account._priced_open_entry = Mock(return_value={'position_plan': {'kind': 'open'}})
        return {'commission': {'received_at': at(-1)}, 'bracket': {'received_at': at(-1)}}

    def test_priced_open_and_add_build_their_own_entry_plan(self):
        for state, initial in (('OPEN', False), ('OPEN', True), ('ADD', False), ('ADD', True)):
            with self.subTest(state=state, initial=initial):
                sources = self.entry_case(state, initial=initial)
                got = self.retain(entry_sources=sources)
                plan = got['entry']['position_plan']
                self.assertEqual((plan['kind'], plan['live_target_order']), (state.lower(), got['order']))
                self.assertIs(plan.get('live_initial_minimum'), True if state == 'OPEN' and initial else None)
                if state == 'OPEN':
                    self.account._priced_entry_plan.assert_not_called()
                else:
                    self.account._priced_open_entry.assert_not_called()
                    self.assertEqual(self.account._priced_entry_plan.call_args.args[3],
                                     {'stop_price': '1800', 'liquidation_price': '900'})
        with self.subTest('entry without risk sources'):
            self.entry_case('ADD')
            with self.assertRaisesRegex(ContractError, 'live_net_entry_risk_source_missing'):
                self.retain()

    def test_initial_minimum_flag_must_match_an_initial_open(self):
        for state, initial, flag in (('OPEN', True, None), ('OPEN', False, True), ('ADD', True, True)):
            with self.subTest(state=state, initial=initial, flag=flag):
                sources = self.entry_case(state, initial=initial)
                if flag is None:
                    self.request.pop('initial_minimum', None)
                else:
                    self.request['initial_minimum'] = flag
                with self.assertRaisesRegex(ContractError, 'live_net_offer_pricing_changed'):
                    self.retain(entry_sources=sources)

    def test_pricing_request_must_be_this_delta_quote_and_plan(self):
        error = 'live_net_offer_pricing_changed'

        def request(**over):
            return lambda: self.request.update(over)
        self.refused('other pair', request(pair='SOL/USDT:USDT'), error)
        self.refused('other delta', request(delta=dict(self.delta, residual_quantity='-0.001')), error)
        self.refused('other quote', request(quote=dict(self.quote, rate='2001')), error)
        self.refused('other leverage', request(leverage='3'), error)
        self.refused('initial minimum on a reduce', request(initial_minimum=True), error)
        for key in ('run_id', 'revision_sha256', 'decision_sha256', 'targets_sha256', 'validation_basis_sha256'):
            self.refused(f'other {key}', request(**{key: 'e' * 64}), error)

    def test_stored_pricing_must_be_this_request_and_proof(self):
        error = 'live_net_offer_pricing_changed'

        def refused(name, change):
            with self.subTest(name):
                self.setUp()
                self.auto_store = False
                change()
                with self.assertRaisesRegex(ContractError, error):
                    self.retain()
        refused('not stored', lambda: self.consumer_db.execute('DELETE FROM live_rule_pricing_requests'))
        refused('result not ready', lambda: self.store_pricing(state='FAILED'))
        refused('other scope', lambda: self.consumer_db.execute(
            "UPDATE live_rule_pricing_requests SET scope='scope-b'"))
        refused('stored request differs', lambda: self.consumer_db.execute(
            'UPDATE live_rule_pricing_requests SET body=?', (encoded(dict(self.request, note=1)),)))
        refused('caller pin differs', lambda: setattr(self, 'quantity_pin', 'e' * 64))
        refused('stored pin is not the proof digest', lambda: (self.store_pricing(pin='e' * 64),
                                                               setattr(self, 'quantity_pin', 'e' * 64)))

        def other_pricing():
            proof = {'pricing_sha256': 'e' * 64, 'quantity': self.lot}
            self.store_pricing(proof=proof)
        refused('proof of other pricing', other_pricing)

    def test_timed_exit_offer_must_be_a_bound_reduce(self):
        timed = {'exit': 'timed'}
        loaded = {'live_rule_timed_exit_v1': True}
        self.plan['timed_exit'] = timed
        self.request['timed_exit'] = timed
        self.plan['exit_lots'] = [{'lot': 1}]
        self.store_pricing()
        got = self.retain(timed_loaded=loaded)
        self.assertEqual(got['state'], 'READY')
        source = json.loads(self.gate_db.execute('SELECT source FROM live_rule_net_order_offers').fetchone()[0])
        self.assertEqual(source['exit_attribution_basis']['lots'], [{'lot': 1}])
        self.account._reconcile_rule_decision.assert_not_called()
        self.account.require_decision_endorsed.assert_called_once()
        error = 'live_timed_offer_unbound'
        for name, change, args in (
                ('not loaded', None, dict(timed_loaded=None)),
                ('request without timed exit', lambda: (self.request.pop('timed_exit'), self.store_pricing()),
                 dict(timed_loaded=loaded)),
                ('not priced', None, dict(timed_loaded=loaded, priced=None))):
            with self.subTest(name):
                self.setUp()
                self.plan['timed_exit'] = timed
                self.request['timed_exit'] = timed
                self.store_pricing()
                if change:
                    change()
                with self.assertRaisesRegex(ContractError, error):
                    self.retain(**args)
        with self.subTest('timed plan changed'):
            self.setUp()
            self.plan['timed_exit'] = timed
            self.request['timed_exit'] = timed
            self.store_pricing()
            self.account._timed_rule_plan.side_effect = lambda *a, **k: dict(self.plan, x=1)
            with self.assertRaisesRegex(ContractError, 'live_timed_offer_original_changed'):
                self.retain(timed_loaded=loaded)


if __name__ == '__main__':
    unittest.main()
