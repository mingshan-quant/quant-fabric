"""Binding tests for LiveAccountRoot.full_scope's local scan.

Pins which native orders become entry-attribution candidates, when a
pending request selects a target, when a terminal no-order intent earns a
venue no-order proof, and when a pending order is re-queried.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.account_native_client as client_module  # noqa: E402
import executor.account_native_root as native_root  # noqa: E402
import executor.live_account_v1 as L  # noqa: E402
from executor.live_venue_v1 import ReadError  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)
DAY_MS = 86400000
PAIR = 'BTC/USDT:USDT'


class Gate:
    scope = 'S'

    def __init__(self, held):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE account_gate_intents(client_order_id,scope,state)')
        for client, state in held:
            self.db.execute('INSERT INTO account_gate_intents VALUES(?,?,?)', (client, 'S', state))

    @contextmanager
    def tx(self):
        yield self.db

    def snapshot(self):
        return {'account': {'observation': {}, 'risk_day': '2026-12-15', 'peak_equity': '1000'}}

    def set_live_enabled(self, value):
        pass

    def observe_account(self, observation, flows):
        return {'day_start_equity': '1000', 'peak_equity': '1000', 'day_halt': False, 'drawdown_halt': False}


class Reader:
    def __init__(self, venue, negative=None, raise_code=-2013):
        self.venue = venue
        self.sources = []
        self.reads = []
        self.negative = negative
        self.raise_code = raise_code

    def snapshot(self, **kw):
        return dict(self.venue)

    def permissions(self):
        self.sources.append({'endpoint': '/perm'})
        return {'trade': True}

    def read(self, endpoint, params):
        self.reads.append((endpoint, params))
        added = self.negative if self.negative is not None else [
            {'endpoint': endpoint, 'http_status': 400}]
        self.sources.extend(added)
        raise ReadError('live_read_http_400', venue_code=self.raise_code)


class FullScopeLocalScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / 'state').mkdir()
        self.worker = sqlite3.connect(self.base / 'state/entry_attempts.sqlite3')
        self.worker.executescript('''
            CREATE TABLE account_native_requests(client_id,body,order_id,phase);
            CREATE TABLE live_wire_v1(client_id,body,seed,returned,state);
            CREATE TABLE live_wire_no_orders_v1(client_id,proof);''')
        self.worker.commit()
        self.held = []
        self.order_calls = []
        self.order_value = lambda native: {'order': {
            'orderId': int(native['order_id']), 'executedQty': '0', 'side': 'BUY',
            'clientOrderId': native.get('client'), 'status': 'FILLED'},
            'fills': [], 'complete': native.get('complete', True)}
        self.attach_calls = []
        self.attachment = {'held_add': 'x'}
        self.targets = []
        self.saved = []
        self.pending_attr = set()
        self.request = None

    def add_terminal(self, client, *, terminal=True, sent=None, recv=5000, state='REJECTED_NO_ORDER'):
        sent = NOW_MS - 60000 if sent is None else sent
        intent = {'pair': PAIR, 'intent_id': 'i-' + client, 'run_id': 'r', 'package_sha256': 'p'}
        wire = {'params': {'timestamp': sent, 'recvWindow': recv}}
        self.worker.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',
                            (client, json.dumps(intent), None, 'REJECTED_NO_ORDER'))
        self.worker.execute('INSERT INTO live_wire_v1 VALUES(?,?,?,?,?)',
                            (client, json.dumps(wire), json.dumps({}), None, state))
        self.worker.execute('INSERT INTO live_wire_no_orders_v1 VALUES(?,?)',
                            (client, json.dumps({'terminal': terminal})))
        self.worker.commit()
        self.held.append((client, 'UNKNOWN'))

    def run_scope(self, *, orders=(), positions=(), open_orders=(), reader_kw=None, venue_orders=None):
        venue = {'positions': list(positions), 'open_orders': list(open_orders), 'equity': '1000',
                 'position_margin': '0', 'pair_notionals': {}, 'observed_at': '2026-12-15T00:00:00Z',
                 'sources': []}
        reader = Reader(venue, **(reader_kw or {}))
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.cfg = {'credentials_file': 'c', 'credentials_identity': 'i', 'exchange': 'binance',
                    'account_id': 'a', 'source_commit': 's'}
        root.reader_factory = lambda *a, **k: reader
        root.venue_orders = dict(venue_orders or {})
        root.base = self.base
        root.uid = 0
        root.owner = 0
        root.gate = Gate(self.held)
        root.consumer = type('C', (), {'directory': self.tmp.name})()
        root.record = {'run_id': 'r'}
        root.clock = lambda: NOW
        snapshot = {'orders': list(orders), 'trades': []}
        control = {'live_rule_execution': 'SIGNED_NET_TARGET_V1'}

        def order(_reader, native):
            self.order_calls.append((native['ft_pair'], str(native['order_id'])))
            return self.order_value(native)

        def attach(*args):
            self.attach_calls.append(args)
            return dict(self.attachment) if self.attachment is not None else None

        def current_target(request):
            self.targets.append(request)
            return request

        def read_fixed(path, uid):
            return self.request

        patches = [
            patch.object(L.LiveAccountRoot, '_order', lambda s, r, n: order(r, n)),
            patch.object(L.LiveAccountRoot, '_pending_entry_attributions', lambda s: set(self.pending_attr)),
            patch.object(L.LiveAccountRoot, '_held_add_no_order_attachment', lambda s, *a: attach(*a)),
            patch.object(L.LiveAccountRoot, '_current_target_request', lambda s, r: current_target(r)),
            patch.object(L.LiveAccountRoot, '_target_entry_bracket', lambda s, r, t: None),
            patch.object(L.LiveAccountRoot, '_target_account_fee', lambda s, r, t: None),
            patch.object(L.LiveAccountRoot, '_external_flows',
                         lambda s, r, v: {'records': [], 'through_ms': 0, 'sources': []}),
            patch.object(L.LiveAccountRoot, 'enabled', lambda s: False),
            patch.object(L, 'reconcile', lambda snap, v: {'reconciled': True, 'unknown_orders': []}),
            patch.object(L, 'is_dynamic', lambda cfg: False),
            patch.object(L, 'read_fixed', read_fixed),
            patch.object(L, 'save_source', lambda path, value: self.saved.append(Path(path).name)),
            patch.object(native_root, 'connect_ro', lambda path, owner: sqlite3.connect(path)),
            patch.object(client_module, 'net_entry_deadline', lambda *a: NOW + timedelta(hours=1)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        root.full_scope(snapshot, control, None, collector=None)
        for p in reversed(patches):
            p.stop()
        return root, reader

    def native(self, oid, client=None, complete=True):
        return {'ft_pair': PAIR, 'order_id': oid, 'filled': 0, 'ft_order_side': 'buy',
                'ft_trade_id': 1, 'client': client, 'complete': complete}

    # Entry attribution candidates
    def test_attribution_needs_pending_offer_and_complete_receipt(self):
        self.pending_attr = {'c1', 'c2'}
        root, _ = self.run_scope(orders=[self.native(1, 'c1', True), self.native(2, 'c2', False),
                                         self.native(3, 'c3', True)])
        self.assertEqual([n['order_id'] for n, _t, _r in root._entry_attribution_candidates], [1])

    # Pending target request
    def test_only_requested_phase_selects_target_and_retains_source(self):
        for phase, expected in (('REQUESTED', True), ('SUBMITTING', False), ('REJECTED', False)):
            with self.subTest(phase=phase):
                self.worker.execute('DELETE FROM account_native_requests')
                self.worker.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',
                                    ('t1', '{}', None, phase))
                self.worker.commit()
                (self.base / 'state/account_request.json').write_text('{}')
                self.request = {'intent': {'client_order_id': 't1'}}
                self.targets, self.saved = [], []
                self.run_scope()
                self.assertEqual(self.targets, [self.request] if expected else [])
                self.assertEqual(len(self.saved), 2 if expected else 1)

    # Terminal no-order proofs
    def test_flat_terminal_intent_earns_proof(self):
        self.add_terminal('n1')
        root, reader = self.run_scope()
        self.assertEqual([p['client_order_id'] for p in root.no_order_proofs], ['n1'])
        self.assertIs(root.no_order_proofs[0]['pair_flat'], True)
        self.assertEqual(reader.reads, [('/fapi/v1/order', {'symbol': 'BTCUSDT', 'origClientOrderId': 'n1'})])
        self.assertEqual(self.saved.count('LATEST.json'), 1)
        self.assertEqual(len(self.saved), 2)

    def test_each_worker_condition_alone_blocks_proof(self):
        cases = {'not terminal': {'terminal': False}, 'sent not int': {'sent': float(NOW_MS - 60000)},
                 'sent as text': {'sent': str(NOW_MS - 60000)}, 'recvWindow': {'recv': 6000}}
        for name, kw in cases.items():
            with self.subTest(name):
                self.setUp()
                self.add_terminal('n1', **kw)
                root, reader = self.run_scope()
                self.assertEqual(root.no_order_proofs, [])
                self.assertEqual(reader.reads, [])

    def test_age_window_is_ten_seconds_to_under_three_days(self):
        cases = ((10000, True), (9999, False), (3 * DAY_MS - 1, True), (3 * DAY_MS, False))
        for age, ok in cases:
            with self.subTest(age=age):
                self.setUp()
                self.add_terminal('n1', sent=NOW_MS - age)
                root, _ = self.run_scope()
                self.assertEqual(len(root.no_order_proofs), 1 if ok else 0)

    def test_open_order_on_other_pair_keeps_pair_flat(self):
        self.add_terminal('n1')
        root, _ = self.run_scope(open_orders=[{'symbol': 'ETHUSDT'}], positions=[{'symbol': 'ETHUSDT'}])
        self.assertEqual(self.attach_calls, [])
        self.assertIs(root.no_order_proofs[0]['pair_flat'], True)

    def test_open_order_on_same_pair_needs_attachment(self):
        for field in ('open_orders', 'positions'):
            with self.subTest(field):
                self.setUp()
                self.add_terminal('n1')
                root, _ = self.run_scope(**{field: [{'symbol': 'ETHUSDT'}, {'symbol': 'BTCUSDT'}]})
                self.assertEqual(len(self.attach_calls), 1)
                self.assertIs(root.no_order_proofs[0]['pair_flat'], False)
                self.assertIn('venue_query_sha256', root.no_order_proofs[0])

    def test_attached_proof_needs_one_clean_negative_source(self):
        bad = {'two sources': [{'endpoint': '/fapi/v1/order', 'http_status': 400}] * 2,
               'other endpoint': [{'endpoint': '/fapi/v1/openOrder', 'http_status': 400}],
               'other status': [{'endpoint': '/fapi/v1/order', 'http_status': 401}],
               'no status': [{'endpoint': '/fapi/v1/order'}]}
        for name, negative in bad.items():
            with self.subTest(name):
                self.setUp()
                self.add_terminal('n1')
                root, _ = self.run_scope(open_orders=[{'symbol': 'BTCUSDT'}],
                                         reader_kw={'negative': negative})
                self.assertEqual(root.no_order_proofs, [])

    def test_flat_proof_ignores_negative_source_shape(self):
        self.add_terminal('n1')
        root, _ = self.run_scope(reader_kw={'negative': [{'endpoint': '/x', 'http_status': 500}] * 2})
        self.assertEqual(len(root.no_order_proofs), 1)
        self.assertNotIn('venue_query_sha256', root.no_order_proofs[0])

    def test_other_venue_code_gives_no_proof(self):
        self.add_terminal('n1')
        root, _ = self.run_scope(reader_kw={'raise_code': -1021})
        self.assertEqual(root.no_order_proofs, [])

    # Pending order re-query
    def test_pending_order_requery_skips_native_and_complete_orders(self):
        for oid, client in ((11, 'p1'), (12, 'p2'), (13, 'p3')):
            self.worker.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)',
                                (client, json.dumps({'pair': PAIR}), str(oid), 'SUBMITTED'))
            self.held.append((client, 'ORDER_KNOWN'))
        self.worker.commit()
        known = {(PAIR, '12'): {'complete': True}}
        self.run_scope(orders=[self.native(11, None, False)], venue_orders=known)
        self.assertEqual(self.order_calls, [(PAIR, '11'), (PAIR, '13')])


if __name__ == '__main__':
    unittest.main()
