"""Refusals around the LIVE account's venue reads and the commission cache.

Synthetic readers and an in-memory table only: no venue, keys or orders.
"""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS
import copy, sqlite3, tempfile, threading, unittest

from executor import live_account_v1 as A
from executor.live_venue_v1 import ReadError

NOW = datetime(2026, 11, 15, tzinfo=timezone.utc)
PAIRS = ['ETH/USDT:USDT', 'SOL/USDT:USDT']
POLICY = {'producer_id': 'research-01', 'account_scope': ['LIVE', 'binance', 'SYNTHETIC'],
          'reader_source_commit': 'a' * 40, 'max_age_seconds': 3600,
          'coverage': {'pairs': PAIRS, 'source_refs': [{'path': 'SYNTHETIC.json', 'bytes': 9, 'sha256': 'b' * 64}]}}
RECORD = {'mode': 'LIVE', 'run_id': 'live-' + 'c' * 32,
          'account_gate_scope': {'environment': 'LIVE', 'exchange': 'binance', 'account_id': 'SYNTHETIC',
                                 'credentials_file': '/SYNTHETIC/NEVER_READ', 'credentials_identity': {'synthetic': True}}}


def code(case, fn, expected):
    with case.assertRaises(ReadError) as caught:
        fn()
    case.assertEqual(str(caught.exception), expected)


class CommissionPolicy(unittest.TestCase):
    def test_policy_fields_and_coverage(self):
        self.assertEqual(A.commission_policy(POLICY), POLICY)
        bad = {
            'extra key': lambda p: p.update(extra=1),
            'producer id': lambda p: p.update(producer_id='-x'),
            'scope length': lambda p: p.update(account_scope=['LIVE', 'binance']),
            'scope prefix': lambda p: p.update(account_scope=['PAPER', 'binance', 'X']),
            'scope venue': lambda p: p.update(account_scope=['LIVE', 'okx', 'X']),
            'empty account': lambda p: p.update(account_scope=['LIVE', 'binance', '']),
            'commit': lambda p: p.update(reader_source_commit='A' * 40),
            'age zero': lambda p: p.update(max_age_seconds=0),
            'age float': lambda p: p.update(max_age_seconds=60.0),
        }
        for name, change in bad.items():
            with self.subTest(name):
                p = copy.deepcopy(POLICY); change(p)
                code(self, lambda: A.commission_policy(p), 'commission_source_policy')
        coverage = {
            'no pairs': lambda c: c.update(pairs=[]),
            'duplicate pair': lambda c: c.update(pairs=[PAIRS[0], PAIRS[0]]),
            'spot pair': lambda c: c.update(pairs=['ETH/USDT']),
            'no refs': lambda c: c.update(source_refs=[]),
            'ref keys': lambda c: c['source_refs'][0].update(extra=1),
            'ref path': lambda c: c['source_refs'][0].update(path=''),
            'ref bytes': lambda c: c['source_refs'][0].update(bytes=0),
            'ref sha': lambda c: c['source_refs'][0].update(sha256='B' * 64),
            'coverage keys': lambda c: c.update(extra=1),
            'pairs tuple': lambda c: c.update(pairs=tuple(PAIRS)),
            'pairs text': lambda c: c.update(pairs=PAIRS[0]),
        }
        for name, change in coverage.items():
            with self.subTest(name):
                p = copy.deepcopy(POLICY); change(p['coverage'])
                code(self, lambda: A.commission_policy(p), 'commission_source_coverage')
        p = copy.deepcopy(POLICY)
        p['coverage']['source_refs'] = [{'path': 'x' * 1000, 'bytes': 1, 'sha256': 'b' * 64}] * 60
        code(self, lambda: A.commission_policy(p), 'commission_source_policy_bound')

    def test_policy_bound_is_50000_encoded_bytes(self):
        p = copy.deepcopy(POLICY)
        p['coverage']['source_refs'][0]['path'] = ''
        base = len(A.encoded({**p, 'coverage': {**p['coverage'], 'source_refs': [{**p['coverage']['source_refs'][0], 'path': 'x'}]}}).encode()) - 1
        p['coverage']['source_refs'][0]['path'] = 'x' * (50_000 - base)
        self.assertEqual(len(A.encoded(p).encode()), 50_000)
        self.assertEqual(A.commission_policy(p), p)
        p['coverage']['source_refs'][0]['path'] += 'x'
        code(self, lambda: A.commission_policy(p), 'commission_source_policy_bound')

    def test_provider_flags(self):
        with tempfile.TemporaryDirectory() as d:
            code(self, lambda: A.CommissionProvider(d, POLICY, candidate=1), 'commission_source_candidate_flag')
            code(self, lambda: A.CommissionProvider(d, POLICY, paper_incumbent=1), 'commission_source_paper_incumbent_flag')
            code(self, lambda: A.CommissionProvider(d, POLICY, candidate=True, paper_incumbent=True),
                 'commission_source_paper_incumbent_flag')
            self.assertEqual(A.CommissionProvider(d, POLICY, candidate=True).current_name, 'COMMISSION_CANDIDATE.json')


class Capture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.rows = {}; self.received = {}; self.now = NOW; self.calls = []

        def factory(path, *, credential_identity):
            reader = NS(sources=[])

            def commission(symbol):
                row = self.rows.get(symbol)
                if isinstance(row, Exception):
                    raise row
                self.calls.append(symbol)
                reader.sources.append({'received_at': self.received.get(symbol, '2026-11-15T00:00:00Z'), 'symbol': symbol})
                return {'pair': row if row else symbol[:-4] + '/USDT:USDT', 'sources': list(reader.sources)}
            reader.commission = commission
            return reader
        self.provider = A.CommissionProvider(self.tmp.name, POLICY, reader_factory=factory, clock=lambda: self.now)

    def test_scope_pair_rates_and_time(self):
        out = self.provider.capture(RECORD)
        self.assertEqual(out['obtained_pairs'], PAIRS)
        self.assertEqual(out['packet']['valid_until'], '2026-11-15T01:00:00Z')
        for change in ({'mode': 'PAPER'}, {'account_gate_scope': {**RECORD['account_gate_scope'], 'account_id': 'OTHER'}},
                       {'account_gate_scope': {**RECORD['account_gate_scope'], 'environment': 'DRYRUN'}}):
            with self.subTest(change=sorted(change)):
                code(self, lambda: self.provider.capture({**RECORD, **change}), 'commission_source_account_scope')
        stop = threading.Event(); stop.set()
        code(self, lambda: self.provider.capture(RECORD, stop=stop), 'commission_source_stopped')
        self.rows['ETHUSDT'] = 'BTC/USDT:USDT'
        out = self.provider.capture(RECORD)
        self.assertEqual((out['obtained_pairs'], out['errors']), (['SOL/USDT:USDT'], {'ETH/USDT:USDT': 'commission_source_pair'}))
        self.rows['ETHUSDT'] = ReadError('Not A Code'); self.rows['SOLUSDT'] = ReadError('live_read_network')
        code(self, lambda: self.provider.capture(RECORD), 'commission_source_no_current_rates')
        self.rows.clear()
        self.now = NOW - timedelta(seconds=1)
        code(self, lambda: self.provider.capture(RECORD), 'commission_source_observation_time')
        self.now = NOW + timedelta(seconds=3600)
        code(self, lambda: self.provider.capture(RECORD), 'commission_source_observation_time')
        self.now = NOW + timedelta(seconds=3599)
        self.assertEqual(self.provider.capture(RECORD)['observed_at'], '2026-11-15T00:00:00Z')
        self.received['SOLUSDT'] = '2026-11-15T00:10:00Z'  # validity runs from the oldest rate
        out = self.provider.capture(RECORD)
        self.assertEqual((out['packet']['valid_until'], out['observed_at']), ('2026-11-15T01:00:00Z', '2026-11-15T00:00:00Z'))
        self.now = NOW + timedelta(seconds=599)  # the newest rate must not be in the future either
        code(self, lambda: self.provider.capture(RECORD), 'commission_source_observation_time')
        self.now = NOW + timedelta(seconds=600)
        self.assertEqual(self.provider.capture(RECORD)['observed_at'], '2026-11-15T00:00:00Z')

    def test_error_names_and_capacity(self):
        self.rows['ETHUSDT'] = ReadError('Not A Code')
        self.assertEqual(self.provider.capture(RECORD)['errors'], {'ETH/USDT:USDT': 'ReadError'})
        self.rows.clear()
        big = 'x' * 49_000
        self.rows['ETHUSDT'] = None
        orig = self.provider.reader_factory

        def wide(path, *, credential_identity):
            reader = orig(path, credential_identity=credential_identity)
            inner = reader.commission
            reader.commission = lambda s: {**inner(s), 'sources': [{'received_at': '2026-11-15T00:00:00Z', 'pad': big}]}
            return reader
        policy = copy.deepcopy(POLICY); policy['coverage']['pairs'] = PAIRS + ['BTC/USDT:USDT']
        self.provider = A.CommissionProvider(self.tmp.name, policy, reader_factory=wide, clock=lambda: self.now)
        self.calls.clear()
        code(self, lambda: self.provider.capture(RECORD), 'commission_source_capacity')
        self.assertEqual(self.calls, ['ETHUSDT', 'SOLUSDT'])  # stops at the read that overflows

    def padded(self, pads, policy=POLICY):
        orig = self.provider.reader_factory

        def wide(path, *, credential_identity):
            reader = orig(path, credential_identity=credential_identity)
            inner = reader.commission
            reader.commission = lambda s: {**inner(s), 'sources': [{'received_at': '2026-11-15T00:00:00Z', 'pad': 'x' * pads[s]}]}
            return reader
        return A.CommissionProvider(self.tmp.name, policy, reader_factory=wide, clock=lambda: self.now)

    def test_source_bound_is_50000_encoded_bytes(self):
        # Sources of exactly 50 000 bytes keep reading; one byte more stops at that read.
        two = len(A.encoded([{'received_at': '2026-11-15T00:00:00Z', 'pad': ''}] * 2).encode())
        rest = 50_000 - two - 10
        policy = copy.deepcopy(POLICY); policy['coverage']['pairs'] = PAIRS + ['BTC/USDT:USDT']
        for pad, calls in ((rest, ['ETHUSDT', 'SOLUSDT', 'BTCUSDT']), (rest + 1, ['ETHUSDT', 'SOLUSDT'])):
            with self.subTest(pad=pad - rest):
                self.calls.clear()
                provider = self.padded({'ETHUSDT': 10, 'SOLUSDT': pad, 'BTCUSDT': 0}, policy)
                code(self, lambda: provider.capture(RECORD), 'commission_source_capacity')
                self.assertEqual(self.calls, calls)

    def test_packet_bound_is_50000_encoded_bytes(self):
        probe = self.padded({'ETHUSDT': 0, 'SOLUSDT': 0}).capture(RECORD)
        pad = 50_000 - len(probe['raw'])
        out = self.padded({'ETHUSDT': 0, 'SOLUSDT': pad}).capture(RECORD)
        self.assertEqual(len(out['raw']), 50_000)
        self.assertLessEqual(len(A.encoded(out['packet']['original_sources']).encode()), 50_000)
        code(self, lambda: self.padded({'ETHUSDT': 0, 'SOLUSDT': pad + 1}).capture(RECORD), 'commission_source_capacity')


class SmallHelpers(unittest.TestCase):
    def test_asset_clock_and_source_capacity(self):
        row = {'asset': 'USDT', 'updateTime': 5}
        self.assertEqual(A.asset_clock({'assets': [row, {'asset': 'BNB', 'updateTime': 9}]}), 5)
        for account in (None, {'assets': {}}, {'assets': [row, row]}, {'assets': [{**row, 'updateTime': 0}]},
                        {'assets': [{**row, 'updateTime': True}]}, {'assets': [{**row, 'updateTime': '5'}]}):
            with self.subTest(account=account):
                self.assertIsNone(A.asset_clock(account))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'LATEST.json'
            code(self, lambda: A.save_source(path, 'x' * A.LIVE_SOURCE_BYTES), 'live_source_capacity')
            self.assertFalse(path.exists())
            edge = 'x' * (A.LIVE_SOURCE_BYTES - len(A.encoded('').encode()))
            A.save_source(path, edge)
            self.assertEqual(path.stat().st_size, A.LIVE_SOURCE_BYTES)
            code(self, lambda: A.save_source(Path(d) / 'OVER.json', edge + 'x'), 'live_source_capacity')


class VenueOrderAndFunding(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:'); self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE live_venue_orders_v1(pair TEXT,order_id TEXT,body TEXT NOT NULL,PRIMARY KEY(pair,order_id))')
        self.db.execute('CREATE TABLE live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT NOT NULL,PRIMARY KEY(run_id,trade_id))')

        @contextmanager
        def connect():
            yield self.db
        self.root = NS(consumer=NS(connect=connect), record={'run_id': 'r1'})
        self.replies = {}
        self.reader = NS(sources=[], read=self.read)
        self.native = {'ft_pair': 'ETH/USDT:USDT', 'order_id': 7}
        self.replies['/fapi/v1/order'] = {'orderId': 7, 'symbol': 'ETHUSDT', 'status': 'FILLED', 'executedQty': '2'}
        self.replies['/fapi/v1/userTrades'] = [self.fill(1, '1', 100), self.fill(2, '1', 200)]

    def fill(self, i, qty, t):
        return {'id': i, 'orderId': 7, 'symbol': 'ETHUSDT', 'qty': qty, 'time': t}

    def read(self, path, params):
        self.reader.sources.append(path)
        return copy.deepcopy(self.replies[path])

    def order(self):
        return A.LiveAccountRoot._order(self.root, self.reader, self.native)

    def test_order_binding_and_completeness(self):
        self.assertTrue(self.order()['complete'])
        self.db.execute('DELETE FROM live_venue_orders_v1')
        for name, change, expected in (
                ('order id', lambda: self.replies['/fapi/v1/order'].update(orderId=8), 'live_venue_order_binding'),
                ('order symbol', lambda: self.replies['/fapi/v1/order'].update(symbol='BTCUSDT'), 'live_venue_order_binding'),
                ('order shape', lambda: self.replies.update({'/fapi/v1/order': []}), 'live_venue_order_binding'),
                ('fills shape', lambda: self.replies.update({'/fapi/v1/userTrades': {}}), 'live_venue_fills_schema'),
                ('fills bound', lambda: self.replies.update({'/fapi/v1/userTrades': [self.fill(i, '0', 1) for i in range(1001)]}),
                 'live_venue_fills_schema'),
                ('fill order', lambda: self.replies['/fapi/v1/userTrades'][1].update(orderId=8), 'live_venue_fill_binding'),
                ('fill symbol', lambda: self.replies['/fapi/v1/userTrades'][0].update(symbol='BTCUSDT'), 'live_venue_fill_binding')):
            with self.subTest(name):
                saved = copy.deepcopy(self.replies); change()
                code(self, self.order, expected)
                self.replies = saved
                self.assertIsNone(self.db.execute('SELECT 1 FROM live_venue_orders_v1').fetchone())
        for name, change in (
                ('open order', lambda: self.replies['/fapi/v1/order'].update(status='NEW')),
                ('repeated fill id', lambda: self.replies['/fapi/v1/userTrades'][1].update(id=1)),
                ('quantity short', lambda: self.replies['/fapi/v1/order'].update(executedQty='2.00000002')),
                ('full page', lambda: self.replies.update({'/fapi/v1/userTrades': [self.fill(i, '0.002', 1) for i in range(1000)]}))):
            with self.subTest(name):
                saved = copy.deepcopy(self.replies); change()
                self.db.execute('DELETE FROM live_venue_orders_v1')
                self.assertFalse(self.order()['complete'])
                self.replies = saved
        self.db.execute('DELETE FROM live_venue_orders_v1')
        self.replies['/fapi/v1/order']['executedQty'] = '2.00000001'
        first = self.order(); self.assertTrue(first['complete'])
        self.replies['/fapi/v1/order']['orderId'] = 9  # a complete stored receipt is not read again
        self.assertEqual(self.order(), first)

    def test_fill_ids_must_be_distinct_non_negative_integers(self):
        for ids, complete in (([0, 1], True), ([-1, 1], False), (['1', 2], False), ([True, 2], False), ([1.0, 2], False)):
            with self.subTest(ids=ids):
                self.db.execute('DELETE FROM live_venue_orders_v1')
                self.replies['/fapi/v1/userTrades'] = [self.fill(ids[0], '1', 100), self.fill(ids[1], '1', 200)]
                self.assertIs(self.order()['complete'], complete)

    def test_an_incomplete_stored_receipt_is_read_again(self):
        self.replies['/fapi/v1/order']['status'] = 'NEW'
        self.assertFalse(self.order()['complete'])
        self.replies['/fapi/v1/order']['status'] = 'FILLED'
        self.assertTrue(self.order()['complete'])
        self.assertEqual(self.reader.sources.count('/fapi/v1/order'), 2)

    def test_funding_binding(self):
        orders = [{'complete': True, 'fills': [self.fill(1, '1', 100), self.fill(2, '1', 200)]}]
        trade = {'id': 3, 'pair': 'ETH/USDT:USDT', 'funding_fees': '-0.5'}
        income = {'symbol': 'ETHUSDT', 'incomeType': 'FUNDING_FEE', 'asset': 'USDT', 'income': '-0.5', 'time': 150}
        funding = lambda: A.LiveAccountRoot._funding(self.root, self.reader, trade, orders)
        for name, change in (('symbol', {'symbol': 'BTCUSDT'}), ('type', {'incomeType': 'COMMISSION'}),
                             ('asset', {'asset': 'BNB'}), ('before', {'time': 99}), ('after', {'time': 201})):
            with self.subTest(name):
                self.replies['/fapi/v1/income'] = [{**income, **change}]
                code(self, funding, 'live_funding_binding')
        self.replies['/fapi/v1/income'] = [{**income, 'income': '-0.0005'}] * 1000  # a full page may hide more
        self.assertIsNone(funding())
        self.replies['/fapi/v1/income'] = [{**income, 'income': '-0.4'}]
        self.assertIsNone(funding())
        self.replies['/fapi/v1/income'] = [income]
        self.assertIsNone(A.LiveAccountRoot._funding(self.root, self.reader, trade, [{**orders[0], 'complete': False}]))
        for edge in (100, 200):
            with self.subTest(edge=edge):
                self.replies['/fapi/v1/income'] = [{**income, 'time': edge}]
                self.db.execute('DELETE FROM live_funding_v1')
                value = funding()
                self.assertEqual((value['amount'], value['start_time'], value['end_time']), ('-0.5', 100, 200))
        for native, kept in (('-0.50000001', True), ('-0.49999999', True), ('-0.50000002', False)):
            with self.subTest(native=native):
                self.replies['/fapi/v1/income'] = [income]
                self.db.execute('DELETE FROM live_funding_v1')
                value = A.LiveAccountRoot._funding(self.root, self.reader, {**trade, 'funding_fees': native}, orders)
                self.assertIs(value is not None, kept)


if __name__ == '__main__':
    unittest.main()
