"""A trade's funding cost is frozen only from a complete, bound income page.

LiveAccountRoot._funding returns an already frozen receipt as is.  Otherwise
it needs every order complete with fills, reads one funding-fee page for the
trade's symbol between its first and last fill, refuses a full page, refuses
any row for another symbol, type, asset or time, and freezes the total only
when the trade's own native funding agrees within 1e-8.  Each condition is
broken alone while the rest stays valid.
"""
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import encoded  # noqa: E402
from executor.live_account_v1 import LiveAccountRoot  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

RUN = 'run-1'


class LiveFundingReceipt(unittest.TestCase):

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / 'consumer.sqlite3'
        db = sqlite3.connect(self.path)
        db.execute('CREATE TABLE live_funding_v1(run_id TEXT, trade_id INTEGER, body TEXT, '
                   'PRIMARY KEY(run_id, trade_id))')
        db.commit()
        db.close()
        account = LiveAccountRoot.__new__(LiveAccountRoot)
        account.record = {'run_id': RUN}
        account.consumer = SimpleNamespace(connect=lambda: sqlite3.connect(self.path))
        self.account = account
        self.trade = {'id': 7, 'pair': 'ETH/USDT:USDT', 'funding_fees': -0.3}
        self.orders = [{'complete': True, 'fills': [{'time': 300}, {'time': 100}]},
                       {'complete': True, 'fills': [{'time': 200}]}]
        self.data = [self.row(100, '-0.1'), self.row(300, '-0.2')]
        self.reader = SimpleNamespace(sources=['earlier'])
        self.reader.read = Mock(side_effect=self.read)

    def row(self, time, income, **over):
        body = {'symbol': 'ETHUSDT', 'incomeType': 'FUNDING_FEE', 'asset': 'USDT', 'time': time, 'income': income}
        body.update(over)
        return body

    def read(self, path, params):
        self.reader.sources.append('income-page')
        return self.data

    def funding(self):
        return self.account._funding(self.reader, self.trade, self.orders)

    def stored(self):
        db = sqlite3.connect(self.path)
        try:
            return db.execute('SELECT run_id, trade_id, body FROM live_funding_v1').fetchall()
        finally:
            db.close()

    def test_freezes_an_agreeing_total(self):
        value = self.funding()
        self.assertEqual(value, {'amount': '-0.3', 'currency': 'USDT', 'start_time': 100, 'end_time': 300,
                                 'basis': 'EXCHANGE_INCOME_HISTORY_AT_COLLECTION', 'complete': True,
                                 'sources': ['income-page'], 'native_agrees': True})
        self.reader.read.assert_called_once_with('/fapi/v1/income', {
            'symbol': 'ETHUSDT', 'incomeType': 'FUNDING_FEE', 'startTime': 100, 'endTime': 300,
            'limit': 1000, 'page': 1})
        self.assertEqual(self.stored(), [(RUN, 7, encoded(value))])

    def test_frozen_receipt_is_returned_without_reading(self):
        db = sqlite3.connect(self.path)
        db.execute('INSERT INTO live_funding_v1 VALUES (?,?,?)', (RUN, 7, '{"amount":"-9"}'))
        db.commit()
        db.close()
        self.assertEqual(self.funding(), {'amount': '-9'})
        self.reader.read.assert_not_called()

    def test_receipt_of_another_run_or_trade_is_not_used(self):
        db = sqlite3.connect(self.path)
        db.execute('INSERT INTO live_funding_v1 VALUES (?,?,?)', ('run-2', 7, '{"amount":"-9"}'))
        db.execute('INSERT INTO live_funding_v1 VALUES (?,?,?)', (RUN, 8, '{"amount":"-9"}'))
        db.commit()
        db.close()
        self.assertEqual(self.funding()['amount'], '-0.3')

    def test_needs_complete_orders_with_fills(self):
        cases = {
            'incomplete order': lambda: self.orders[1].__setitem__('complete', False),
            'no fills at all': lambda: [order.__setitem__('fills', []) for order in self.orders],
            'no orders': lambda: self.orders.clear(),
        }
        for name, change in cases.items():
            with self.subTest(case=name):
                self.setUp()
                change()
                self.assertIsNone(self.funding())
                self.reader.read.assert_not_called()

    def test_order_without_fills_does_not_block_others(self):
        self.orders.append({'complete': True, 'fills': []})
        self.assertEqual(self.funding()['amount'], '-0.3')

    def test_full_or_malformed_page_is_retried_later(self):
        for data in ({'rows': []}, [self.row(100, '0')] * 998 + [self.row(100, '-0.1'), self.row(300, '-0.2')]):
            with self.subTest(rows=len(data)):
                self.setUp()
                self.data = data
                self.assertIsNone(self.funding())
                self.assertEqual(self.stored(), [])
        self.setUp()
        self.data = [self.row(100, '0')] * 997 + [self.row(100, '-0.1'), self.row(300, '-0.2')]
        self.assertEqual(self.funding()['amount'], '-0.3')

    def test_every_row_must_bind(self):
        for over in ({'symbol': 'BTCUSDT'}, {'incomeType': 'REALIZED_PNL'}, {'asset': 'BNB'},
                     {'time': 99}, {'time': 301}):
            with self.subTest(over=over):
                self.setUp()
                self.data[1] = dict(self.row(300, '-0.2'), **over)
                with self.assertRaisesRegex(ReadError, 'live_funding_binding'):
                    self.funding()
                self.assertEqual(self.stored(), [])

    def test_native_funding_must_agree(self):
        for native, agrees in ((None, False), (-0.30000002, False), (-0.29999999, True), (-0.30000001, True),
                               (0.3, False)):
            with self.subTest(native=native):
                self.setUp()
                self.trade['funding_fees'] = native
                value = self.funding()
                if agrees:
                    self.assertEqual(value['native_agrees'], True)
                    self.assertEqual(len(self.stored()), 1)
                else:
                    self.assertIsNone(value)
                    self.assertEqual(self.stored(), [])

    def test_empty_page_alone_needs_native_zero(self):
        self.data = []
        self.trade['funding_fees'] = None
        self.assertIsNone(self.funding())
        self.trade['funding_fees'] = 0
        self.assertEqual(self.funding()['amount'], '0')
        self.assertEqual(Decimal(self.funding()['amount']), 0)


if __name__ == '__main__':
    unittest.main()
