"""Binding tests for the second half of LiveAccountRoot.full_scope.

Pins which closed trades become complete venue rounds, when a target is
looked up, when a dynamic account rereads its balance, when the source is
retained, which client ids count as reflected, and when new entries are
allowed.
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
        self.sources.extend(self.venue['sources'])
        return dict(self.venue)

    def permissions(self):
        self.sources.append({'endpoint': '/perm'})
        return {'trade': True}

    def account_balance(self):
        self.balance_reads = getattr(self, 'balance_reads', 0) + 1
        return {'equity': '900', 'available_balance': '800', 'sources': [{'endpoint': '/fapi/v3/balance'}]}

    def read(self, endpoint, params):
        self.reads.append((endpoint, params))
        added = self.negative if self.negative is not None else [
            {'endpoint': endpoint, 'http_status': 400}]
        self.sources.extend(added)
        raise ReadError('live_read_http_400', venue_code=self.raise_code)


class FullScopeTail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / 'state').mkdir()
        worker = sqlite3.connect(self.base / 'state/entry_attempts.sqlite3')
        worker.executescript('''
            CREATE TABLE account_native_requests(client_id,body,order_id,phase);
            CREATE TABLE live_wire_v1(client_id,body,seed,returned,state);
            CREATE TABLE live_wire_no_orders_v1(client_id,proof);''')
        worker.commit()
        worker.close()
        self.targets = []
        self.saved = []
        self.dynamic = False
        self.reconciled = True
        self.enabled = True
        self.funding = {'paid': '0'}
        self.prior = {'observation': {}, 'risk_day': '2026-12-15', 'peak_equity': '1000'}
        self.account = {'day_start_equity': '1000', 'peak_equity': '1000', 'day_halt': False,
                        'drawdown_halt': False}
        self.deadline = NOW + timedelta(hours=1)
        self.flows = []
        self.query_source = None

    def native(self, oid, trade=1, *, client=None, complete=True, status='FILLED'):
        return {'ft_pair': PAIR, 'order_id': oid, 'filled': 0, 'ft_order_side': 'buy',
                'ft_trade_id': trade, 'client': client, 'complete': complete, 'status': status}

    def run_scope(self, *, orders=(), trades=(), control=None, request=None, pending_attr=()):
        venue = {'positions': [], 'open_orders': [], 'equity': '1000', 'available_balance': '1000',
                 'position_margin': '0', 'pair_notionals': {}, 'observed_at': '2026-12-15T00:00:00Z',
                 'sources': [{'endpoint': '/fapi/v3/account'}]}
        reader = Reader(venue)
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.cfg = {'credentials_file': 'c', 'credentials_identity': 'i', 'exchange': 'binance',
                    'account_id': 'a', 'source_commit': 's'}
        root.reader_factory = lambda *a, **k: reader
        root.venue_orders = {}
        root.base = self.base
        root.uid = 0
        root.owner = 0
        gate = Gate([])
        gate.snapshot = lambda: {'account': dict(self.prior)}
        gate.observe_account = lambda observation, flows: dict(self.account)
        root.gate = gate
        root.consumer = type('C', (), {'directory': self.tmp.name})()
        root.record = {'run_id': 'r'}
        root.clock = lambda: NOW
        snapshot = {'orders': list(orders), 'trades': list(trades)}
        control = dict({'live_rule_execution': 'SIGNED_NET_TARGET_V1', 'live_candidate_entry_eligible': True},
                       **(control or {}))
        if request is not None:
            with sqlite3.connect(self.base / 'state/entry_attempts.sqlite3') as c:
                c.execute('INSERT INTO account_native_requests VALUES(?,?,?,?)', ('t1', '{}', None, 'REQUESTED'))
            (self.base / 'state/account_request.json').write_text('{}')

        def order(_reader, native):
            if self.query_source:
                _reader.sources.append({'endpoint': self.query_source})
            return {'order': {'orderId': int(native['order_id']), 'executedQty': '0', 'side': 'BUY',
                              'clientOrderId': native.get('client'), 'status': native.get('status', 'FILLED')},
                    'fills': [], 'complete': native.get('complete', True)}

        def current_target(req):
            self.targets.append(req)
            return req

        patches = [
            patch.object(L.LiveAccountRoot, '_order', lambda s, r, n: order(r, n)),
            patch.object(L.LiveAccountRoot, '_pending_entry_attributions', lambda s: set(pending_attr)),
            patch.object(L.LiveAccountRoot, '_funding', lambda s, r, t, rc: self.funding),
            patch.object(L.LiveAccountRoot, '_current_target_request', lambda s, r: current_target(r)),
            patch.object(L.LiveAccountRoot, '_target_entry_bracket', lambda s, r, t: None),
            patch.object(L.LiveAccountRoot, '_target_account_fee', lambda s, r, t: None),
            patch.object(L.LiveAccountRoot, '_external_flows',
                         lambda s, r, v: {'records': list(self.flows), 'through_ms': 0, 'sources': []}),
            patch.object(L.LiveAccountRoot, 'enabled', lambda s: self.enabled),
            patch.object(L, 'reconcile', lambda snap, v: {'reconciled': self.reconciled, 'unknown_orders': []}),
            patch.object(L, 'is_dynamic', lambda cfg: self.dynamic),
            patch.object(L, 'read_fixed', lambda path, uid: request),
            patch.object(L, 'save_source', lambda path, value: self.saved.append(Path(path).name)),
            patch.object(native_root, 'connect_ro', lambda path, owner: sqlite3.connect(path)),
            patch.object(client_module, 'net_entry_deadline', lambda *a: self.deadline),
        ]
        for p in patches:
            p.start()
        try:
            observation, account, bundle = root.full_scope(snapshot, control, None, collector=None)
        finally:
            for p in reversed(patches):
                p.stop()
        return root, reader, observation, bundle['r']['control']

    # Closed trades become complete rounds
    def test_round_takes_only_the_trades_own_orders(self):
        _, _, _, control = self.run_scope(
            orders=[self.native(1, 1), self.native(2, 1), self.native(3, 2)],
            trades=[{'id': 1, 'is_open': False, 'pair': PAIR}, {'id': 2, 'is_open': True, 'pair': PAIR}])
        rounds = control['live_venue']['rounds']
        self.assertEqual(sorted(rounds), ['1'])
        self.assertEqual(sorted(rounds['1']['orders']), ['1', '2'])
        self.assertEqual(rounds['1']['funding'], self.funding)

    def test_round_needs_orders_complete_receipts_and_funding(self):
        cases = {'no orders': ([], self.funding), 'incomplete': ([self.native(1, 1, complete=False)], self.funding),
                 'one incomplete': ([self.native(1, 1), self.native(2, 1, complete=False)], self.funding),
                 'no funding': ([self.native(1, 1)], None)}
        for name, (orders, funding) in cases.items():
            with self.subTest(name):
                self.funding = funding
                _, _, _, control = self.run_scope(orders=orders, trades=[{'id': 1, 'is_open': False, 'pair': PAIR}])
                self.assertEqual(control['live_venue']['rounds'], {})

    # Target lookup
    def test_target_lookup_needs_reconciled_and_request(self):
        request = {'intent': {'client_order_id': 't1'}}
        for reconciled, req, called in ((True, request, True), (False, request, False), (True, None, False)):
            with self.subTest(reconciled=reconciled, request=bool(req)):
                self.setUp()
                self.reconciled = reconciled
                self.run_scope(request=req)
                self.assertEqual(self.targets, [request] if called else [])

    # Dynamic balance reread
    def test_dynamic_balance_reread_only_after_order_lookup(self):
        for dynamic, source, reread in ((True, '/fapi/v1/order', True), (True, '/fapi/v1/userTrades', False),
                                        (False, '/fapi/v1/order', False)):
            with self.subTest(dynamic=dynamic, source=source):
                self.setUp()
                self.dynamic, self.query_source = dynamic, source
                _, reader, observation, _ = self.run_scope(orders=[self.native(1)])
                self.assertEqual(getattr(reader, 'balance_reads', 0), 1 if reread else 0)
                self.assertEqual(observation['equity'], '900' if reread else '1000')

    # Source retention
    def test_each_retain_reason_alone_keeps_the_source(self):
        cases = {'no prior observation': dict(observation=None), 'new risk day': dict(risk_day='2026-12-14'),
                 'new peak': dict(peak_equity='999'), 'flows': {}, 'requesting': {}, 'none': {}}
        for name, prior in cases.items():
            with self.subTest(name):
                self.setUp()
                self.prior.update(prior)
                if name == 'flows':
                    self.flows = [{'tranId': 1}]
                self.run_scope(request={'intent': {'client_order_id': 't1'}} if name == 'requesting' else None)
                self.assertEqual(len(self.saved), 1 if name == 'none' else 2)
                self.assertEqual(self.saved[0], 'LATEST.json')

    def test_missing_peak_equity_does_not_retain(self):
        self.prior.pop('peak_equity')
        self.run_scope()
        self.assertEqual(self.saved, ['LATEST.json'])

    # Reflected client ids
    def test_reflected_ids_need_client_id_and_known_status(self):
        self.dynamic = True
        _, _, observation, _ = self.run_scope(orders=[
            self.native(1, client='a'), self.native(2, client='b', status='PENDING_NEW'),
            self.native(3, client=None), self.native(4, client='', status='NEW'),
            self.native(5, client='c', status='EXPIRED_IN_MATCH')])
        self.assertEqual(observation['reflected_client_order_ids'], ['a', 'c'])

    # New entries
    def allowed(self, **control):
        return self.run_scope(control=control)[3]['new_entries_allowed']

    def test_entry_deadline_is_exclusive(self):
        self.deadline = NOW
        self.assertIs(self.allowed(), False)
        self.setUp()
        self.deadline = NOW + timedelta(milliseconds=1)
        self.assertIs(self.allowed(), True)

    def test_day_halt_blocks_only_fixed_accounts(self):
        for dynamic, ok in ((True, True), (False, False)):
            with self.subTest(dynamic=dynamic):
                self.setUp()
                self.dynamic = dynamic
                self.account['day_halt'] = True
                self.assertIs(self.allowed(), ok)

    def test_each_entry_blocker_alone(self):
        blockers = {'not eligible': dict(control={'live_candidate_entry_eligible': False}),
                    'capacity': dict(control={'capacity_blocker': 'x'}),
                    'disabled': dict(enabled=False), 'unreconciled': dict(reconciled=False),
                    'drawdown': dict(account={'drawdown_halt': True}),
                    'pending drawdown': dict(account={'drawdown_pending': True})}
        for name, case in blockers.items():
            with self.subTest(name):
                self.setUp()
                self.enabled = case.get('enabled', True)
                self.reconciled = case.get('reconciled', True)
                self.account.update(case.get('account', {}))
                self.assertIs(self.allowed(**case.get('control', {})), False)

    # Attribution handoff
    def test_attribution_candidates_kept_only_when_reconciled(self):
        for reconciled, count in ((True, 1), (False, 0)):
            with self.subTest(reconciled=reconciled):
                self.setUp()
                self.reconciled = reconciled
                root, _, _, _ = self.run_scope(orders=[self.native(1, 7, client='c1')],
                                               trades=[{'id': 7, 'is_open': True, 'pair': PAIR}],
                                               pending_attr={'c1'})
                self.assertEqual(len(root._entry_attribution_candidates), count)
                if count:
                    self.assertEqual(root._entry_attribution_candidates[0][1]['id'], 7)


if __name__ == '__main__':
    unittest.main()
