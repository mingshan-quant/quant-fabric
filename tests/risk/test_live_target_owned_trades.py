"""Which open trades the net-target planner may claim as its own original opens.

LiveAccountRoot._target_owned_trades decides, per open trade, whether the trade
was born from a net-target OPEN (claimed), is not a target trade (left alone),
or cannot be proven either way (the pair is marked uncertain).  The existing
integration test drives one claimed and one uncertain trade; these cases pin
each branch on its own with small in-memory tables.
"""
import json
import sqlite3
import sys
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.live_account_v1 import LiveAccountRoot  # noqa: E402

SCOPE = 'scope-a'
PAIR = 'ETH/USDT:USDT'
TARGET = {'action': 'OPEN', 'target_quantity': '0.01'}


def trade(**over):
    row = dict(id=7, pair=PAIR, is_open=True, is_short=False)
    row.update(over)
    return row


def order(**over):
    row = dict(id=1, order_id='101', ft_trade_id=7, ft_pair=PAIR, ft_order_side='buy', amount=0.01)
    row.update(over)
    return row


def adopted(action='OPEN'):
    return {'state': 'ADOPTED', 'seed': {'live_target_order': dict(TARGET, action=action)}}


class TargetOwnedTrades(unittest.TestCase):

    def setUp(self):
        self.root = sqlite3.connect(':memory:')
        self.root.execute('CREATE TABLE account_gate_intents(scope TEXT,order_id TEXT,body TEXT NOT NULL)')
        self.worker = sqlite3.connect(':memory:')
        self.worker.execute('CREATE TABLE account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,'
                            'order_id TEXT)')
        self.worker.execute('CREATE TABLE live_wire_v1(client_id TEXT PRIMARY KEY,seed TEXT NOT NULL)')
        self.planner = LiveAccountRoot.__new__(LiveAccountRoot)
        self.planner.gate = SimpleNamespace(scope=SCOPE)
        self.planner.record = {'mode': 'LIVE'}
        self.planner._target_entry_leg = Mock(return_value=adopted())

    def tearDown(self):
        self.root.close()
        self.worker.close()

    def request(self, client, order_id='101', *, pair=PAIR, plan=None, seed=None, raw=None):
        body = raw if raw is not None else json.dumps({'pair': pair, 'position_plan': plan})
        self.worker.execute('INSERT INTO account_native_requests VALUES(?,?,?)', (client, body, order_id))
        if seed is not None:
            self.worker.execute('INSERT INTO live_wire_v1 VALUES(?,?)', (client, json.dumps(seed)))

    def retained(self, order_id='ETHUSDT:101', *, scope=SCOPE, plan=None):
        plan = {'live_target_order': TARGET} if plan is None else plan
        self.root.execute('INSERT INTO account_gate_intents VALUES(?,?,?)',
                          (scope, order_id, json.dumps({'position_plan': plan})))

    def owned(self, trades, orders):
        return self.planner._target_owned_trades({'trades': trades, 'orders': orders}, self.root, self.worker)

    def test_closed_trade_is_never_claimed_or_doubted(self):
        self.request('qf-open', plan={'live_target_order': TARGET})
        self.assertEqual(self.owned([trade(is_open=False)], [order()]), (set(), set()))
        self.assertEqual(self.owned([trade(is_open=False)], []), (set(), set()))
        self.planner._target_entry_leg.assert_not_called()

    def test_trade_without_its_own_entry_order_is_uncertain(self):
        self.request('qf-open', plan={'live_target_order': TARGET})
        cases = {
            'no orders': [],
            'other trade, same pair and side': [order(ft_trade_id=8)],
            'same trade, other pair': [order(ft_pair='SOL/USDT:USDT')],
            'same trade, opposite side': [order(ft_order_side='sell')],
            'only one field matches': [order(ft_pair='SOL/USDT:USDT', ft_order_side='sell'),
                                       order(id=2, ft_trade_id=8, ft_pair='SOL/USDT:USDT')],
        }
        for name, orders in cases.items():
            with self.subTest(name):
                self.assertEqual(self.owned([trade()], orders), (set(), {PAIR}))
        self.planner._target_entry_leg.assert_not_called()

    def test_short_trade_takes_its_sell_entry(self):
        self.request('qf-open', plan={'live_target_order': TARGET})
        self.assertEqual(self.owned([trade(is_short=True)], [order(ft_order_side='sell')]), ({7}, set()))
        self.assertEqual(self.owned([trade(is_short=True)], [order()]), (set(), {PAIR}))

    def test_birth_order_is_the_lowest_row_id(self):
        self.request('qf-open', '101', plan={'live_target_order': TARGET})
        orders = [order(id=9, order_id='909'), order(id=3, order_id='101', amount=0.004)]
        self.assertEqual(self.owned([trade()], orders), ({7}, set()))
        record_arg, trade_arg, order_id, amount, root, worker = self.planner._target_entry_leg.call_args.args
        self.assertEqual((record_arg, trade_arg['id'], order_id, amount), ({'record': {'mode': 'LIVE'}}, 7,
                                                                            '101', Decimal('0.004')))
        self.assertIs(root, self.root)
        self.assertIs(worker, self.worker)

    def test_no_native_request_is_ignored_unless_a_target_intent_was_retained(self):
        self.assertEqual(self.owned([trade()], [order()]), (set(), set()))
        self.retained()
        self.assertEqual(self.owned([trade()], [order()]), (set(), {PAIR}))

    def test_retained_intent_must_match_scope_order_and_be_a_target_object(self):
        self.request('qf-open')
        self.retained(scope='scope-b')
        self.retained('ETHUSDT:102')
        self.retained('101')
        self.retained('ETHUSDT:101', plan={'live_target_order': 'OPEN'})
        self.assertEqual(self.owned([trade()], [order()]), (set(), set()))
        self.planner._target_entry_leg.assert_not_called()
        self.retained()
        self.assertEqual(self.owned([trade()], [order()]), ({7}, set()))

    def test_native_request_must_name_the_same_pair(self):
        self.request('qf-open', pair='SOL/USDT:USDT', plan={'live_target_order': TARGET})
        self.assertEqual(self.owned([trade()], [order()]), (set(), set()))

    def test_each_target_marker_alone_is_enough_to_check_the_birth(self):
        cases = {
            'retained intent': dict(retain=True),
            'request plan': dict(plan={'live_target_order': TARGET}),
            'wire seed': dict(seed={'live_target_order': TARGET}),
        }
        for name, case in cases.items():
            with self.subTest(name):
                self.setUp()
                if case.get('retain'):
                    self.retained()
                self.request('qf-open', plan=case.get('plan'), seed=case.get('seed'))
                self.assertEqual(self.owned([trade()], [order()]), ({7}, set()))
                self.planner._target_entry_leg.assert_called_once()

    def test_trade_with_no_target_marker_is_left_alone(self):
        cases = {
            'no plan, no seed': dict(),
            'plan without target': dict(plan={'kind': 'regular'}),
            'seed without target': dict(seed={'kind': 'regular'}),
            'null target everywhere': dict(plan={'live_target_order': None}, seed={'live_target_order': None}),
        }
        for name, case in cases.items():
            with self.subTest(name):
                self.setUp()
                self.request('qf-open', **case)
                self.assertEqual(self.owned([trade()], [order()]), (set(), set()))
                self.planner._target_entry_leg.assert_not_called()

    def test_two_native_requests_for_one_birth_order_are_uncertain(self):
        self.request('qf-a', plan={'live_target_order': TARGET})
        self.request('qf-b', plan={'live_target_order': TARGET})
        self.assertEqual(self.owned([trade()], [order()]), (set(), {PAIR}))
        self.planner._target_entry_leg.assert_not_called()

    def test_two_requests_are_uncertain_even_when_the_first_is_not_a_target(self):
        self.request('qf-a')
        self.request('qf-b')
        self.assertEqual(self.owned([trade()], [order()]), (set(), {PAIR}))

    def test_birth_must_prove_an_adopted_open(self):
        self.request('qf-open', plan={'live_target_order': TARGET})
        cases = {
            'not adopted': {'state': 'PENDING', 'seed': {'live_target_order': TARGET}},
            'adopted add': adopted('ADD'),
            'adopted reduce': adopted('REDUCE'),
            'no seed': {'state': 'ADOPTED'},
        }
        for name, proof in cases.items():
            with self.subTest(name):
                self.planner._target_entry_leg.return_value = proof
                self.assertEqual(self.owned([trade()], [order()]), (set(), {PAIR}))
        self.planner._target_entry_leg.return_value = adopted()
        self.assertEqual(self.owned([trade()], [order()]), ({7}, set()))

    def test_unreadable_wire_seed_is_uncertain(self):
        self.request('qf-open')
        self.worker.execute("INSERT INTO live_wire_v1 VALUES('qf-open','{not json')")
        self.assertEqual(self.owned([trade()], [order()]), (set(), {PAIR}))
        self.planner._target_entry_leg.assert_not_called()

    def test_failed_entry_leg_proof_marks_only_that_pair(self):
        self.request('qf-open', plan={'live_target_order': TARGET})
        self.request('qf-sol', '202', pair='SOL/USDT:USDT', plan={'live_target_order': TARGET})
        sol = 'SOL/USDT:USDT'
        trades = [trade(), trade(id=8, pair=sol)]
        orders = [order(), order(id=2, order_id='202', ft_trade_id=8, ft_pair=sol)]
        self.planner._target_entry_leg.side_effect = [adopted(), KeyError('seed')]
        self.assertEqual(self.owned(trades, orders), ({7}, {sol}))


if __name__ == '__main__':
    unittest.main()
