"""Refusals around the one live vendor create in live_orders_v1.

The wire journal only exists for a LIVE binding with an existing guard
database, only posts inside a named qf- operation, freezes the first request
for that client id, accepts back only the order it asked for (same id format,
client id, symbol, side and amount, no credential fields, bounded size) and
never lets a second order replace a returned one. target_trade_identity
binds an adjustment to an open trade's first live entry. None of these
refusals had a test. Fake API and private SQLite only; no key, network or order.
"""
from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace as NS

from executor.live_orders_v1 import WireError, WireJournal, WireRejected, amount, encoded, target_trade_identity

PAIR = 'ETH/USDT:USDT'
BIND = {'mode': 'LIVE', 'run_id': 'live-' + 'a' * 32,
        'account_gate_scope': {'environment': 'LIVE', 'live_enabled': True}}
CLIENT = 'qf-refusal'
SEED = {'kind': 'EXIT'}


def vendor(client=CLIENT, **changes):
    body = {'id': '101', 'clientOrderId': client, 'symbol': PAIR, 'type': 'limit', 'side': 'sell',
            'amount': 0.01, 'filled': 0, 'price': 2000, 'status': 'open', 'info': {}}
    body.update(changes)
    return body


class Api:
    def __init__(self):
        self.options = {}
        self.posts = []
        self.reply = vendor()

    def milliseconds(self):
        return 1793955600000

    def create_order(self, *args):
        self.posts.append(args)
        return self.reply

    def fetch_order(self, id, symbol, params):
        raise AssertionError('no lookup expected')


class Amounts(unittest.TestCase):
    def test_amount_must_be_finite_and_positive(self):
        self.assertEqual(amount('0.0100'), '0.01')
        self.assertEqual(amount(1e-8), '0.00000001')
        for value in ('0', '-0.01', 'NaN', 'Infinity', 'abc', None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(WireError, 'live_wire_positive_amount'):
                    amount(value)


class TargetTradeIdentity(unittest.TestCase):
    def trade(self, **changes):
        first = NS(id=1, ft_order_side='buy', ft_trade_id=7, ft_pair=PAIR, order_id='8389765432')
        later = NS(id=2, ft_order_side='buy', ft_trade_id=7, ft_pair=PAIR, order_id='8389765499')
        body = dict(id=7, pair=PAIR, is_open=True, is_short=False, entry_side='buy', orders=[later, first],
                    open_date_utc=datetime(2026, 11, 1, tzinfo=timezone.utc), strategy='S',
                    exchange='binance', leverage=1.0)
        body.update(changes)
        return NS(**body)

    def test_identity_binds_the_first_entry_of_an_open_trade(self):
        identity = target_trade_identity(self.trade())
        self.assertEqual((identity['entry_order_id'], identity['leverage']), ('8389765432', '1'))
        self.assertEqual(target_trade_identity(self.trade(is_open=False), allow_closed=True)['id'], 7)

    def test_unbound_or_closed_trades_are_refused(self):
        foreign = NS(id=1, ft_order_side='buy', ft_trade_id=8, ft_pair=PAIR, order_id='8389765432')
        other_pair = NS(id=1, ft_order_side='buy', ft_trade_id=7, ft_pair='BTC/USDT:USDT', order_id='8389765432')
        dry = NS(id=1, ft_order_side='buy', ft_trade_id=7, ft_pair=PAIR, order_id='dry_run_buy_1')
        exit_only = NS(id=1, ft_order_side='sell', ft_trade_id=7, ft_pair=PAIR, order_id='8389765432')
        for changes in (dict(is_open=False), dict(is_open=1), dict(id=0), dict(id='7'), dict(orders=[]),
                        dict(orders=[foreign]), dict(orders=[other_pair]), dict(orders=[dry]),
                        dict(orders=[exit_only])):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(WireError, 'live_target_original_trade_required'):
                    target_trade_identity(self.trade(**changes))

    def test_trade_id_must_be_positive_even_when_its_entry_matches(self):
        for trade_id in (0, -1):
            entry = NS(id=1, ft_order_side='buy', ft_trade_id=trade_id, ft_pair=PAIR, order_id='8389765432')
            with self.subTest(trade_id=trade_id):
                with self.assertRaisesRegex(WireError, 'live_target_original_trade_required'):
                    target_trade_identity(self.trade(id=trade_id, orders=[entry]))
        entry = NS(id=1, ft_order_side='buy', ft_trade_id=1, ft_pair=PAIR, order_id='8389765432')
        self.assertEqual(target_trade_identity(self.trade(id=1, orders=[entry]))['id'], 1)


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = self.dir / 'entry_attempts.sqlite3'
        sqlite3.connect(self.db).close()
        self.api = Api()
        self.vendor_create = self.api.create_order
        self.j = WireJournal(self.db, BIND, self.api)
        self.j.install()

    def post(self, client=CLIENT, kind='limit', side='sell', size=0.01, params=None):
        with self.j.operation(client, SEED):
            return self.api.create_order(PAIR, kind, side, size, 2000, params)

    def rows(self):
        with sqlite3.connect(self.db) as c:
            return c.execute('SELECT client_id,state FROM live_wire_v1').fetchall()

    def test_journal_exists_only_for_live_and_an_existing_guard_database(self):
        dry = dict(BIND, mode='DRYRUN', account_gate_scope={'environment': 'TEST', 'live_enabled': False})
        with self.assertRaisesRegex(WireError, 'live_wire_scope'):
            WireJournal(self.db, dry, Api())
        with self.assertRaisesRegex(WireError, 'live_existing_guard_db'):
            WireJournal(self.dir / 'missing.sqlite3', BIND, Api())
        link = self.dir / 'link.sqlite3'
        os.symlink(self.db, link)
        with self.assertRaisesRegex(WireError, 'live_existing_guard_db'):
            WireJournal(link, BIND, Api())
        with self.assertRaisesRegex(WireError, 'live_wire_vendor_options'):
            WireJournal(self.db, BIND, NS(create_order=None, options=None)).install()
        self.assertEqual((self.api.maxRetriesOnFailure, self.api.options['maxRetriesOnFailure']), (0, 0))

    def test_posts_need_a_named_operation_and_its_own_client_id(self):
        with self.assertRaisesRegex(WireError, 'live_wire_original_operation_required'):
            self.api.create_order(PAIR, 'limit', 'sell', .01, 2000, None)
        for client in ('x-refusal', 'qf-' + 'a' * 34):
            with self.subTest(client=client), self.assertRaisesRegex(WireError, 'live_wire_client_id'):
                self.post(client=client)
        longest = 'qf-' + 'a' * 33
        self.api.reply = vendor(longest)
        self.assertEqual(self.post(client=longest, params={'newClientOrderId': longest})['id'], '101')
        with self.assertRaisesRegex(WireError, 'live_wire_client_changed'):
            self.post(params={'newClientOrderId': 'qf-other'})
        for kind, side in (('stop', 'sell'), ('limit', 'short')):
            with self.subTest(kind=kind, side=side), self.assertRaisesRegex(WireError, 'live_wire_order_type'):
                self.post(kind=kind, side=side)
        self.assertEqual(len(self.api.posts), 1)

    def test_the_first_request_is_frozen_for_its_client_id(self):
        self.assertEqual(self.post()['id'], '101')
        self.assertEqual(self.post()['id'], '101')
        with self.assertRaisesRegex(WireError, 'live_wire_frozen_request_changed'):
            self.post(size=0.02)
        with self.assertRaisesRegex(WireError, 'live_wire_frozen_request_changed'):
            with self.j.operation(CLIENT, {'kind': 'ENTRY'}):
                self.api.create_order(PAIR, 'limit', 'sell', .01, 2000, None)
        self.assertEqual(len(self.api.posts), 1)

    def test_only_the_requested_order_is_accepted_back(self):
        cases = ((lambda c: 'not-a-dict', 'live_wire_order_response'),
                 (lambda c: vendor(c, id='dry_run_1'), 'live_wire_return_identity'),
                 (lambda c: vendor('qf-other'), 'live_wire_return_identity'),
                 (lambda c: vendor(c, symbol='BTC/USDT:USDT'), 'live_wire_return_identity'),
                 (lambda c: vendor(c, side='buy'), 'live_wire_return_identity'),
                 (lambda c: vendor(c, amount=0.02), 'live_wire_return_identity'),
                 (lambda c: vendor(c, info={'nested': [{'apiKey': 'x'}]}), 'live_wire_private_response'),
                 (lambda c: vendor(c, info={'X-MBX-APIKEY': 'x'}), 'live_wire_private_response'),
                 (lambda c: vendor(c, signature='x'), 'live_wire_private_response'),
                 (lambda c: vendor(c, info={'pad': 'x' * 131072}), 'live_wire_response_bound'))
        for index, (reply, reason) in enumerate(cases):
            with self.subTest(reason=reason, index=index):
                client = 'qf-r' + str(index)
                self.api.reply = reply(client)
                with self.assertRaisesRegex(WireError, reason):
                    self.post(client=client)
        self.api.reply = vendor(client='qf-ok', info={'pad': 'x' * 130000})
        self.assertEqual(self.post(client='qf-ok')['id'], '101')

    def test_the_response_bound_is_131072_encoded_bytes(self):
        base = len(encoded(vendor('qf-edge0', info={'pad': ''})).encode())
        self.api.reply = vendor('qf-edge0', info={'pad': 'x' * (131072 - base)})
        self.assertEqual(self.post(client='qf-edge0')['id'], '101')
        self.api.reply = vendor('qf-edge1', info={'pad': 'x' * (131073 - base)})
        with self.assertRaisesRegex(WireError, 'live_wire_response_bound'):
            self.post(client='qf-edge1')

    def test_mixed_target_and_retirement_authority_never_posts(self):
        cases = (('qf-mixed', {'kind': 'EXIT', 'live_target_order': {}, 'retirement_sha256': 'a' * 64},
                  'live_wire_mixed_order_authority_no_order'),
                 ('qf-retire', {'kind': 'EXIT', 'retirement_sha256': 'a' * 64},
                  'live_wire_retirement_authority_closed_no_order'))
        for client, seed, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(WireRejected, '^' + reason + '$'):
                    with self.j.operation(client, seed):
                        self.api.create_order(PAIR, 'market', 'sell', .01, None, {'reduceOnly': True})
        self.assertEqual(self.api.posts, [])
        self.assertEqual(sorted(self.rows()), [('qf-mixed', 'REJECTED_NO_ORDER'), ('qf-retire', 'REJECTED_NO_ORDER')])

    def test_a_returned_order_is_never_replaced_or_rebound(self):
        self.post()
        with self.assertRaisesRegex(WireError, 'live_wire_conflicting_order'):
            self.j.returned(CLIENT, self.j_body(), vendor(id='102'))
        self.assertEqual(self.j.returned(CLIENT, self.j_body(), vendor())['id'], '101')
        with self.assertRaisesRegex(WireError, 'live_wire_record_changed'):
            self.j.returned(CLIENT, dict(self.j_body(), amount='0.02'), vendor(amount=0.02))
        with self.assertRaisesRegex(WireError, 'live_wire_record_changed'):
            self.j.returned('qf-never', dict(self.j_body()), vendor(client='qf-never'))

    def j_body(self):
        with self.j.tx() as c:
            return self.j.row(c, CLIENT)['body']


if __name__ == '__main__':
    unittest.main()
