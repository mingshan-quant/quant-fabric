"""Live wire seeds, target ownership and recovery refusals. Offline fakes only: no key, network or order."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from executor.live_orders_v1 import WireError, WireJournal, encoded, seed_for, target_trade_identity

PAIR = 'ETH/USDT:USDT'
RUN = 'live-' + 'a' * 32
BIND = {'mode': 'LIVE', 'run_id': RUN, 'account_gate_scope': {'environment': 'LIVE', 'live_enabled': True}}
OPENED = datetime(2026, 11, 6, 9, tzinfo=timezone.utc)


def trade(id=7, pair=PAIR, short=False, is_open=True, entry='123', leverage=1.0):
    side = 'sell' if short else 'buy'
    held = NS(id=id, pair=pair, is_short=short, is_open=is_open, entry_side=side,
              orders=[NS(ft_order_side=side, id=1, ft_trade_id=id, ft_pair=pair, order_id=entry)],
              open_date_utc=OPENED, strategy='Fixture', exchange='binance', leverage=leverage, updated=[])
    held.update_trade = held.updated.append
    return held


class Session:
    def __init__(self, rows=(), trades=None):
        self.rows = list(rows)
        self.trades = trades or {}
        self.added = []

    def scalars(self, statement):
        return NS(all=lambda: list(self.rows))

    def get(self, model, key):
        return self.trades.get(key)

    def add(self, value):
        self.added.append(value)


class FakeTrade:
    """Stands in for the ORM class so recovery runs without a trade database."""
    commits = 0

    def __init__(self, **values):
        self.values = values
        self.orders = []
        self.updated = []

    def update_trade(self, order):
        self.updated.append(order)

    @classmethod
    def commit(cls):
        cls.commits += 1


class FakeOrder:
    order_id = ft_pair = None

    @staticmethod
    def parse_from_ccxt_object(order, pair, side, amount, rate):
        return NS(id=order['id'], pair=pair, side=side, amount=amount, rate=rate)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'entry_attempts.sqlite3'
        with sqlite3.connect(self.db) as c:
            c.execute('CREATE TABLE order_bindings(pair TEXT,order_id TEXT,signal_at TEXT,kind TEXT,at TEXT,'
                      'PRIMARY KEY(pair,order_id))')
        self.orders = {}
        self.api = NS(options={}, create_order=None, fetch_order=self.fetch)
        self.j = WireJournal(self.db, BIND, self.api)

    def fetch(self, id, symbol, params):
        return self.orders[params['origClientOrderId']]

    @contextmanager
    def session(self, rows=(), trades=None, open_trades=()):
        self.store = Session(rows, trades)
        FakeTrade.session = self.store
        FakeTrade.commits = 0
        FakeTrade.get_open_trades = staticmethod(lambda: list(open_trades))
        with patch('freqtrade.persistence.Trade', FakeTrade), patch('freqtrade.persistence.Order', FakeOrder), \
                patch('sqlalchemy.select', lambda model: NS(where=lambda *terms: None)):
            yield

    def adopt(self, client='qf-open', run=RUN, kind='ENTRY', returned_client=None, oid='123', **plan):
        values = dict(action='OPEN', client_order_id=client, trade_id=None, position_quantity='0',
                      side='buy', reduce_only=False)
        values.update(plan)
        with self.j.tx() as c:
            c.execute("INSERT INTO live_wire_v1 VALUES(?,?,?,'ADOPTED',?,'2026-11-06T09:00:00Z')",
                      (client, encoded({'symbol': PAIR, 'run_id': run}),
                       encoded({'kind': kind, 'live_target_order': values}),
                       encoded({'id': oid, 'clientOrderId': returned_client or client})))


class TargetOwnership(Base):
    def test_only_the_single_adopted_open_order_of_this_run_owns_the_trade(self):
        self.adopt()
        self.assertTrue(self.j.owns_target_trade(trade()))
        self.assertFalse(self.j.owns_target_trade(trade(entry='124')))
        self.assertFalse(self.j.owns_target_trade(trade(pair='BTC/USDT:USDT')))

    def test_short_trade_needs_a_sell_open(self):
        self.adopt(side='sell')
        self.assertTrue(self.j.owns_target_trade(trade(short=True)))
        self.assertFalse(self.j.owns_target_trade(trade(short=False)))

    def test_each_plan_field_must_match(self):
        cases = [dict(run='live-' + 'b' * 32), dict(kind='EXIT'), dict(returned_client='qf-other'),
                 dict(action='ADD'), dict(client_order_id='qf-other'), dict(trade_id=7),
                 dict(trade_id=0), dict(position_quantity='0.0'), dict(position_quantity='0.01'),
                 dict(side='sell'), dict(reduce_only=True), dict(reduce_only=None), dict(reduce_only=0)]
        for case in cases:
            with self.subTest(case=case):
                with self.j.tx() as c:
                    c.execute('DELETE FROM live_wire_v1')
                self.adopt(**case)
                self.assertFalse(self.j.owns_target_trade(trade()))

    def test_two_adopted_rows_for_one_entry_own_nothing(self):
        self.adopt()
        self.adopt(client='qf-open-2')
        self.assertFalse(self.j.owns_target_trade(trade()))

    def test_unadopted_row_owns_nothing(self):
        self.adopt()
        with self.j.tx() as c:
            c.execute("UPDATE live_wire_v1 SET state='RETURNED'")
        self.assertFalse(self.j.owns_target_trade(trade()))

    def test_ownership_needs_an_open_original_trade(self):
        self.adopt()
        for bad in (trade(is_open=False), trade(entry='0'), trade(id=0), NS(**{**vars(trade()), 'id': '7'})):
            with self.subTest(bad=bad), self.assertRaisesRegex(WireError, 'original_trade_required'):
                self.j.owns_target_trade(bad)


class Seeds(Base):
    def bot(self, owns=True):
        self.j.owns_target_trade = lambda t: owns
        return NS(_qf_live_wire=self.j, _qf_binding=BIND)

    def test_exit_needs_exactly_one_open_trade_of_the_pair(self):
        kw = dict(pair=PAIR, rate=2000, side='sell', amount=.01, reduceOnly=True)
        for opened in ((), (trade(), trade(id=8)), (trade(pair='BTC/USDT:USDT'),)):
            with self.subTest(n=len(opened)), self.session(open_trades=opened), \
                    self.assertRaisesRegex(WireError, 'live_exit_single_trade'):
                seed_for(self.bot(), kw, None)
        with self.session(open_trades=(trade(), trade(id=8, pair='BTC/USDT:USDT'))):
            client, seed = seed_for(self.bot(), kw, None)
        self.assertTrue(client.startswith('qf-x-'))
        self.assertEqual(len(client), 29)
        self.assertEqual((seed['kind'], seed['trade_id'], seed['pair'], seed['rate']), ('EXIT', 7, PAIR, '2000'))

    def test_exit_client_changes_with_run_sequence_and_terminal_failures(self):
        kw = dict(pair=PAIR, rate=2000, side='sell', amount=.01, reduceOnly=True)
        signal = dict(signal_at='2026-11-06T09:00:00Z', daily_request_id='d1', retirement_sha256='r' * 64)
        held = trade()
        with self.session(open_trades=(held,)):
            first, seed = seed_for(self.bot(), kw, signal)
            self.assertEqual(seed['signal_at'], signal['signal_at'])
            self.assertEqual((seed['daily_request_id'], seed['retirement_sha256']), ('d1', 'r' * 64))
            self.assertEqual(seed_for(self.bot(), kw, signal)[0], first)
            other = NS(_qf_live_wire=self.j, _qf_binding=dict(BIND, run_id='live-' + 'c' * 32))
            self.assertNotEqual(seed_for(other, kw, signal)[0], first)
            held.orders.append(NS(ft_order_side='sell', id=2, ft_trade_id=7, ft_pair=PAIR, order_id='200'))
            second = seed_for(self.bot(), kw, signal)[0]
            self.assertNotEqual(second, first)
            held.orders.append(NS(ft_order_side='buy', id=3, ft_trade_id=7, ft_pair=PAIR, order_id='300'))
            self.assertEqual(seed_for(self.bot(), kw, signal)[0], second)
            self.fail_exit('qf-b', 'EXIT', 7, 0)
            self.fail_exit('qf-c', 'ENTRY', 7, 1)
            self.fail_exit('qf-d', 'EXIT', 8, 1)
            self.assertEqual(seed_for(self.bot(), kw, signal)[0], second)
            self.fail_exit('qf-a', 'EXIT', 7, 1)
            third = seed_for(self.bot(), kw, signal)[0]
            self.assertNotIn(third, (first, second))
            self.fail_exit('qf-e', 'EXIT', 7, 1)
            self.assertNotIn(seed_for(self.bot(), kw, signal)[0], (first, second, third))

    def fail_exit(self, client, kind, trade_id, terminal):
        with self.j.tx() as c:
            c.execute("INSERT INTO live_wire_v1 VALUES(?,'{}',?,'ADOPTED_NO_ORDER',NULL,'t')",
                      (client, encoded({'kind': kind, 'trade_id': trade_id})))
            c.execute('INSERT INTO live_wire_no_orders_v1 VALUES(?,?)', (client, encoded({'terminal': terminal})))

    def test_exit_without_signal_keeps_only_the_core_fields(self):
        kw = dict(pair=PAIR, rate='2000.10', side='sell', amount=.01, reduceOnly=True)
        with self.session(open_trades=(trade(),)):
            _, seed = seed_for(self.bot(), kw, {'signal_at': 'x', 'daily_request_id': '', 'retirement_sha256': None})
        self.assertEqual(set(seed), {'kind', 'trade_id', 'pair', 'rate', 'signal_at'})
        self.assertEqual(seed['rate'], '2000.1')

    def test_target_exit_must_name_the_same_owned_trade(self):
        held = trade()
        plan = {'client_order_id': 'qf-target-reduce', 'action': 'REDUCE'}
        kw = dict(pair=PAIR, rate=2000, side='sell', amount=.01, reduceOnly=True)
        signal = dict(live_target_order=plan, signal_at='2026-11-06T09:00:00Z', trade=held)
        with self.session(open_trades=(held,)):
            for owns, sig in ((False, signal), (True, dict(signal, trade=trade())), (True, dict(signal, trade=None))):
                with self.subTest(owns=owns, same=sig['trade'] is held), \
                        self.assertRaisesRegex(WireError, 'live_exit_original_target_not_owned'):
                    seed_for(self.bot(owns), kw, sig)
            client, seed = seed_for(self.bot(), kw, signal)
        self.assertEqual(client, 'qf-target-reduce')
        self.assertEqual(seed, {'kind': 'EXIT', 'trade_id': 7, 'pair': PAIR, 'rate': '2000',
                                'signal_at': signal['signal_at'], 'live_target_order': plan,
                                'target_trade': target_trade_identity(held)})

    def test_entry_needs_the_original_signal_and_its_client_id(self):
        for reduce in (None, False, 1, 'true'):
            kw = dict(pair=PAIR, rate=2000, side='buy', amount=.01, leverage=1, reduceOnly=reduce)
            for signal in (None, {}, {'client_id': ''}, {'client_id': None, 'signal_at': 'x'}):
                with self.subTest(reduce=reduce, signal=signal), \
                        self.assertRaisesRegex(WireError, 'live_entry_original_signal'):
                    seed_for(self.bot(), kw, signal)

    def test_add_needs_an_owned_trade_but_open_does_not(self):
        held = trade()
        kw = dict(pair=PAIR, rate=2000, side='buy', amount=.01, leverage=1)
        add = dict(action='ADD', client_order_id='qf-target-add')
        signal = dict(client_id='qf-target-add', signal_at='2026-11-06T09:00:00Z', live_target_order=add, trade=held)
        with self.assertRaisesRegex(WireError, 'live_add_original_target_not_owned'):
            seed_for(self.bot(owns=False), kw, signal)
        client, seed = seed_for(self.bot(), kw, signal)
        self.assertEqual(client, 'qf-target-add')
        self.assertEqual(seed, {'kind': 'ENTRY', 'pair': PAIR, 'rate': '2000', 'signal_at': signal['signal_at'],
                                'trade_id': 7, 'target_trade': target_trade_identity(held),
                                'live_target_order': add})

    def test_open_seed_mirrors_the_trade_constructor(self):
        bot = self.bot(owns=False)
        bot.exchange = NS(id='binance', get_fee=lambda symbol: .0004, precisionMode=4, precision_mode_price=4,
                          get_precision_amount=lambda p: .001, get_precision_price=lambda p: .01,
                          get_contract_size=lambda p: 1.0)
        bot.strategy = NS(get_strategy_name=lambda: 'Fixture')
        bot.config = {'timeframe': '5m'}
        kw = dict(pair=PAIR, rate=2000, side='sell', amount=.03, leverage=3)
        plan = dict(action='OPEN', client_order_id='qf-open')
        signal = dict(client_id='qf-open', signal_at='2026-11-06T09:00:00Z', enter_tag='t',
                      daily_request_id='d1', live_target_order=plan)
        client, seed = seed_for(bot, kw, signal)
        self.assertEqual(client, 'qf-open')
        values = seed['trade']
        self.assertEqual(values['stake_amount'], 20.0)
        self.assertEqual((values['is_short'], values['leverage'], values['timeframe']), (True, 3.0, 5))
        self.assertEqual((values['fee_open'], values['fee_close'], values['amount']), (.0004, .0004, 0))
        self.assertEqual((values['base_currency'], values['stake_currency']), ('ETH', 'USDT'))
        self.assertEqual((seed['daily_request_id'], seed['live_target_order']), ('d1', plan))
        _, plain = seed_for(bot, dict(kw, side='buy'), dict(client_id='qf-open', signal_at='x'))
        self.assertFalse(plain['trade']['is_short'])
        self.assertNotIn('daily_request_id', plain)
        self.assertNotIn('live_target_order', plain)

    def test_seed_rate_must_be_positive(self):
        for rate in (0, -1, 'nan', 'x'):
            with self.subTest(rate=rate), self.assertRaisesRegex(WireError, 'positive_amount'):
                seed_for(self.bot(), dict(pair=PAIR, rate=rate, side='buy', amount=.01), {'client_id': 'qf-a'})


class Recovery(Base):
    body = {'symbol': PAIR, 'side': 'buy', 'amount': '0.01', 'run_id': RUN}

    def order(self, client, oid='555', filled=.01, status='closed', timestamp=None):
        value = {'id': oid, 'clientOrderId': client, 'symbol': PAIR, 'side': 'buy', 'amount': .01,
                 'filled': filled, 'status': status}
        if timestamp is not None:
            value['timestamp'] = timestamp
        return value

    def recover(self, seed, client='qf-c', returned=True, state='RETURNED', rows=(), trades=None, **order):
        value = self.order(client, **order)
        self.orders[client] = value
        received = []
        account = NS(returned=lambda c, o, **kw: received.append(('returned', c, o['id'])),
                     rejected=lambda c: received.append(('rejected', c)))
        with self.j.tx() as c:
            c.execute("INSERT OR REPLACE INTO live_wire_v1 VALUES(?,?,?,?,?,'t')",
                      (client, encoded(self.body), encoded(seed), state, encoded(value) if returned else None))
        with self.session(rows, trades):
            self.j.recover_one(client, encoded(self.body), encoded(seed), state,
                               encoded(value) if returned else None, account)
        with self.j.tx() as c:
            row = c.execute('SELECT state FROM live_wire_v1 WHERE client_id=?', (client,)).fetchone()
            bound = c.execute('SELECT pair,order_id,kind FROM order_bindings').fetchall()
        return received, row[0], bound

    def seed(self, kind='ENTRY', **extra):
        return dict(kind=kind, pair=PAIR, rate='2000', signal_at='2026-11-06T09:00:00Z', **extra)

    def test_two_local_orders_with_the_returned_id_stop_recovery(self):
        native = NS(ft_trade_id=7)
        with self.assertRaisesRegex(WireError, 'live_recovery_duplicate_native_order'):
            self.recover(self.seed('EXIT', trade_id=7), rows=(native, native))
        with self.assertRaisesRegex(WireError, 'live_recovery_duplicate_native_order'):
            self.recover(self.seed('EXIT', trade_id=7), returned=False, rows=(native, native))

    def test_one_local_order_is_adopted_and_bound(self):
        received, state, bound = self.recover(self.seed('EXIT', trade_id=7), rows=(NS(ft_trade_id=7),))
        self.assertEqual((received, state, bound), ([], 'ADOPTED', [(PAIR, '555', 'EXIT')]))
        received, state, _ = self.recover(self.seed(), client='qf-d', rows=(NS(ft_trade_id=7),), oid='556')
        self.assertEqual((received, state), ([('returned', 'qf-d', '556')], 'ADOPTED'))

    def test_the_planned_target_trade_must_be_unchanged(self):
        held = trade(id=7)
        identity = target_trade_identity(held)
        seed = self.seed(target_trade=identity)
        bad = [dict(trades={}), dict(trades={7: trade(id=7, pair='BTC/USDT:USDT')}),
               dict(trades={7: held}, rows=(NS(ft_trade_id=8),)),
               dict(trades={7: trade(id=7, leverage=2.0)}), dict(trades={7: trade(id=7, entry='124')}),
               dict(trades={7: trade(id=7, short=True)})]
        for case in bad:
            with self.subTest(case=case), \
                    self.assertRaisesRegex(WireError, 'live_recovery_original_target_trade_changed'):
                self.recover(seed, **case)
        with self.assertRaisesRegex(WireError, 'original_trade_required'):
            self.recover(seed, trades={7: trade(id=7, is_open=False)})
        received, state, _ = self.recover(seed, trades={7: trade(id=7, is_open=False)}, rows=(NS(ft_trade_id=7),))
        self.assertEqual((received, state), ([('returned', 'qf-c', '555')], 'ADOPTED'))

    def test_a_zero_fill_terminal_entry_adds_no_trade(self):
        for status in ('canceled', 'expired', 'rejected'):
            for seed in (self.seed(), self.seed(target_trade=target_trade_identity(trade()))):
                with self.subTest(status=status, target='target_trade' in seed):
                    received, state, _ = self.recover(seed, client='qf-z', trades={7: trade()}, filled=0,
                                                      status=status)
                    self.assertEqual((received, state), ([('returned', 'qf-z', '555')], 'ADOPTED'))

    def test_exit_recovery_needs_the_seeded_trade_on_the_same_pair(self):
        for trades in ({}, {7: trade(pair='BTC/USDT:USDT')}, {8: trade(id=8)}):
            with self.subTest(trades=trades), self.assertRaisesRegex(WireError, 'live_recovery_exit_trade'):
                self.recover(self.seed('EXIT', trade_id=7), trades=trades)

    def test_target_trade_keeps_every_fill_except_a_zero_fill_terminal_entry(self):
        cases = [(self.seed(), .01, 'closed'), (self.seed(), 0, 'open'), (self.seed(), .005, 'canceled'),
                 (self.seed('EXIT', trade_id=7), 0, 'canceled'), (self.seed('EXIT', trade_id=7), .01, 'closed')]
        for base, filled, status in cases:
            held = trade()
            seed = dict(base, target_trade=target_trade_identity(held))
            with self.subTest(kind=seed['kind'], filled=filled, status=status):
                received, state, _ = self.recover(seed, client='qf-t', trades={7: held}, filled=filled,
                                                  status=status)
                self.assertEqual([(o.id, o.pair, o.side, o.amount, o.rate) for o in held.orders[1:]],
                                 [('555', PAIR, 'buy', .01, 2000.0)])
                self.assertEqual(len(held.updated), 1)
                self.assertEqual((FakeTrade.commits, self.store.added, state), (1, [], 'ADOPTED'))
                self.assertEqual(received, [('returned', 'qf-t', '555')] if seed['kind'] == 'ENTRY' else [])

    def test_exit_fill_goes_to_the_seeded_trade(self):
        held = trade()
        self.recover(self.seed('EXIT', trade_id=7), trades={7: held}, filled=0, status='canceled')
        self.assertEqual([o.id for o in held.orders[1:]], ['555'])
        self.assertEqual(FakeTrade.commits, 1)

    def test_untargeted_entry_with_any_fill_or_open_order_builds_its_trade(self):
        values = dict(pair=PAIR, trading_mode='futures', open_date='2026-11-06T09:00:00+00:00', amount=0)
        for filled, status, stamp in ((.01, 'closed', 1793955660000), (.004, 'canceled', None),
                                      (0, 'open', None), (.01, 'expired', 1793955660000)):
            with self.subTest(filled=filled, status=status):
                self.recover(self.seed(trade=values), client='qf-n', filled=filled, status=status,
                             timestamp=stamp)
                built = self.store.added
                self.assertEqual(len(built), 1)
                self.assertEqual(built[0].values['trading_mode'].value, 'futures')
                expected = OPENED if stamp is None else datetime(2026, 11, 6, 9, 1, tzinfo=timezone.utc)
                self.assertEqual(built[0].values['open_date'], expected)
                self.assertEqual([o.id for o in built[0].orders], ['555'])

    def test_rejected_without_order_releases_only_entries(self):
        received, state, bound = self.recover(self.seed(), state='REJECTED_NO_ORDER', returned=False)
        self.assertEqual((received, state, bound), ([('rejected', 'qf-c')], 'ADOPTED_NO_ORDER', []))
        received, state, bound = self.recover(self.seed('EXIT', trade_id=7), client='qf-e',
                                              state='REJECTED_NO_ORDER', returned=False)
        self.assertEqual((received, state, bound), ([], 'ADOPTED_NO_ORDER', []))


if __name__ == '__main__':
    unittest.main()
