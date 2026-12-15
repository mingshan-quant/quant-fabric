"""A no-order proof for a held net-target ADD is accepted only when every part binds.

LiveAccountRoot._held_add_no_order_attachment turns a worker's "no venue order"
proof for a target ADD into an attachment that keeps the held position.  It
must return None unless the intent, the signed wire, the wire seed, the worker
proof, the venue view, the native snapshot, the held trade, the gate row and
the original OPEN leg all agree.  Existing tests drive the accepted path; here
each condition is broken on its own while everything else stays valid.
"""
import copy
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import digest  # noqa: E402
from executor.freqtrade_consumer import _json  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

CLIENT = 'qf-add'
PAIR = 'ETH/USDT:USDT'
RUN = 'run-1'
PACKAGE = 'a' * 64
SIGNAL = '2026-12-15T00:00:00Z'
SENT = 1_765_000_000_000
IDENTITY = {'entry_order_id': '101', 'trade_id': 7}


def fixture():
    target = {'action': 'ADD', 'client_order_id': CLIENT, 'reduce_only': False, 'pair': PAIR,
              'signal_at': SIGNAL, 'side': 'buy', 'order_type': 'LIMIT', 'limit_price': '2000',
              'amount': '0.002', 'trade_id': 7}
    intent = {'intent_id': 'i-1', 'pair': PAIR, 'run_id': RUN, 'package_sha256': PACKAGE,
              'client_order_id': CLIENT, 'signal_at': SIGNAL, 'strategy_id': 'net',
              'position_plan': {'live_target_order': copy.deepcopy(target)}}
    wire = {'run_id': RUN, 'symbol': PAIR, 'side': 'buy', 'type': 'LIMIT', 'price': '2000', 'amount': '0.002',
            'params': {'newClientOrderId': CLIENT, 'timestamp': SENT, 'recvWindow': 5000}}
    seed = {'live_target_order': copy.deepcopy(target), 'kind': 'ENTRY', 'pair': PAIR, 'signal_at': SIGNAL,
            'trade_id': 7, 'target_trade': dict(IDENTITY)}
    proof = {'terminal': True, 'request_timestamp': SENT, 'recvWindow': 5000}
    trades, orders = [{'id': 7, 'pair': PAIR, 'is_open': True}], [{'id': 1, 'order_id': '101'}]
    snapshot = {'trades': trades, 'orders': orders,
                'snapshot_sha256': sha256(_json({'trades': trades, 'orders': orders}))}
    return dict(target=target, intent=intent, wire=wire, seed=seed, proof=proof, snapshot=snapshot,
                venue={'open_orders': []})


def adopted(action='OPEN'):
    return {'state': 'ADOPTED', 'seed': {'live_target_order': {'action': action}}}


class HeldAddNoOrderBinding(unittest.TestCase):

    def setUp(self):
        self.case = fixture()
        self.row = {'state': 'SUBMITTING', 'order_id': None, 'body': copy.deepcopy(self.case['intent'])}
        self.root_db = sqlite3.connect(':memory:')
        self.addCleanup(self.root_db.close)

        @contextmanager
        def tx():
            yield self.root_db

        self.gate = SimpleNamespace(tx=tx, _row=Mock(side_effect=lambda root, intent_id: self.row))
        self.account = LiveAccountRoot.__new__(LiveAccountRoot)
        self.account.record = {'account_gate_scope': {'entry_mode': 'STRATEGY'}, 'run_id': RUN,
                               'package_sha256': PACKAGE}
        self.account.venue_orders = {}
        self.account.gate = self.gate
        self.account.uid = 65532
        self.held = ({'id': 7}, {'amount': 0.007}, dict(IDENTITY), Decimal('0.007'))
        self.account._held_target_add_trade = Mock(side_effect=lambda *a: self.held)
        self.account._target_entry_leg = Mock(return_value=adopted())
        opened = patch('executor.account_native_root.connect_ro',
                       side_effect=lambda path, uid: sqlite3.connect(':memory:'))
        self.connect = opened.start()
        self.addCleanup(opened.stop)

    def attach(self):
        c = self.case
        return self.account._held_add_no_order_attachment(
            c['snapshot'], c['venue'], {'reconciled': True}, '/worker.sqlite', CLIENT,
            c['intent'], c['wire'], c['seed'], c['proof'])

    def test_fully_bound_proof_attaches_the_held_trade(self):
        got = self.attach()
        c = self.case
        self.assertEqual(got, {
            'trade_id': 7, 'held_quantity': '0.007', 'native_snapshot_sha256': c['snapshot']['snapshot_sha256'],
            'worker_wire_sha256': digest({'intent': c['intent'], 'wire': c['wire'], 'seed': c['seed'],
                                          'no_order': c['proof']})})
        kwargs = self.account._target_entry_leg.call_args.kwargs
        self.assertEqual((kwargs['oid'], kwargs['quantity'], kwargs['item']), ('101', Decimal('0.007'),
                                                                               {'record': self.account.record}))
        self.connect.assert_called_once_with('/worker.sqlite', 65532)

    def broken(self, name, change, *, sync_row=True):
        with self.subTest(name):
            self.setUp()
            change(self.case)
            if sync_row and self.row is not None:
                # The gate row mirrors the intent, so a broken intent is caught where it breaks.
                self.row['body'] = copy.deepcopy(self.case['intent'])
            self.assertIsNone(self.attach())

    def test_target_and_seed_must_be_the_same_strategy_add(self):
        def set_target(key, value):
            def change(c):
                c['intent']['position_plan']['live_target_order'][key] = value
                c['seed']['live_target_order'][key] = value
            return change
        self.broken('target is OPEN', set_target('action', 'OPEN'))
        self.broken('seed target differs', lambda c: c['seed']['live_target_order'].update(amount='0.003'))
        self.broken('seed is not an entry', lambda c: c['seed'].update(kind='EXIT'))
        self.broken('no target in plan', lambda c: c['intent'].update(position_plan=None))
        self.broken('target may reduce', set_target('reduce_only', True))
        self.broken('target reduce flag missing', set_target('reduce_only', None))
        self.broken('target client id', set_target('client_order_id', 'qf-other'))
        self.broken('target pair', set_target('pair', 'SOL/USDT:USDT'))
        self.broken('target signal time', set_target('signal_at', '2026-12-15T01:00:00Z'))
        self.broken('target side', set_target('side', 'sell'))
        self.broken('target order type', set_target('order_type', 'MARKET'))
        self.broken('target price', set_target('limit_price', '2001'))
        self.broken('target amount', set_target('amount', '0.003'))

    def test_account_must_be_in_strategy_entry_mode(self):
        for mode in ('NET_TARGET', None):
            self.broken(f'entry mode {mode}',
                        lambda c, m=mode: self.account.record['account_gate_scope'].update(entry_mode=m))
        self.broken('no gate scope', lambda c: self.account.record.pop('account_gate_scope'))

    def test_intent_must_belong_to_this_writer_and_client(self):
        self.broken('wire run', lambda c: c['wire'].update(run_id='run-2'))
        self.broken('intent run not this record', lambda c: (c['intent'].update(run_id='run-2'),
                                                              c['wire'].update(run_id='run-2')))
        self.broken('intent package', lambda c: c['intent'].update(package_sha256='b' * 64))
        self.broken('intent client id', lambda c: c['intent'].update(client_order_id='qf-other'))
        self.broken('intent signal time', lambda c: c['intent'].update(signal_at='2026-12-15T01:00:00Z'))
        self.broken('seed signal time', lambda c: c['seed'].update(signal_at='2026-12-15T01:00:00Z'))
        self.broken('seed pair', lambda c: c['seed'].update(pair='SOL/USDT:USDT'))

    def test_signed_wire_must_match_the_target(self):
        self.broken('wire client id', lambda c: c['wire']['params'].update(newClientOrderId='qf-other'))
        self.broken('wire reduce only', lambda c: c['wire']['params'].update(reduceOnly=True))
        self.broken('wire reduce only text', lambda c: c['wire']['params'].update(reduceOnly='false'))
        self.broken('wire symbol', lambda c: c['wire'].update(symbol='SOL/USDT:USDT'))
        self.broken('wire side', lambda c: c['wire'].update(side='sell'))
        self.broken('wire type', lambda c: c['wire'].update(type='MARKET'))
        self.broken('wire price', lambda c: c['wire'].update(price='2001'))
        self.broken('wire amount', lambda c: c['wire'].update(amount='0.003'))
        for value in (None, False):
            with self.subTest(f'reduceOnly {value} is fine'):
                self.setUp()
                self.case['wire']['params']['reduceOnly'] = value
                self.assertIsNotNone(self.attach())

    def test_worker_proof_must_name_the_signed_request(self):
        self.broken('proof timestamp', lambda c: c['proof'].update(request_timestamp=SENT + 1))
        self.broken('proof window', lambda c: c['proof'].update(recvWindow=6000))

    def test_the_order_must_not_be_visible_anywhere_and_the_snapshot_must_be_whole(self):
        self.broken('open on venue', lambda c: c['venue']['open_orders'].append({'clientOrderId': CLIENT}))
        self.broken('known venue order', lambda c: self.account.venue_orders.update(
            x={'order': {'clientOrderId': CLIENT}}))
        self.broken('snapshot digest', lambda c: c['snapshot']['orders'].append({'id': 2}))
        with self.subTest('other clients on the venue do not matter'):
            self.setUp()
            self.case['venue']['open_orders'].append({'clientOrderId': 'qf-other'})
            self.account.venue_orders['x'] = {'order': {'clientOrderId': 'qf-other'}}
            self.assertIsNotNone(self.attach())

    def test_seed_must_name_the_held_trade(self):
        self.broken('no held trade', lambda c: setattr(self, 'held', None))
        self.broken('seed trade id text', lambda c: c['seed'].update(trade_id='7'))
        self.broken('seed trade id other', lambda c: c['seed'].update(trade_id=8))
        self.broken('seed identity other', lambda c: c['seed'].update(target_trade={'entry_order_id': '102',
                                                                                     'trade_id': 7}))

    def test_gate_row_must_still_be_the_unanswered_intent(self):
        self.broken('no row', lambda c: setattr(self, 'row', None), sync_row=False)
        self.broken('row filled', lambda c: self.row.update(state='FILLED'), sync_row=False)
        self.broken('row has order', lambda c: self.row.update(order_id='ETHUSDT:102'), sync_row=False)
        self.broken('row body differs', lambda c: self.row['body'].update(signal_at='2026-12-15T01:00:00Z'), sync_row=False)
        with self.subTest('UNKNOWN row is fine'):
            self.setUp()
            self.row['state'] = 'UNKNOWN'
            self.assertIsNotNone(self.attach())

    def test_original_leg_must_be_an_adopted_open(self):
        self.broken('not adopted', lambda c: setattr(self.account._target_entry_leg, 'return_value',
                                                     {'state': 'PENDING', 'seed': adopted()['seed']}))
        self.broken('adopted add', lambda c: setattr(self.account._target_entry_leg, 'return_value',
                                                     adopted('ADD')))
        self.broken('leg contract error', lambda c: setattr(self.account._target_entry_leg, 'side_effect',
                                                            ContractError('leg')))


if __name__ == '__main__':
    unittest.main()
