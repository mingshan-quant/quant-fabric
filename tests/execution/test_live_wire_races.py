"""The one live vendor create: what happens when another writer wins a race.

WireJournal.create_once records a terminal no-order proof only if it still owns
the row (no_order returns False when another writer already moved it). Those
lost-race branches, and a definite venue rejection whose order lookup finds the
order or cannot answer, never ran in a test. Each one must end in the original
order or a fail-closed error, never in a second post and never in a no-order
proof for an order that exists. Offline only: no key, network or real order.
"""
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest

from executor.account_gate_v1 import encoded
from executor.live_orders_v1 import WireError, WireJournal, WireRejected

PAIR = 'ETH/USDT:USDT'
BIND = {'mode': 'LIVE', 'run_id': 'live-' + 'a' * 32,
        'account_gate_scope': {'environment': 'LIVE', 'live_enabled': True}}
CLIENT = 'qf-race'


def order(client, oid='101'):
    return {'id': oid, 'clientOrderId': client, 'symbol': PAIR, 'type': 'limit', 'side': 'buy',
            'amount': 0.01, 'filled': 0.01, 'remaining': 0, 'price': 2000, 'status': 'closed', 'info': {}}


class Api:
    def __init__(self):
        self.options = {}
        self.creates = 0
        self.lookups = 0
        self.found = {}
        self.lookup_error = None
        self.during_lookup = None

    def milliseconds(self):
        return 1793955600000

    def create_order(self, *args):
        self.creates += 1
        raise AssertionError('the vendor create must not run')

    def fetch_order(self, id, symbol, params):
        from ccxt import OrderNotFound
        self.lookups += 1
        if self.during_lookup:
            self.during_lookup()
        if self.lookup_error is not None:
            raise self.lookup_error
        client = params['origClientOrderId']
        if client not in self.found:
            raise OrderNotFound('synthetic -2013')
        return self.found[client]


class Races(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'entry_attempts.sqlite3'
        sqlite3.connect(self.db).close()
        self.api = Api()
        self.j = WireJournal(self.db, BIND, self.api)
        self.j.install()
        self.j.entry_allowed = lambda: True

    def tearDown(self):
        self.tmp.cleanup()

    def submit(self, seed):
        with self.j.operation(CLIENT, seed):
            return self.api.create_order(PAIR, 'limit', 'buy', .01, 2000, {})

    def state(self):
        with sqlite3.connect(self.db) as c:
            state, returned = c.execute('SELECT state,returned FROM live_wire_v1 WHERE client_id=?',
                                        (CLIENT,)).fetchone()
            proof = c.execute('SELECT proof FROM live_wire_no_orders_v1 WHERE client_id=?',
                              (CLIENT,)).fetchone()
        return state, returned and json.loads(returned), proof

    def other_writer(self, state, returned=None):
        """A second journal process changes the row between our reads."""
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE live_wire_v1 SET state=?,returned=? WHERE client_id=?',
                      (state, None if returned is None else encoded(returned), CLIENT))

    def lost(self, seed, gate):
        """Authority closes before the post, but another writer already returned the order."""
        winner = order(CLIENT)
        self.api.found[CLIENT] = winner

        def closed(*args):
            self.other_writer('RETURNED', winner)
            return False
        setattr(self.j, gate, closed)
        result = self.submit(seed)
        self.assertEqual(result['id'], winner['id'])
        self.assertEqual(self.api.creates, 0)
        state, returned, proof = self.state()
        self.assertEqual(state, 'RETURNED')
        self.assertEqual(returned['id'], winner['id'])
        self.assertIsNone(proof)

    def test_closed_entry_authority_after_a_winning_return_adopts_it_without_posting(self):
        self.lost({'kind': 'ENTRY', 'pair': PAIR}, 'entry_allowed')

    def test_closed_target_authority_after_a_winning_return_adopts_it_without_posting(self):
        self.lost({'kind': 'ENTRY', 'pair': PAIR, 'live_target_order': {'action': 'OPEN'}},
                  'target_order_allowed')

    def test_closed_retirement_authority_after_a_winning_return_adopts_it_without_posting(self):
        self.lost({'kind': 'EXIT', 'pair': PAIR, 'retirement_sha256': 'b' * 64}, 'retirement_allowed')

    def rejecting(self, code=-2010):
        from ccxt import InvalidOrder

        def create(*args):
            self.api.creates += 1
            raise InvalidOrder('binance {"code":%d,"msg":"synthetic rejection"}' % code)
        self.j.create = create

    def test_definite_rejection_whose_order_exists_returns_that_order_and_writes_no_proof(self):
        self.rejecting()
        self.api.found[CLIENT] = order(CLIENT)
        result = self.submit({'kind': 'ENTRY', 'pair': PAIR})
        self.assertEqual(result['id'], '101')
        self.assertEqual(self.api.creates, 1)
        state, returned, proof = self.state()
        self.assertEqual((state, returned['id'], proof), ('RETURNED', '101', None))

    def test_definite_rejection_loses_to_a_returned_winner_and_reports_the_winner(self):
        self.rejecting()
        winner = order(CLIENT, '202')
        self.api.during_lookup = lambda: self.other_writer('RETURNED', winner)
        result = self.submit({'kind': 'ENTRY', 'pair': PAIR})
        self.assertEqual(result['id'], '202')
        self.assertEqual(self.api.creates, 1)
        self.assertIsNone(self.state()[2])

    def test_definite_rejection_loses_to_a_row_with_no_order_and_stops_for_inspection(self):
        self.rejecting()
        self.api.during_lookup = lambda: self.other_writer('ADOPTED_NO_ORDER')
        with self.assertRaisesRegex(WireError, 'live_wire_rejection_race_inspect') as caught:
            self.submit({'kind': 'ENTRY', 'pair': PAIR})
        self.assertNotIsInstance(caught.exception, WireRejected)
        self.assertEqual(self.api.creates, 1)
        self.assertIsNone(self.state()[2])

    def test_definite_rejection_with_unanswerable_lookup_stays_unknown_and_never_reposts(self):
        self.rejecting()
        self.api.lookup_error = TimeoutError('synthetic unreachable')
        with self.assertRaisesRegex(WireError, 'live_wire_unknown_no_resubmit'):
            self.submit({'kind': 'ENTRY', 'pair': PAIR})
        state, returned, proof = self.state()
        self.assertEqual((state, returned, proof), ('UNKNOWN', None, None))
        self.assertEqual(self.api.creates, 1)
        self.assertEqual(self.api.lookups, 2)
        # A replay of the same request only queries the original.
        self.api.lookup_error = None
        self.api.found[CLIENT] = order(CLIENT)
        self.assertEqual(self.submit({'kind': 'ENTRY', 'pair': PAIR})['id'], '101')
        self.assertEqual(self.api.creates, 1)


if __name__ == '__main__':
    unittest.main()
