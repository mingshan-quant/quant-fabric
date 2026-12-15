"""Binding tests for LiveAccountRoot.enabled and the venue order receipt (_order).

enabled() is true only for the exact signed live switch. _order reuses a
stored complete receipt with distinct fill ids, refuses a venue answer for
another order, and marks a receipt complete only when the order is
terminal, the fill page is not full, fill ids are distinct and the fill
quantity matches the executed quantity.
"""
import json
import sqlite3
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

PAIR = 'BTC/USDT:USDT'


class Enabled(unittest.TestCase):
    def enabled(self, value, *, manage_only=False):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.manage_only = manage_only
        root.owner = 0
        root.cfg = {'live_switch_file': '/switch', 'source_commit': 'abc'}

        def read_fixed(path, owner):
            if isinstance(value, Exception):
                raise value
            return value
        with patch.object(L, 'read_fixed', read_fixed):
            return root.enabled()

    def test_exact_switch_enables(self):
        self.assertIs(self.enabled({'schema_version': 1, 'enabled': True, 'source_commit': 'abc'}), True)

    def test_each_mismatch_alone_disables(self):
        good = {'schema_version': 1, 'enabled': True, 'source_commit': 'abc'}
        for name, over in (('schema', {'schema_version': 2}), ('enabled false', {'enabled': False}),
                           ('enabled truthy', {'enabled': 1}), ('commit', {'source_commit': 'def'})):
            with self.subTest(name):
                self.assertIs(self.enabled(dict(good, **over)), False)

    def test_manage_only_and_read_errors_disable(self):
        good = {'schema_version': 1, 'enabled': True, 'source_commit': 'abc'}
        self.assertIs(self.enabled(good, manage_only=True), False)
        for error in (OSError('x'), ValueError('x')):
            with self.subTest(type(error).__name__):
                self.assertIs(self.enabled(error), False)


class Reader:
    def __init__(self, order, fills):
        self.answers = {'/fapi/v1/order': order, '/fapi/v1/userTrades': fills}
        self.sources = [{'endpoint': 'earlier'}]
        self.calls = []

    def read(self, endpoint, params):
        self.calls.append((endpoint, params))
        self.sources.append({'endpoint': endpoint})
        return self.answers[endpoint]


def fill(i, qty='1', **over):
    return dict({'id': i, 'orderId': 7, 'symbol': 'BTCUSDT', 'qty': qty}, **over)


class OrderReceipt(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE live_venue_orders_v1(pair,order_id,body,PRIMARY KEY(pair,order_id))')

    def root(self):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)

        @contextmanager
        def connect():
            yield self.db
        root.consumer = SimpleNamespace(connect=connect)
        return root

    def order(self, status='FILLED', executed='2', **over):
        return dict({'orderId': 7, 'symbol': 'BTCUSDT', 'status': status, 'executedQty': executed}, **over)

    def receipt(self, order=None, fills=None):
        reader = Reader(self.order() if order is None else order, [fill(1), fill(2)] if fills is None else fills)
        value = self.root()._order(reader, {'ft_pair': PAIR, 'order_id': 7})
        return value, reader

    def stored(self):
        row = self.db.execute('SELECT body FROM live_venue_orders_v1 WHERE pair=? AND order_id=?', (PAIR, '7')).fetchone()
        return json.loads(row[0]) if row else None

    def test_complete_receipt_is_read_and_stored(self):
        value, reader = self.receipt()
        self.assertIs(value['complete'], True)
        self.assertEqual(reader.calls, [('/fapi/v1/order', {'symbol': 'BTCUSDT', 'orderId': '7'}),
                                        ('/fapi/v1/userTrades', {'symbol': 'BTCUSDT', 'orderId': '7', 'limit': 1000})])
        self.assertEqual(value['sources'], [{'endpoint': '/fapi/v1/order'}, {'endpoint': '/fapi/v1/userTrades'}])
        self.assertEqual(self.stored(), value)

    def test_stored_complete_receipt_is_reused(self):
        self.receipt()
        value, reader = self.receipt(order=self.order(status='NEW'))
        self.assertEqual(reader.calls, [])
        self.assertIs(value['complete'], True)

    def test_stored_receipt_is_refetched_when_incomplete_or_ids_repeat(self):
        for name, body in (('incomplete', {'complete': False, 'fills': [fill(1)]}),
                           ('repeated ids', {'complete': True, 'fills': [fill(1), fill(1)]}),
                           ('negative id', {'complete': True, 'fills': [fill(-1)]})):
            with self.subTest(name):
                self.setUp()
                self.db.execute('INSERT INTO live_venue_orders_v1 VALUES(?,?,?)', (PAIR, '7', json.dumps(body)))
                _, reader = self.receipt()
                self.assertEqual(len(reader.calls), 2)

    def test_order_for_another_order_or_symbol_is_refused(self):
        for name, order in (('not dict', ['x']), ('order id', self.order(orderId=8)),
                            ('symbol', self.order(symbol='ETHUSDT'))):
            with self.subTest(name):
                with self.assertRaises(ReadError) as caught:
                    self.receipt(order=order)
                self.assertEqual(caught.exception.args[0], 'live_venue_order_binding')

    def test_fill_page_shape_is_checked(self):
        cases = {'not list': ({'x': 1}, 'live_venue_fills_schema'),
                 'over page': ([fill(i, '0') for i in range(1001)], 'live_venue_fills_schema'),
                 'other order': ([fill(1), fill(2, orderId=8)], 'live_venue_fill_binding'),
                 'other symbol': ([fill(1, symbol='ETHUSDT'), fill(2)], 'live_venue_fill_binding')}
        for name, (fills, code) in cases.items():
            with self.subTest(name):
                with self.assertRaises(ReadError) as caught:
                    self.receipt(fills=fills)
                self.assertEqual(caught.exception.args[0], code)

    def test_full_fill_page_is_kept_but_incomplete(self):
        value, _ = self.receipt(order=self.order(executed='0'), fills=[fill(i, '0') for i in range(1000)])
        self.assertIs(value['complete'], False)
        value, _ = self.receipt(order=self.order(executed='0'), fills=[fill(i, '0') for i in range(999)])
        self.assertIs(value['complete'], True)

    def test_completion_needs_terminal_status_distinct_ids_and_quantity(self):
        for status in ('FILLED', 'CANCELED', 'EXPIRED', 'EXPIRED_IN_MATCH', 'REJECTED'):
            with self.subTest(status=status):
                self.setUp()
                self.assertIs(self.receipt(order=self.order(status=status))[0]['complete'], True)
        cases = {'open': dict(order=self.order(status='PARTIALLY_FILLED')),
                 'repeated fill id': dict(fills=[fill(1), fill(1)]),
                 'quantity short': dict(order=self.order(executed='2.00000002')),
                 'quantity over': dict(order=self.order(executed='1.99999998'))}
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                value, _ = self.receipt(**kw)
                self.assertIs(value['complete'], False)
                self.assertEqual(self.stored(), value)

    def test_quantity_tolerance_is_one_satoshi(self):
        for executed in ('2.00000001', '1.99999999'):
            with self.subTest(executed=executed):
                self.setUp()
                self.assertIs(self.receipt(order=self.order(executed=executed))[0]['complete'], True)


if __name__ == '__main__':
    unittest.main()
