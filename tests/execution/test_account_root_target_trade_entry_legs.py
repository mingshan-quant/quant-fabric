"""Native account Root join of a native target trade's entry legs, with stand-ins for the Root transaction, the
worker database, the trade identity and the per-leg proof: which leg is the birth, the side and pair binding, that
every add leg names the same target trade, and that each leg maps to its own worker client.  No account, venue,
order, credential or real database is touched."""
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest import mock
import unittest

from executor import account_native_root as A
from executor.account_gate_v1 import GateError
from producer.contract_v1 import ContractError

IDENTITY = {'id': 7, 'pair': 'BTC/USDT', 'marker': 'identity'}
ERROR = '^account_original_target_entry_leg_binding$'


class Worker:
    def __init__(self, log):
        self.log = log

    def execute(self, sql):
        self.log.append(('worker', sql))

    def close(self):
        self.log.append(('close',))


class Gate:
    def __init__(self, log):
        self.log = log

    @contextmanager
    def tx(self):
        self.log.append(('tx',))
        try:
            yield 'ROOT'
        finally:
            self.log.append(('tx-end',))


def entry(order_id, ident, side='buy', pair='BTC/USDT', amount='0.5'):
    return {'order_id': order_id, 'id': ident, 'ft_order_side': side, 'ft_pair': pair, 'amount': amount}


def trade(short=False):
    return {'id': 7, 'pair': 'BTC/USDT', 'is_short': short}


def proof(action, client, target=None):
    seed = {'live_target_order': {'action': action}}
    if target is not None:
        seed['target_trade'] = target
    return {'seed': seed, 'client': client}


class EntryLegs(unittest.TestCase):
    def run_legs(self, entries, proofs, short=False):
        log = []
        r = A.NativeAccountRoot.__new__(A.NativeAccountRoot)
        r.uid = 1234
        r.gate = Gate(log)

        def leg(item, value, oid, quantity, root, worker):
            log.append(('leg', item, value, oid, quantity, root, worker))
            found = proofs[oid]
            return found.pop(0) if type(found) is list else found

        def identify(value, birth):
            log.append(('identity', value, birth))
            return IDENTITY

        def connect(path, owner):
            log.append(('connect', path, owner))
            return self.worker

        self.worker = Worker(log)
        r._target_entry_leg = leg
        item = {'state_path': Path('/srv/state'), 'name': 'item'}
        value = trade(short)
        with mock.patch.object(A, 'native_target_trade_identity', identify), mock.patch.object(A, 'connect_ro', connect):
            try:
                return r._target_trade_entry_legs(item, value, entries), log
            finally:
                self.log, self.item, self.trade = log, item, value

    def refused(self, entries, proofs, short=False):
        with self.assertRaisesRegex(ContractError, ERROR):
            self.run_legs(entries, proofs, short)
        self.assertEqual(self.log[-2:], [('close',), ('tx-end',)])

    def test_birth_and_add_legs_are_joined_to_their_clients(self):
        birth, add = entry(101, 1), entry(102, 2, amount='0.25')
        legs, log = self.run_legs([birth, add], {'101': proof('OPEN', 'c1'),
                                                  '102': proof('ADD', 'c2', IDENTITY)})
        self.assertEqual(legs, {'101': 'c1', '102': 'c2'})
        self.assertEqual(log, [
            ('identity', self.trade, birth), ('tx',),
            ('connect', Path('/srv/state/entry_attempts.sqlite3'), 1234), ('worker', 'BEGIN'),
            ('leg', self.item, self.trade, '101', Decimal('0.5'), 'ROOT', self.worker),
            ('leg', self.item, self.trade, '102', Decimal('0.25'), 'ROOT', self.worker),
            ('close',), ('tx-end',)])
        self.assertIs(type(log[4][4]), Decimal)

    def test_single_birth_leg(self):
        legs, _ = self.run_legs([entry('9', 3)], {'9': proof('OPEN', 'c9')})
        self.assertEqual(legs, {'9': 'c9'})

    def test_birth_is_the_lowest_native_id_whatever_the_order(self):
        add, birth = entry(102, 5), entry(101, 4)
        legs, log = self.run_legs([add, birth], {'101': proof('OPEN', 'c1'), '102': proof('ADD', 'c2', IDENTITY)})
        self.assertEqual(legs, {'102': 'c2', '101': 'c1'})
        self.assertIs(log[0][2], birth)
        self.refused([add, birth], {'101': proof('ADD', 'c1', IDENTITY), '102': proof('OPEN', 'c2')})

    def test_short_trades_use_sell_legs(self):
        for short in (True, 1):
            with self.subTest(is_short=short):
                legs, _ = self.run_legs([entry(1, 1, side='sell')], {'1': proof('OPEN', 'c')}, short=short)
                self.assertEqual(legs, {'1': 'c'})
        self.refused([entry(1, 1, side='buy')], {'1': proof('OPEN', 'c')}, short=True)
        for short in (False, 0):
            self.refused([entry(1, 1, side='sell')], {'1': proof('OPEN', 'c')}, short=short)

    def test_leg_pair_must_be_the_trade_pair(self):
        self.refused([entry(1, 1), entry(2, 2, pair='ETH/USDT')],
                     {'1': proof('OPEN', 'c1'), '2': proof('ADD', 'c2', IDENTITY)})

    def test_order_ids_are_unique_as_text(self):
        self.refused([entry(1, 1), entry('1', 2)], {'1': [proof('OPEN', 'c1'), proof('ADD', 'c2', IDENTITY)]})
        self.assertEqual([event[3] for event in self.log if event[0] == 'leg'], ['1'])

    def test_birth_follows_the_native_id_not_the_order_id(self):
        birth, add = entry(200, 1), entry(100, 2)
        legs, log = self.run_legs([add, birth], {'200': proof('OPEN', 'c1'), '100': proof('ADD', 'c2', IDENTITY)})
        self.assertEqual(legs, {'100': 'c2', '200': 'c1'})
        self.assertIs(log[0][2], birth)

    def test_any_action_other_than_open_is_an_add(self):
        legs, _ = self.run_legs([entry(1, 1), entry(2, 2)],
                                {'1': proof('OPEN', 'c1'), '2': proof('INCREASE', 'c2', IDENTITY)})
        self.assertEqual(legs, {'1': 'c1', '2': 'c2'})

    def test_birth_leg_must_open_and_adds_must_not(self):
        self.refused([entry(1, 1)], {'1': proof('ADD', 'c1', IDENTITY)})
        self.refused([entry(1, 1), entry(2, 2)], {'1': proof('OPEN', 'c1'), '2': proof('OPEN', 'c2')})

    def test_add_leg_must_name_the_same_target_trade(self):
        for target in (None, dict(IDENTITY, id=8), {}):
            with self.subTest(target=target):
                self.refused([entry(1, 1), entry(2, 2)], {'1': proof('OPEN', 'c1'), '2': proof('ADD', 'c2', target)})

    def test_birth_leg_target_trade_is_not_needed(self):
        legs, _ = self.run_legs([entry(1, 1), entry(2, 2)],
                                {'1': proof('OPEN', 'c1', {'other': 1}), '2': proof('ADD', 'c2', IDENTITY)})
        self.assertEqual(legs, {'1': 'c1', '2': 'c2'})

    def test_each_leg_has_its_own_client(self):
        self.refused([entry(1, 1), entry(2, 2)], {'1': proof('OPEN', 'c'), '2': proof('ADD', 'c', IDENTITY)})

    def test_bad_amount_and_empty_legs_raise(self):
        with self.assertRaisesRegex(GateError, '^finite_decimal_required$'):
            self.run_legs([entry(1, 1, amount='nan')], {'1': proof('OPEN', 'c')})
        self.assertEqual(self.log[-2:], [('close',), ('tx-end',)])
        with self.assertRaises(ValueError):
            self.run_legs([], {})
        self.assertEqual(self.log, [])


if __name__ == '__main__':
    unittest.main()
