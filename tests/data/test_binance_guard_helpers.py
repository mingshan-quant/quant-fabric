"""Binance public-request guard: the small rules under the reservations.

These helpers decide which host and route a URL belongs to, how much of a
published endpoint quota is in use, how long to wait after a Retry-After or a
failed recovery probe, and what is kept from response headers.  The tests call
them on plain dictionaries; the one test that touches files uses a private
temporary folder, and nothing reads the network or real ledgers.
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    from qf.data import binance_rate_limit_guard as G
except ImportError:
    for _parent in Path(__file__).resolve().parents:
        if (_parent / 'runtime/hub/binance_rate_limit_guard.py').is_file():
            sys.path.insert(0, str(_parent / 'runtime/hub'))
            break
    import binance_rate_limit_guard as G

NOW = 1_793_491_230_000
OI = '/futures/data/openInterestHist'
BASIS = '/futures/data/basis'


class Clock(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(G, '_now_ms', return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)


class Error(unittest.TestCase):
    def test_facts_and_label(self):
        error = G.GuardedRequestError('C', 'R', status=429, body='b' * 1200, headers={'Retry-After': 3},
                                      retry_at_ms=5, response_observed=1, scope='S', endpoint_family='F')
        self.assertEqual((error.category, error.reason, error.status, error.body, error.headers, error.retry_at_ms,
                          error.response_observed, error.scope, error.endpoint_family),
                         ('C', 'R', 429, 'b' * 1000, {'retry-after': '3'}, 5, True, 'S', 'F'))
        self.assertEqual(str(error), 'http_429:C:R')
        self.assertIsInstance(error, RuntimeError)
        self.assertIs(error.response_observed, True)
        self.assertIs(G.GuardedRequestError('C', 'R', response_observed=0).response_observed, False)

    def test_defaults_and_cut_label(self):
        error = G.GuardedRequestError('C', 'r' * 700, body=None)
        self.assertEqual((error.status, error.body, error.headers, error.retry_at_ms, error.response_observed,
                          error.scope, error.endpoint_family), (None, '', {}, None, False, None, None))
        self.assertEqual(str(error), ('C:' + 'r' * 700)[:600])
        self.assertEqual(str(G.GuardedRequestError('C', 'R', status=0)), 'http_0:C:R')


class Names(Clock):
    def test_iso_time(self):
        self.assertEqual(G._iso(1_000), '1970-01-01T00:00:01+00:00')
        self.assertEqual(G._iso(), G._iso(NOW))
        self.assertEqual(G._iso(0), G._iso(NOW))
        self.assertEqual(G._iso(NOW), '2026-11-01T00:00:30+00:00')

    def test_host_route_and_url_key(self):
        self.assertEqual(G._host('https://FAPI.Binance.com:443/fapi/v1/time?x=1'), 'fapi.binance.com')
        self.assertEqual(G._host('not a url'), 'unknown')
        self.assertEqual(G._route_key('https://h/fapi/v1/klines?symbol=X#y'), '/fapi/v1/klines')
        self.assertEqual(G._route_key('https://h'), '/')
        self.assertEqual(G._route_key('https://h?x=1'), '/')
        key = G._url_key('https://h/a?b=1')
        self.assertEqual((len(key), key == G._url_key('https://h/a?b=1'), key == G._url_key('https://h/a?b=2')),
                         (64, True, False))
        self.assertEqual(G._url_key(''), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')

    def test_safe_probe_routes(self):
        self.assertEqual([G._safe_host_probe(r) for r in ('/fapi/v1/time', '/fapi/v1/exchangeInfo',
                                                          '/fapi/v1/klines', '/api/v3/time', '')],
                         [True, True, False, False, False])


class Fallback(unittest.TestCase):
    def limit(self, host, value=None):
        env = {} if value is None else {'QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE': value}
        with mock.patch.dict(os.environ, env, clear=False):
            if value is None:
                os.environ.pop('QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE', None)
            return G._fallback_limit(host)

    def test_defaults_by_host(self):
        self.assertEqual((self.limit('fapi.binance.com'), self.limit('api.binance.com'), self.limit('x')),
                         (60, 120, 120))

    def test_a_positive_setting_wins(self):
        self.assertEqual((self.limit('fapi.binance.com', '7'), self.limit('x', '1')), (7, 1))

    def test_bad_settings_are_ignored(self):
        for value in ('0', '-5', 'many', '', '1.5'):
            with self.subTest(value=value):
                self.assertEqual(self.limit('fapi.binance.com', value), 60)


class Shapes(unittest.TestCase):
    CIRCUIT = {'state': 'closed', 'ban_until_ms': 0, 'ban_streak': 0, 'probe_in_flight': False,
               'next_safe_probe_at_ms': 0, 'safe_probe_failure_streak': 0, 'last_safe_probe_at_ms': 0,
               'last_safe_probe_result': None}
    ROUTE = {'last_request_at_ms': 0, 'last_success_at_ms': 0, 'transient_until_ms': 0, 'transient_streak': 0,
             'last_category': None, 'counters': {}, 'rate_limit_streak': 0, 'rate_limit_until_ms': 0,
             'rate_limit_grace_until_ms': 0}

    def test_a_new_host(self):
        with mock.patch.object(G, '_fallback_limit', return_value=33) as fallback:
            host = G._new_host_state('h')
        fallback.assert_called_once_with('h')
        self.assertEqual(host, {
            'host': 'h', 'fallback_soft_limit_per_minute': 33,
            'limit_basis': 'local_conservative_fallback_until_exchange_observation', 'dynamic_limits': [],
            'current_window_start_ms': 0, 'reserved_weight': 0, 'inflight': 0, 'last_used_weight': {},
            'last_response_headers': {}, 'last_response_at': None, 'throttle_until_ms': 0, 'throttle_streak': 0,
            'circuit': self.CIRCUIT, 'counters': {}, 'routes': {}, 'quota_buckets': {},
            'last_rate_limit_observation': None})
        self.assertIsNot(G._new_host_state('h')['circuit'], G._new_host_state('h')['circuit'])

    def test_circuit_defaults_fill_only_missing_keys(self):
        host = {}
        self.assertEqual(G._circuit_state(host), self.CIRCUIT)
        self.assertIs(G._circuit_state(host), host['circuit'])
        host = {'circuit': {'state': 'open', 'ban_streak': 4, 'extra': 1}}
        self.assertEqual(G._circuit_state(host), dict(self.CIRCUIT, state='open', ban_streak=4, extra=1))

    def test_host_state_creates_or_repairs(self):
        state = {}
        host = G._host_state(state, 'h')
        self.assertIs(state['hosts']['h'], host)
        self.assertEqual(host['host'], 'h')
        state = {'hosts': {'h': 'broken'}}
        self.assertEqual(G._host_state(state, 'h')['inflight'], 0)
        state = {'hosts': {'h': {'inflight': 2}}}
        self.assertEqual(G._host_state(state, 'h'), {
            'inflight': 2, 'routes': {}, 'counters': {}, 'quota_buckets': {}, 'last_rate_limit_observation': None,
            'circuit': self.CIRCUIT})
        state = {'hosts': {'h': {'routes': {'r': 1}, 'counters': {'c': 1}, 'quota_buckets': {'q': 1},
                                 'last_rate_limit_observation': 'o'}}}
        host = G._host_state(state, 'h')
        self.assertEqual((host['routes'], host['counters'], host['quota_buckets'],
                          host['last_rate_limit_observation']), ({'r': 1}, {'c': 1}, {'q': 1}, 'o'))

    def test_route_state_creates_or_repairs(self):
        host = {}
        route = G._route_state(host, '/r')
        self.assertEqual(route, self.ROUTE)
        self.assertIs(host['routes']['/r'], route)
        host = {'routes': {'/r': 'broken', '/s': {'transient_streak': 3}}}
        self.assertEqual(G._route_state(host, '/r'), self.ROUTE)
        self.assertEqual(G._route_state(host, '/s'), {'transient_streak': 3, 'rate_limit_streak': 0,
                                                     'rate_limit_until_ms': 0, 'rate_limit_grace_until_ms': 0})
        host = {'routes': {'/r': {'rate_limit_streak': 2, 'rate_limit_until_ms': 5,
                                  'rate_limit_grace_until_ms': 9}}}
        self.assertEqual(G._route_state(host, '/r'), {'rate_limit_streak': 2, 'rate_limit_until_ms': 5,
                                                     'rate_limit_grace_until_ms': 9})


class Families(Clock):
    def test_family_by_exact_path(self):
        self.assertEqual(G._endpoint_family(OI), 'futures_data_open_interest_hist')
        self.assertEqual(G._endpoint_family('/futures/data/takerlongshortRatio'), 'futures_data_taker_buy_sell')
        self.assertEqual(G._endpoint_family(BASIS), 'futures_data_basis')
        for route in (OI + '/', '/futures/data/Basis', '/fapi/v1/klines', ''):
            with self.subTest(route=route):
                self.assertIsNone(G._endpoint_family(route))

    def test_policy_is_a_copy(self):
        self.assertIsNone(G._endpoint_policy(None))
        self.assertIsNone(G._endpoint_policy(''))
        self.assertIsNone(G._endpoint_policy('nope'))
        policy = G._endpoint_policy('futures_data_basis')
        self.assertEqual(policy, G.ENDPOINT_FAMILY_POLICIES['futures_data_basis'])
        policy['limit'] = 99
        self.assertEqual(G.ENDPOINT_FAMILY_POLICIES['futures_data_basis']['limit'], 4)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'odd': 'not a dict'}):
            self.assertIsNone(G._endpoint_policy('odd'))

    def test_request_weight(self):
        self.assertEqual(G._request_weight('https://h' + OI + '?x=1', 9), 0)
        self.assertEqual(G._request_weight('https://h/fapi/v1/klines', 9), 9)
        self.assertEqual(G._request_weight('https://h/fapi/v1/klines', -3), 0)
        self.assertEqual(G._request_weight('https://h/fapi/v1/klines', '4'), 4)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_basis'], {'request_weight': 2}):
            self.assertEqual(G._request_weight('https://h' + BASIS, 7), 7)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_basis'], {'request_weight': None}):
            self.assertEqual(G._request_weight('https://h' + BASIS, 7), 7)

    def test_apply_policy_copies_only_declared_fields(self):
        keys = ('path', 'scope', 'limit', 'external_limit', 'limit_kind', 'window_ms', 'headroom_ratio',
                'request_weight', 'limit_basis', 'source_url')
        policy = {key: key.upper() for key in keys}
        policy.update(family='F', requests=['x'], other=1)
        bucket = {'requests': [1], 'last_rejection': 'kept', 'limit': 'old'}
        G._apply_quota_policy(bucket, policy)
        self.assertEqual(bucket, dict({key: key.upper() for key in keys}, requests=[1], last_rejection='kept'))
        bucket = {'limit': 'old', 'scope': 's'}
        G._apply_quota_policy(bucket, {'limit': None})
        self.assertEqual(bucket, {'limit': None, 'scope': 's'})

    def test_a_new_bucket_for_a_known_family(self):
        host = {}
        bucket = G._quota_bucket(host, 'futures_data_basis')
        self.assertIs(host['quota_buckets']['futures_data_basis'], bucket)
        policy = G.ENDPOINT_FAMILY_POLICIES['futures_data_basis']
        expected = {key: policy[key] for key in ('path', 'scope', 'limit', 'external_limit', 'limit_kind',
                                                 'window_ms', 'headroom_ratio', 'request_weight', 'limit_basis',
                                                 'source_url')}
        expected.update(family='futures_data_basis', coverage_started_at=G._iso(NOW), requests=[],
                        last_rejection=None)
        self.assertEqual(bucket, expected)

    def test_a_new_bucket_for_an_unknown_family(self):
        self.assertEqual(G._quota_bucket({}, 'mine'), {
            'family': 'mine', 'path': None, 'scope': 'ip', 'limit': None, 'external_limit': None,
            'limit_kind': 'configured_policy', 'window_ms': None, 'headroom_ratio': G.HEADROOM_RATIO,
            'request_weight': None, 'limit_basis': None, 'source_url': None, 'coverage_started_at': G._iso(NOW),
            'requests': [], 'last_rejection': None})
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'mine': {'limit': 5}}):
            self.assertEqual(G._quota_bucket({}, 'mine')['external_limit'], 5)

    def test_an_old_bucket_is_refreshed_and_repaired(self):
        host = {'quota_buckets': {'futures_data_basis': {'limit': 99, 'requests': ['r'], 'extra': 1},
                                  'mine': {'limit': 3}}}
        bucket = G._quota_bucket(host, 'futures_data_basis')
        self.assertEqual((bucket['limit'], bucket['requests'], bucket['extra'], bucket['coverage_started_at']),
                         (4, ['r'], 1, G._iso(NOW)))
        self.assertEqual(G._quota_bucket(host, 'mine'), {'limit': 3, 'requests': [],
                                                         'coverage_started_at': G._iso(NOW)})
        host = {'quota_buckets': {'mine': 'broken'}}
        self.assertEqual(G._quota_bucket(host, 'mine')['family'], 'mine')
        host = {'quota_buckets': {'mine': {'coverage_started_at': 'then'}}}
        self.assertEqual(G._quota_bucket(host, 'mine')['coverage_started_at'], 'then')

    def test_reconcile_refreshes_known_families_only(self):
        state = {'hosts': {
            'a': {'quota_buckets': {'futures_data_basis': {'limit': 99, 'requests': [1]}, 'mine': {'limit': 7},
                                    'futures_data_taker_buy_sell': 'broken'}},
            'b': 'broken', 'c': {'quota_buckets': 'broken'}, 'd': {}, 'e': {'quota_buckets': None}}}
        G._reconcile_quota_policies(state)
        buckets = state['hosts']['a']['quota_buckets']
        self.assertEqual((buckets['futures_data_basis']['limit'], buckets['futures_data_basis']['requests'],
                          buckets['futures_data_basis']['limit_kind']),
                         (4, [1], 'local_fail_closed_unknown_quota_cap'))
        self.assertEqual((buckets['mine'], buckets['futures_data_taker_buy_sell']), ({'limit': 7}, 'broken'))
        self.assertEqual((state['hosts']['b'], state['hosts']['c'], state['hosts']['d']),
                         ('broken', {'quota_buckets': 'broken'}, {}))
        extra = dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_basis'], family='other', requests=['p'], note=1)
        state = {'hosts': {'a': {'quota_buckets': {'futures_data_basis': {'requests': [1]}}}}}
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'futures_data_basis': extra}):
            G._reconcile_quota_policies(state)
        bucket = state['hosts']['a']['quota_buckets']['futures_data_basis']
        self.assertEqual((bucket['requests'], 'family' in bucket, 'note' in bucket, bucket['limit']),
                         ([1], False, False, 4))
        for empty in ({}, {'hosts': None}):
            with self.subTest(state=empty):
                G._reconcile_quota_policies(empty)


class Quota(unittest.TestCase):
    def bucket(self, *ages, window=1_000):
        return {'window_ms': window, 'requests': [{'at_ms': NOW - age} for age in ages]}

    def test_prune_keeps_requests_inside_the_window(self):
        bucket = self.bucket(1_000, 999, 0, -5)
        bucket['requests'] += ['junk', {'at_ms': None}, {}]
        G._prune_quota_bucket(bucket, NOW)
        self.assertEqual(bucket['requests'], [{'at_ms': NOW - 999}, {'at_ms': NOW}, {'at_ms': NOW + 5}])

    def test_prune_needs_a_window(self):
        for window in (0, None, -1):
            with self.subTest(window=window):
                bucket = self.bucket(10**9, window=window)
                G._prune_quota_bucket(bucket, NOW)
                self.assertEqual(len(bucket['requests']), 1)
        bucket = {'window_ms': 5}
        G._prune_quota_bucket(bucket, NOW)
        self.assertEqual(bucket['requests'], [])

    def test_prune_keeps_the_newest_up_to_the_cap(self):
        with mock.patch.object(G, 'QUOTA_EVENT_LIMIT', 2):
            bucket = self.bucket(3, 2, 1)
            G._prune_quota_bucket(bucket, NOW)
            self.assertEqual(bucket['requests'], [{'at_ms': NOW - 2}, {'at_ms': NOW - 1}])
            bucket = self.bucket(2, 1)
            G._prune_quota_bucket(bucket, NOW)
            self.assertEqual(len(bucket['requests']), 2)

    def test_record_and_usage(self):
        bucket = self.bucket(1_000, 10)
        G._record_quota_request(bucket, now_ms=NOW, producer='p', route='/r')
        self.assertEqual(bucket['requests'], [{'at_ms': NOW - 10}, {'at_ms': NOW, 'producer': 'p', 'route': '/r'}])
        self.assertEqual(G._quota_usage(bucket, NOW), 2)
        self.assertEqual(G._quota_usage(bucket, NOW + 990), 1)
        self.assertEqual(G._quota_usage({'window_ms': 0}, NOW), 0)
        self.assertEqual(G._quota_usage({'window_ms': 0, 'requests': None}, NOW), 0)

    def test_record_trims_to_the_cap(self):
        with mock.patch.object(G, 'QUOTA_EVENT_LIMIT', 2):
            bucket = self.bucket(2, 1, window=0)
            G._record_quota_request(bucket, now_ms=NOW, producer='p', route='/r')
            self.assertEqual([item['at_ms'] for item in bucket['requests']], [NOW - 1, NOW])


class Probe(Clock):
    def test_backoff_doubles_from_ten_minutes_to_an_hour(self):
        self.assertEqual([G._safe_probe_backoff_ms(n) for n in (-1, 0, 1, 2, 3, 4, 5, 50)],
                         [600_000, 600_000, 600_000, 1_200_000, 2_400_000, 3_600_000, 3_600_000, 3_600_000])
        with mock.patch.object(G, 'SAFE_PROBE_FAILURE_BACKOFF_MAX_SECONDS', 10**9):
            self.assertEqual([G._safe_probe_backoff_ms(n) for n in (6, 7, 8, 9)],
                             [19_200_000, 38_400_000, 38_400_000, 38_400_000])

    def test_a_failed_probe(self):
        circuit = {'probe_in_flight': True, 'safe_probe_failure_streak': 1}
        result = G._safe_probe_failed(circuit, now_ms=NOW, category='TCP', detail='d' * 300)
        self.assertEqual(circuit, {
            'probe_in_flight': False, 'safe_probe_failure_streak': 2, 'next_safe_probe_at_ms': NOW + 1_200_000,
            'last_safe_probe_at_ms': NOW, 'last_safe_probe_result': {
                'at': G._iso(NOW), 'category': 'TCP', 'outcome': 'FAILED_OR_DEFERRED',
                'retry_at_ms': NOW + 1_200_000, 'detail': 'd' * 240}})
        self.assertIs(result, circuit['last_safe_probe_result'])

    def test_a_later_retry_time_wins(self):
        circuit = {}
        G._safe_probe_failed(circuit, now_ms=NOW, category='X', retry_at_ms=NOW + 600_001)
        self.assertEqual((circuit['safe_probe_failure_streak'], circuit['next_safe_probe_at_ms'],
                          circuit['last_safe_probe_result']['detail']), (1, NOW + 600_001, None))
        circuit = {'safe_probe_failure_streak': None}
        G._safe_probe_failed(circuit, now_ms=NOW, category='X', retry_at_ms=NOW + 5, detail='')
        self.assertEqual((circuit['safe_probe_failure_streak'], circuit['next_safe_probe_at_ms'],
                          circuit['last_safe_probe_result']['detail']), (1, NOW + 600_000, None))

    def test_a_recovered_probe(self):
        circuit = {'probe_in_flight': True, 'next_safe_probe_at_ms': 9, 'safe_probe_failure_streak': 3, 'x': 1}
        result = G._safe_probe_recovered(circuit, now_ms=NOW, status='200')
        self.assertEqual(circuit, {
            'probe_in_flight': False, 'next_safe_probe_at_ms': 0, 'safe_probe_failure_streak': 0,
            'last_safe_probe_at_ms': NOW, 'x': 1, 'last_safe_probe_result': {
                'at': G._iso(NOW), 'category': 'SAFE_PROBE_RECOVERED', 'outcome': 'RECOVERED', 'status': 200,
                'retry_at_ms': None}})
        self.assertIs(result, circuit['last_safe_probe_result'])


class Records(unittest.TestCase):
    def test_counter(self):
        host = {}
        G._counter(host, 'A')
        G._counter(host, 'A')
        G._counter(host, 'B')
        self.assertEqual(host, {'counters': {'A': 2, 'B': 1}})
        host = {'counters': {'A': None}}
        G._counter(host, 'A')
        self.assertEqual(host['counters'], {'A': 1})

    def test_events_keep_the_newest(self):
        state = {}
        with mock.patch.object(G, 'EVENT_LIMIT', 2):
            for n in range(4):
                G._event(state, {'n': n})
            self.assertEqual(state['events'], [{'n': 2}, {'n': 3}])
            G._event({'events': [{'n': 0}]}, {'n': 1})

    def test_release(self):
        state = {'reservations': {'r': {'host': 'h', 'weight': 3}, 's': {'host': 'h'}, 't': 'broken'},
                 'hosts': {'h': {'inflight': 2, 'reserved_weight': 4}}}
        self.assertEqual(G._release(state, 'r'), {'host': 'h', 'weight': 3})
        host = state['hosts']['h']
        self.assertEqual((host['inflight'], host['reserved_weight']), (1, 1))
        self.assertEqual(G._release(state, 's'), {'host': 'h'})
        self.assertEqual((host['inflight'], host['reserved_weight']), (0, 0))
        state['reservations']['u'] = {'host': 'h', 'weight': 0}
        host['reserved_weight'] = 3
        G._release(state, 'u')
        self.assertEqual((host['inflight'], host['reserved_weight']), (0, 3))
        host['reserved_weight'] = 0
        self.assertIsNone(G._release(state, 't'))
        self.assertNotIn('t', state['reservations'])
        for missing in (None, '', 'gone'):
            with self.subTest(reservation=missing):
                self.assertIsNone(G._release(state, missing))
        self.assertEqual(state['reservations'], {})

    def test_no_reservation_id_touches_nothing(self):
        for missing in (None, ''):
            with self.subTest(reservation=missing):
                state = {}
                self.assertIsNone(G._release(state, missing))
                self.assertEqual(state, {})
                state = {'reservations': {'': {'host': 'h'}}}
                self.assertIsNone(G._release(state, missing))
                self.assertEqual(state, {'reservations': {'': {'host': 'h'}}})

    def test_release_without_a_host_uses_unknown(self):
        state = {'reservations': {'r': {'weight': 2}}}
        G._release(state, 'r')
        self.assertEqual((state['hosts']['unknown']['inflight'], state['hosts']['unknown']['reserved_weight']),
                         (0, 0))
        state = {'reservations': {'r': {'host': 'h', 'weight': 2}},
                 'hosts': {'h': {'inflight': None, 'reserved_weight': None}}}
        G._release(state, 'r')
        self.assertEqual((state['hosts']['h']['inflight'], state['hosts']['h']['reserved_weight']), (0, 0))


class Headers(unittest.TestCase):
    def test_headers_lowercase_from_any_mapping(self):
        class Items:
            def items(self):
                return [('A-B', 1), ('C', 'x')]
        self.assertEqual(G._headers(Items()), {'a-b': '1', 'c': 'x'})
        self.assertEqual(G._headers({'X': 2}), {'x': '2'})
        self.assertEqual(G._headers(None), {})

    def test_selected_headers(self):
        headers = {'retry-after': '1', 'server': 's', 'via': 'v', 'date': 'd', 'x-mbx-used-weight-1m': '3',
                   'x-mbx-used-weight-': '4', 'x-mbx-order-count-1m': '5', 'content-type': 'c', 'Server': 'S'}
        self.assertEqual(G._selected_headers(headers), {
            'retry-after': '1', 'server': 's', 'via': 'v', 'date': 'd', 'x-mbx-used-weight-1m': '3',
            'x-mbx-used-weight-': '4'})

    def test_retry_after_in_seconds(self):
        cases = (({'retry-after': '7'}, NOW + 7_000), ({'retry-after': ' 2.9 '}, NOW + 2_000),
                 ({'retry-after': '-4'}, NOW), ({'retry-after': '0'}, NOW))
        for headers, expected in cases:
            with self.subTest(headers=headers):
                self.assertEqual(G._retry_after_ms(headers, NOW, 30), expected)

    def test_retry_after_as_a_date(self):
        cases = (('Sun, 01 Nov 2026 00:01:00 GMT', NOW + 30_000), ('Sun, 01 Nov 2026 00:01:00', NOW + 30_000),
                 ('Sun, 01 Nov 2026 01:01:00 +0100', NOW + 30_000), ('Sun, 01 Nov 2026 00:01:00 +0100', NOW),
                 ('Sun, 01 Nov 2026 00:00:00 GMT', NOW))
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(G._retry_after_ms({'retry-after': value}, NOW, 30), expected)

    def test_a_date_without_a_zone_is_utc_on_any_machine(self):
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'Asia/Tokyo'
        time.tzset()
        try:
            self.assertEqual(G._retry_after_ms({'retry-after': 'Sun, 01 Nov 2026 00:01:00'}, NOW, 30), NOW + 30_000)
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()

    def test_missing_or_unreadable_retry_after_uses_the_fallback(self):
        for headers in ({}, {'retry-after': ''}, {'retry-after': '  '}, {'retry-after': None},
                        {'retry-after': 'soon'}):
            with self.subTest(headers=headers):
                self.assertEqual(G._retry_after_ms(headers, NOW, 30), NOW + 30_000)
        self.assertEqual(G._retry_after_ms({}, NOW, 0), NOW + 1_000)
        self.assertEqual(G._retry_after_ms({}, NOW, -9), NOW + 1_000)

    def test_ban_time_in_the_body(self):
        cases = (('Way too much request weight used; IP banned until 1793491290000.', 1793491290000),
                 ('ip BANNED UNTIL   1793491290', 1793491290000), ('banned until 9999999999', 9999999999000),
                 ('banned until 10000000000', 10000000000), ('banned until 123456789', None),
                 ('banned until 12345678901234567', 1234567890123456), ('banned until soon', None), ('', None))
        for body, expected in cases:
            with self.subTest(body=body):
                self.assertEqual(G._banned_until_ms(body), expected)
        self.assertIsNone(G._banned_until_ms(None))

    def test_used_weights(self):
        headers = {'x-mbx-used-weight-1m': '12', 'X-MBX-USED-WEIGHT-1S': '3.7', 'x-mbx-used-weight-10m': 'bad',
                   'x-mbx-used-weight-m': '1', 'x-mbx-used-weight-1': '1', 'x-mbx-used-weight-1m-x': '1',
                   'x-mbx-order-count-1m': '1'}
        self.assertEqual(G._used_weights(headers), {'1m': 12, '1s': 3})


class Limits(unittest.TestCase):
    def test_interval_lengths(self):
        cases = (((1, 'MINUTE'), 60_000), ((2, 'second'), 2_000), (('3', 'HOUR'), 10_800_000),
                 ((1, 'DAY'), 86_400_000), ((1, 'WEEK'), None), ((0, 'MINUTE'), None), ((-1, 'MINUTE'), None),
                 (('x', 'MINUTE'), None), ((None, 'MINUTE'), None), ((1, None), None), ((1, ''), None))
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(G._interval_ms(*args), expected)

    @staticmethod
    def row(limit, number=1, interval='MINUTE', kind='REQUEST_WEIGHT'):
        return {'rateLimitType': kind, 'intervalNum': number, 'interval': interval, 'limit': limit}

    def test_the_shortest_request_weight_window_must_be_a_minute(self):
        cases = (
            ([self.row(2400)], (2400, 'exchange_info')),
            ([self.row(5000, 5), self.row(2400), self.row(9, 1, 'MINUTE', 'ORDERS')], (2400, 'exchange_info')),
            ([self.row(2400), self.row(1200)], (1200, 'exchange_info')),
            ([self.row(100, 10, 'SECOND'), self.row(2400)], (77, 'local_conservative_fallback')),
            ([self.row(2400, 1, 'HOUR')], (77, 'local_conservative_fallback')),
            ([self.row(0), self.row(-1), self.row('2400'), self.row(True, 1, 'WEEK')],
             (77, 'local_conservative_fallback')),
            ([self.row(2400, 0)], (77, 'local_conservative_fallback')),
            ([], (77, 'local_conservative_fallback')),
        )
        for rows, expected in cases:
            with self.subTest(rows=rows):
                self.assertEqual(G._effective_limit({'dynamic_limits': rows, 'fallback_soft_limit_per_minute': 77}),
                                 expected)

    def test_fallback_without_a_number(self):
        for host in ({}, {'dynamic_limits': None, 'fallback_soft_limit_per_minute': 0}):
            with self.subTest(host=host):
                self.assertEqual(G._effective_limit(host), (60, 'local_conservative_fallback'))


class Stored(Clock):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'state.json'
        patcher = mock.patch.object(G, 'STATE_PATH', self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_broken_or_unknown_state_starts_fresh(self):
        fresh = {'schema_version': G.SCHEMA_VERSION, 'scope': 'hub_host_egress_shared', 'created_at': G._iso(NOW),
                 'updated_at': G._iso(NOW), 'hosts': {}, 'reservations': {}, 'recent_requests': {}, 'events': [],
                 'legacy_seeded': False}
        self.assertEqual(G._read_state(), fresh)
        for text in ('{', '[]', json.dumps({'schema_version': 'other', 'hosts': {'h': {}}}), json.dumps({})):
            with self.subTest(text=text):
                self.path.write_text(text)
                self.assertEqual(G._read_state(), fresh)

    def test_current_state_is_filled_in(self):
        self.path.write_text(json.dumps({'schema_version': G.SCHEMA_VERSION, 'events': [1],
                                         'hosts': {'h': {'inflight': 1}, 'bad': 'x'}}))
        self.assertEqual(G._read_state(), {
            'schema_version': G.SCHEMA_VERSION, 'events': [1], 'reservations': {}, 'recent_requests': {},
            'hosts': {'h': {'inflight': 1, 'quota_buckets': {}, 'last_rate_limit_observation': None}, 'bad': 'x'}})

    def test_old_state_is_migrated(self):
        self.path.write_text(json.dumps({'schema_version': G.LEGACY_SCHEMA_VERSION, 'hosts': {
            'h': {'quota_buckets': {'q': 1}, 'last_rate_limit_observation': 'o'}}, 'reservations': {'r': 1}}))
        self.assertEqual(G._read_state(), {
            'schema_version': G.SCHEMA_VERSION, 'migrated_from': G.LEGACY_SCHEMA_VERSION,
            'hosts': {'h': {'quota_buckets': {'q': 1}, 'last_rate_limit_observation': 'o'}},
            'reservations': {'r': 1}, 'recent_requests': {}, 'events': []})

    def test_atomic_write_leaves_only_the_file(self):
        target = self.path.parent / 'deep' / 'out.json'
        G._atomic_write(target, {'b': 1, 'a': 'é'})
        self.assertEqual(target.read_text(encoding='utf-8'), '{\n  "a": "é",\n  "b": 1\n}\n')
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ['out.json'])

    def test_a_failed_write_leaves_no_temporary_file(self):
        target = self.path.parent / 'out.json'
        target.write_text('old')
        with self.assertRaises(TypeError):
            G._atomic_write(target, {'a': object()})
        self.assertEqual(target.read_text(), 'old')
        self.assertEqual(sorted(p.name for p in target.parent.iterdir()), ['out.json'])


if __name__ == '__main__':
    unittest.main()
