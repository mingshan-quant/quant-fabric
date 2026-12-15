"""A zero-fill net-target ADD is closed out only against the right held trade.

Two LiveAccountRoot steps are pinned here, each condition broken alone while
everything else stays valid:

* _held_target_add_trade finds the one open trade an ADD may join: same pair
  and strategy, the target's trade id, a held and expected position on the
  trade's side, and the trade's own lowest-id entry order as its birth.
* terminal_target_add accepts a venue-terminal ADD with no fills only when the
  local row, venue order, live venue source, native snapshot, held trade,
  original OPEN leg and this ADD's own returned leg all agree.

Existing tests drive the accepted paths; most single-condition breaks were not
covered.
"""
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
from executor.account_gate_v1 import digest  # noqa: E402
from executor.account_native_root import native_target_trade_identity  # noqa: E402
from executor.freqtrade_consumer import _json  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

PAIR = 'ETH/USDT:USDT'
SYMBOL = 'ETHUSDT'
CLIENT = 'qf-add'
NOW = datetime(2026, 12, 15, 6, 0, 10, tzinfo=timezone.utc)
OBSERVED = '2026-12-15T06:00:00Z'
RAW_SOURCE = b'{"venue":"source"}'
SOURCE_SHA = sha256(RAW_SOURCE)


def open_trade(**over):
    row = dict(id=7, pair=PAIR, is_open=True, is_short=False, strategy='net', open_date='2026-12-14T00:00:00',
               exchange='binance', leverage=2)
    row.update(over)
    return row


def entry(**over):
    row = dict(id=3, order_id='101', ft_trade_id=7, ft_pair=PAIR, ft_order_side='buy', amount=0.007)
    row.update(over)
    return row


class HeldTargetAddTrade(unittest.TestCase):

    def setUp(self):
        self.account = LiveAccountRoot.__new__(LiveAccountRoot)
        self.trades = [open_trade()]
        self.orders = [entry()]
        self.venue = {'quantities': {PAIR: '0.007'}}
        self.checked = {'expected_quantities': {PAIR: '0.007'}}
        self.body = {'pair': PAIR, 'strategy_id': 'net'}
        self.target = {'trade_id': 7, 'side': 'buy'}

    def held(self):
        return self.account._held_target_add_trade({'trades': self.trades, 'orders': self.orders}, self.venue,
                                                   self.checked, self.body, self.target)

    def test_long_trade_with_held_and_expected_quantity_is_found(self):
        self.orders.insert(0, entry(id=9, order_id='909'))
        trade, birth, identity, held = self.held()
        self.assertEqual((trade['id'], birth['order_id'], held), (7, '101', Decimal('0.007')))
        self.assertEqual(identity, native_target_trade_identity(trade, birth))

    def test_short_trade_uses_sell_side_and_negative_quantities(self):
        self.trades = [open_trade(is_short=True)]
        self.orders = [entry(ft_order_side='sell'), entry(id=1, order_id='100')]
        self.venue['quantities'][PAIR] = '-0.007'
        self.checked['expected_quantities'][PAIR] = '-0.007'
        self.target['side'] = 'sell'
        self.assertEqual(self.held()[1]['order_id'], '101')

    def broken(self, name, change):
        with self.subTest(name):
            self.setUp()
            change()
            self.assertIsNone(self.held())

    def test_the_trade_must_be_the_single_open_target_trade_of_this_strategy(self):
        self.broken('no open trade', lambda: self.trades[0].update(is_open=False))
        self.broken('closed trade of another pair only', lambda: self.trades.__setitem__(
            0, open_trade(is_open=False, pair='SOL/USDT:USDT')))
        self.broken('open trade of another pair only', lambda: self.trades[0].update(pair='SOL/USDT:USDT'))
        self.broken('two open trades', lambda: self.trades.append(open_trade(id=8)))
        self.broken('target trade id text', lambda: self.target.update(trade_id='7'))
        self.broken('target trade id other', lambda: self.target.update(trade_id=8))
        self.broken('other strategy', lambda: self.body.update(strategy_id='other'))
        with self.subTest('a closed trade beside it does not matter'):
            self.setUp()
            self.trades.append(open_trade(id=8, is_open=False))
            self.assertIsNotNone(self.held())

    def test_position_must_be_held_and_expected_on_the_trade_side(self):
        self.broken('nothing held', lambda: self.venue['quantities'].pop(PAIR))
        self.broken('held zero', lambda: self.venue['quantities'].update({PAIR: '0'}))
        self.broken('held opposite', lambda: self.venue['quantities'].update({PAIR: '-0.007'}))
        self.broken('nothing expected', lambda: self.checked['expected_quantities'].pop(PAIR))
        self.broken('expected zero', lambda: self.checked['expected_quantities'].update({PAIR: '0'}))
        self.broken('expected opposite', lambda: self.checked['expected_quantities'].update({PAIR: '-0.007'}))
        self.broken('target side opposite', lambda: self.target.update(side='sell'))

    def test_birth_must_be_this_trade_entry_on_its_side(self):
        self.broken('no orders', lambda: self.orders.clear())
        self.broken('other trade only', lambda: self.orders.__setitem__(0, entry(ft_trade_id=8)))
        self.broken('exit side only', lambda: self.orders.__setitem__(0, entry(ft_order_side='sell')))


class TerminalTargetAdd(unittest.TestCase):

    def setUp(self):
        target = {'action': 'ADD', 'side': 'buy', 'client_order_id': CLIENT, 'trade_id': 7}
        self.body = {'intent_id': 'i-2', 'pair': PAIR, 'client_order_id': CLIENT, 'run_id': 'run-1',
                     'package_sha256': 'a' * 64, 'strategy_id': 'net',
                     'position_plan': {'live_target_order': target}}
        self.local = {'order_id': 102, 'phase': 'ORDER_RETURNED', 'body': self.body}
        self.native = ('ORDINARY_BOUND', '102')
        self.order = {'orderId': 102, 'symbol': SYMBOL, 'clientOrderId': CLIENT, 'side': 'BUY',
                      'reduceOnly': False, 'status': 'CANCELED', 'executedQty': '0', 'origQty': '0.002'}
        trades = [open_trade()]
        orders = [entry()]
        self.snapshot = {'trades': trades, 'orders': orders,
                         'snapshot_sha256': sha256(_json({'trades': trades, 'orders': orders}))}
        self.source = {'reconciliation': {'reconciled': True, 'expected_quantities': {PAIR: '0.007'}},
                       'source_sha256': SOURCE_SHA, 'observed_at': OBSERVED}
        self.control = {'reconciliation': 'PASS', 'live_venue': self.source,
                        'snapshot_sha256': self.snapshot['snapshot_sha256']}
        self.identity = native_target_trade_identity(trades[0], orders[0])
        self.birth_proof = {'state': 'ADOPTED', 'seed': {'live_target_order': {'action': 'OPEN'}}}
        self.leg = {'state': 'ADOPTED', 'request': self.body, 'seed': {'target_trade': self.identity},
                    'returned': {'status': 'canceled', 'filled': 0}}

        @contextmanager
        def tx():
            yield SimpleNamespace()

        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'mode': 'LIVE'}
        account.gate = SimpleNamespace(scope='scope-a', tx=tx)
        account.uid = 65532
        account.owner = 0
        account.reconciled = True
        account.venue_source_sha256 = SOURCE_SHA
        account.venue = {'observed_at': OBSERVED, 'open_orders': [], 'quantities': {PAIR: '0.007'}}
        account.venue_orders = {(PAIR, '102'): {'order': self.order, 'complete': True, 'fills': []}}
        account.clock = lambda: NOW
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        account.consumer = SimpleNamespace(directory=work.name)
        account._target_entry_leg = Mock(side_effect=self.entry_leg)
        self.account = account
        for target_name, value in (('read_fixed_bytes', Mock(side_effect=lambda *a: self.raw)),
                                   ('atomic_bytes', Mock()), ('connect_ro', None)):
            if target_name == 'connect_ro':
                started = patch('executor.account_native_root.connect_ro',
                                side_effect=lambda path, uid: SimpleNamespace(execute=Mock(), close=Mock()))
            else:
                started = patch.object(L, target_name, value)
            started.start()
            self.addCleanup(started.stop)
        self.raw = RAW_SOURCE

    def entry_leg(self, item, trade, oid, quantity, root, worker):
        return self.birth_proof if oid == '101' else self.leg

    def item(self):
        return {'snapshot': self.snapshot, 'control': self.control, 'state_path': Path('/state')}

    def run_add(self):
        return self.account.terminal_target_add(self.item(), self.local, self.native)

    def test_zero_fill_add_is_recorded_against_the_held_trade(self):
        got = self.run_add()
        self.assertEqual((got['source'], got['order_id'], got['trade_id'], got['held_quantity'],
                          got['terminal_status'], got['source_sha256'], got['worker_wire_sha256']),
                         ('ORIGINAL_LIVE_ZERO_FILL_ADD', 'ETHUSDT:102', 7, '0.007', 'CANCELED', SOURCE_SHA,
                          digest(self.leg)))
        calls = [c.args[2:4] for c in self.account._target_entry_leg.call_args_list]
        self.assertEqual(calls, [('101', Decimal('0.007')), ('102', Decimal('0.002'))])

    def broken(self, name, change):
        with self.subTest(name):
            self.setUp()
            change()
            self.assertIsNone(self.run_add())

    def test_local_row_must_be_a_returned_ordinary_bound_order(self):
        self.broken('no order id', lambda: self.local.update(order_id=None))
        self.broken('not returned', lambda: self.local.update(phase='REQUESTED'))
        self.broken('native unbound', lambda: setattr(self, 'native', ('REQUESTED', '102')))
        self.broken('native other order', lambda: setattr(self, 'native', ('ORDINARY_BOUND', '103')))

    def test_venue_order_must_be_this_unfilled_add(self):
        self.broken('venue order unknown', lambda: self.account.venue_orders.clear())
        self.broken('venue view incomplete', lambda: self.account.venue_orders[(PAIR, '102')].update(complete=False))
        self.broken('venue executed', lambda: self.order.update(executedQty='0.001'))
        self.broken('venue fills', lambda: self.account.venue_orders[(PAIR, '102')].update(fills=[{'qty': '0'}]))
        self.broken('venue order id', lambda: self.order.update(orderId=103))
        self.broken('venue symbol', lambda: self.order.update(symbol='SOLUSDT'))
        self.broken('venue client', lambda: self.order.update(clientOrderId='qf-other'))
        self.broken('venue side', lambda: self.order.update(side='SELL'))
        self.broken('venue reduce only', lambda: self.order.update(reduceOnly=True))
        self.broken('venue still open', lambda: self.order.update(status='NEW'))

    def test_live_source_and_snapshot_must_be_current_and_whole(self):
        self.broken('not reconciled', lambda: setattr(self.account, 'reconciled', False))
        self.broken('control not pass', lambda: self.control.update(reconciliation='FAIL'))
        self.broken('source not reconciled', lambda: self.source['reconciliation'].update(reconciled=False))
        self.broken('source sha', lambda: setattr(self.account, 'venue_source_sha256', 'b' * 64))
        self.broken('source time differs from venue', lambda: self.account.venue.update(
            observed_at='2026-12-15T06:00:01Z'))
        self.broken('source too old', lambda: setattr(self.account, 'clock', lambda: NOW + timedelta(seconds=11)))
        self.broken('source in the future', lambda: setattr(self.account, 'clock',
                                                            lambda: NOW - timedelta(seconds=11)))
        self.broken('control snapshot', lambda: self.control.update(snapshot_sha256='c' * 64))
        self.broken('snapshot digest', lambda: (self.snapshot['orders'].append(entry(id=4, order_id='104',
                                                                                     ft_trade_id=9)),
                                                self.control.update(snapshot_sha256=self.snapshot['snapshot_sha256'])))
        for name, age in (('exactly 20 seconds old', 10), ('observed this instant', -10)):
            with self.subTest(name + ' is fine'):
                self.setUp()
                self.account.clock = lambda age=age: NOW + timedelta(seconds=age)
                self.assertIsNotNone(self.run_add())

    def test_add_must_not_be_known_locally_or_open_on_the_venue(self):
        self.broken('local order row', lambda: self.snapshot['orders'].append(
            entry(id=5, order_id='102', ft_trade_id=9, ft_order_side='sell')))
        self.broken('venue open by id', lambda: self.account.venue['open_orders'].append(
            {'symbol': SYMBOL, 'orderId': 102}))
        self.broken('venue open by client', lambda: self.account.venue['open_orders'].append(
            {'symbol': SYMBOL, 'orderId': 999, 'clientOrderId': CLIENT}))

        def keep_digest():
            self.snapshot['snapshot_sha256'] = sha256(_json({'trades': self.snapshot['trades'],
                                                             'orders': self.snapshot['orders']}))
            self.control['snapshot_sha256'] = self.snapshot['snapshot_sha256']

        for name, extra in (('local row of another pair', lambda: self.snapshot['orders'].append(
                                entry(id=5, order_id='102', ft_pair='SOL/USDT:USDT', ft_trade_id=9))),
                            ('local row of another order', lambda: self.snapshot['orders'].append(
                                entry(id=5, order_id='105', ft_trade_id=9))),
                            ('venue open on another symbol', lambda: self.account.venue['open_orders'].append(
                                {'symbol': 'SOLUSDT', 'orderId': 102, 'clientOrderId': CLIENT})),
                            ('venue open other order', lambda: self.account.venue['open_orders'].append(
                                {'symbol': SYMBOL, 'orderId': 999, 'clientOrderId': 'qf-other'}))):
            with self.subTest(name + ' is fine'):
                self.setUp()
                extra()
                keep_digest()
                self.assertIsNotNone(self.run_add())

    def test_legs_must_prove_the_original_open_and_this_zero_fill_add(self):
        self.broken('no held trade', lambda: self.account.venue['quantities'].pop(PAIR))
        self.broken('leg contract error', lambda: setattr(self.account._target_entry_leg, 'side_effect',
                                                          ContractError('leg')))
        self.broken('birth is add', lambda: self.birth_proof['seed']['live_target_order'].update(action='ADD'))
        self.broken('birth not adopted', lambda: self.birth_proof.update(state='PENDING'))
        self.broken('leg request differs', lambda: self.leg.update(request=dict(self.body, intent_id='i-3')))
        self.broken('leg not adopted', lambda: self.leg.update(state='PENDING'))
        self.broken('leg other trade', lambda: self.leg['seed'].update(target_trade=dict(self.identity, id=8)))
        self.broken('leg returned filled', lambda: self.leg['returned'].update(status='filled'))
        self.broken('leg returned no fill count', lambda: self.leg['returned'].pop('filled'))
        self.broken('leg returned partly filled', lambda: self.leg['returned'].update(filled='0.001'))
        for status in ('expired', 'rejected'):
            with self.subTest(f'{status} is fine'):
                self.setUp()
                self.leg['returned']['status'] = status
                self.assertIsNotNone(self.run_add())

    def test_live_source_file_must_still_be_the_reconciled_one(self):
        self.broken('latest source changed', lambda: setattr(self, 'raw', b'{"venue":"other"}'))


if __name__ == '__main__':
    unittest.main()
