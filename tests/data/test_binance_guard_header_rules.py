"""Binance public-request guard: header, limit and back-off rules.

These pure helpers decide how long the shared guard waits after a 429/418,
how much weight a request costs, which exchange limit applies and how the
safe-probe back-off grows.  Nothing here opens the state file, takes the lock
or touches the network: every helper is called with plain dictionaries.
"""
import email.message
import email.utils
import os
import socket
import ssl
import sys
import unittest
import urllib.error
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

NOW = 1_793_491_200_000  # 2026-11-01T00:00:00Z in ms
FAPI = 'https://fapi.binance.com'


class RetryAfter(unittest.TestCase):
    def test_seconds_are_added_to_now(self):
        self.assertEqual(G._retry_after_ms({'retry-after': '30'}, NOW, 5), NOW + 30_000)
        self.assertEqual(G._retry_after_ms({'retry-after': ' 7 '}, NOW, 5), NOW + 7_000)

    def test_fractional_seconds_are_truncated(self):
        self.assertEqual(G._retry_after_ms({'retry-after': '2.9'}, NOW, 5), NOW + 2_000)

    def test_negative_seconds_never_move_before_now(self):
        self.assertEqual(G._retry_after_ms({'retry-after': '-30'}, NOW, 5), NOW)
        self.assertEqual(G._retry_after_ms({'retry-after': '0'}, NOW, 5), NOW)

    def test_http_date_is_used_as_an_absolute_time(self):
        later = email.utils.formatdate((NOW + 90_000) / 1000, usegmt=True)
        self.assertEqual(G._retry_after_ms({'retry-after': later}, NOW, 5), NOW + 90_000)

    def test_http_date_in_the_past_waits_until_now(self):
        earlier = email.utils.formatdate((NOW - 90_000) / 1000, usegmt=True)
        self.assertEqual(G._retry_after_ms({'retry-after': earlier}, NOW, 5), NOW)

    def test_http_date_without_zone_is_read_as_utc(self):
        self.assertEqual(G._retry_after_ms({'retry-after': 'Sun, 01 Nov 2026 00:01:00 -0000'}, NOW, 5), NOW + 60_000)

    def test_http_date_with_an_offset_keeps_its_zone(self):
        self.assertEqual(G._retry_after_ms({'retry-after': 'Sun, 01 Nov 2026 09:02:00 +0900'}, NOW, 5), NOW + 120_000)

    def test_missing_or_unreadable_value_uses_the_fallback(self):
        for headers in ({}, {'retry-after': ''}, {'retry-after': '   '}, {'retry-after': 'soon'}, {'retry-after': None}):
            with self.subTest(headers=headers):
                self.assertEqual(G._retry_after_ms(headers, NOW, 5), NOW + 5_000)

    def test_fallback_is_at_least_one_second(self):
        for fallback in (0, -10):
            with self.subTest(fallback=fallback):
                self.assertEqual(G._retry_after_ms({}, NOW, fallback), NOW + 1_000)
        self.assertEqual(G._retry_after_ms({}, NOW, 1), NOW + 1_000)
        self.assertEqual(G._retry_after_ms({}, NOW, 2), NOW + 2_000)


class BannedUntil(unittest.TestCase):
    def test_millisecond_stamp_is_kept(self):
        self.assertEqual(G._banned_until_ms('Way too much request weight used; IP banned until 1793491260000.'),
                         1_793_491_260_000)

    def test_second_stamp_is_scaled(self):
        self.assertEqual(G._banned_until_ms('banned until 1793491260'), 1_793_491_260_000)

    def test_scaling_boundary(self):
        self.assertEqual(G._banned_until_ms('banned until 9999999999'), 9_999_999_999_000)
        self.assertEqual(G._banned_until_ms('banned until 10000000000'), 10_000_000_000)

    def test_case_and_spacing(self):
        self.assertEqual(G._banned_until_ms('IP BANNED UNTIL   1793491260'), 1_793_491_260_000)
        self.assertEqual(G._banned_until_ms('banned until\n1793491260'), 1_793_491_260_000)

    def test_digit_count_bounds(self):
        self.assertIsNone(G._banned_until_ms('banned until 179349126'))  # 9 digits
        self.assertEqual(G._banned_until_ms('banned until 1234567890123456'), 1_234_567_890_123_456)
        self.assertEqual(G._banned_until_ms('banned until 12345678901234567'), 1_234_567_890_123_456)

    def test_no_stamp(self):
        for body in ('', None, 'Too many requests', 'banned until soon', 'banned 1793491260'):
            with self.subTest(body=body):
                self.assertIsNone(G._banned_until_ms(body))


class UsedWeights(unittest.TestCase):
    def test_reads_each_interval_and_lowercases_the_unit(self):
        headers = {'x-mbx-used-weight-1m': '37', 'X-MBX-USED-WEIGHT-1M': '38',
                   'x-mbx-used-weight-10S': '4', 'x-mbx-used-weight': '99', 'server': 'nginx'}
        self.assertEqual(G._used_weights(headers), {'1m': 38, '10s': 4})

    def test_float_text_is_truncated(self):
        self.assertEqual(G._used_weights({'x-mbx-used-weight-1m': '12.9'}), {'1m': 12})

    def test_unreadable_value_is_skipped(self):
        self.assertEqual(G._used_weights({'x-mbx-used-weight-1m': 'n/a', 'x-mbx-used-weight-5m': '3'}), {'5m': 3})

    def test_key_must_match_whole(self):
        for key in ('x-mbx-used-weight-m', 'x-mbx-used-weight-1', 'x-mbx-used-weight-1m-x', 'y-x-mbx-used-weight-1m'):
            with self.subTest(key=key):
                self.assertEqual(G._used_weights({key: '5'}), {})


class Headers(unittest.TestCase):
    def test_keys_are_lowercased_text(self):
        self.assertEqual(G._headers({'Retry-After': 3, 'X-MBX-USED-WEIGHT-1M': '5'}),
                         {'retry-after': '3', 'x-mbx-used-weight-1m': '5'})

    def test_missing_headers_read_as_empty(self):
        for headers in (None, {}):
            with self.subTest(headers=headers):
                self.assertEqual(G._headers(headers), {})

    def test_message_headers(self):
        message = email.message.Message()
        message['Retry-After'] = '9'
        self.assertEqual(G._headers(message), {'retry-after': '9'})


class SelectedHeaders(unittest.TestCase):
    def test_keeps_only_the_named_and_weight_headers(self):
        headers = {'retry-after': '3', 'server': 'nginx', 'via': 'proxy', 'date': 'd',
                   'x-mbx-used-weight-1m': '5', 'x-mbx-used-weight': '6', 'set-cookie': 'secret',
                   'content-type': 'json', 'x-mbx-order-count-1m': '1'}
        self.assertEqual(G._selected_headers(headers),
                         {'retry-after': '3', 'server': 'nginx', 'via': 'proxy', 'date': 'd',
                          'x-mbx-used-weight-1m': '5'})

    def test_each_kept_header_on_its_own(self):
        for key in ('retry-after', 'server', 'via', 'date', 'x-mbx-used-weight-1m'):
            with self.subTest(key=key):
                self.assertEqual(G._selected_headers({key: 'v', 'other': 'x'}), {key: 'v'})


class Intervals(unittest.TestCase):
    def test_units(self):
        cases = {('1', 'SECOND'): 1000, (1, 'minute'): 60_000, (2, 'HOUR'): 7_200_000, (1, 'Day'): 86_400_000}
        for (number, interval), expected in cases.items():
            with self.subTest(number=number, interval=interval):
                self.assertEqual(G._interval_ms(number, interval), expected)

    def test_refused(self):
        for number, interval in ((0, 'MINUTE'), (-1, 'MINUTE'), (None, 'MINUTE'), ('x', 'MINUTE'),
                                 (1, 'WEEK'), (1, None), (1, ''), ('1.5', 'MINUTE')):
            with self.subTest(number=number, interval=interval):
                self.assertIsNone(G._interval_ms(number, interval))


class EffectiveLimit(unittest.TestCase):
    def row(self, limit, number=1, interval='MINUTE', kind='REQUEST_WEIGHT'):
        return {'rateLimitType': kind, 'intervalNum': number, 'interval': interval, 'limit': limit}

    def test_one_minute_exchange_limit_is_used(self):
        self.assertEqual(G._effective_limit({'dynamic_limits': [self.row(2400)]}), (2400, 'exchange_info'))

    def test_shortest_window_wins_and_must_be_one_minute(self):
        host = {'dynamic_limits': [self.row(9000, 5), self.row(2400, 1)], 'fallback_soft_limit_per_minute': 60}
        self.assertEqual(G._effective_limit(host), (2400, 'exchange_info'))
        host = {'dynamic_limits': [self.row(9000, 5), self.row(100, 10, 'SECOND')], 'fallback_soft_limit_per_minute': 60}
        self.assertEqual(G._effective_limit(host), (60, 'local_conservative_fallback'))

    def test_same_window_takes_the_smaller_limit(self):
        host = {'dynamic_limits': [self.row(2400), self.row(1200)]}
        self.assertEqual(G._effective_limit(host), (1200, 'exchange_info'))

    def test_rows_that_do_not_count(self):
        bad = [self.row(2400, kind='ORDERS'), self.row(0), self.row(-1), self.row(2400.0), self.row('2400'),
               self.row(2400, 0), self.row(2400, 1, 'WEEK')]
        for row in bad:
            with self.subTest(row=row):
                self.assertEqual(G._effective_limit({'dynamic_limits': [row], 'fallback_soft_limit_per_minute': 77}),
                                 (77, 'local_conservative_fallback'))

    def test_other_limit_kinds_are_ignored(self):
        for kind in ('RAW_REQUESTS', 'ORDERS', 'request_weight', None):
            with self.subTest(kind=kind):
                host = {'dynamic_limits': [self.row(5, kind=kind)], 'fallback_soft_limit_per_minute': 77}
                self.assertEqual(G._effective_limit(host), (77, 'local_conservative_fallback'))

    def test_a_row_without_a_usable_window_is_skipped_beside_a_good_one(self):
        for bad in (self.row(5, 1, 'WEEK'), self.row(5, 0), self.row(5, None)):
            with self.subTest(bad=bad):
                host = {'dynamic_limits': [bad, self.row(2400)], 'fallback_soft_limit_per_minute': 77}
                self.assertEqual(G._effective_limit(host), (2400, 'exchange_info'))

    def test_fallback_default(self):
        self.assertEqual(G._effective_limit({}), (60, 'local_conservative_fallback'))
        self.assertEqual(G._effective_limit({'dynamic_limits': None, 'fallback_soft_limit_per_minute': 0}),
                         (60, 'local_conservative_fallback'))


class FallbackLimit(unittest.TestCase):
    def test_host_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE', None)
            self.assertEqual(G._fallback_limit('fapi.binance.com'), 60)
            self.assertEqual(G._fallback_limit('api.binance.com'), 120)

    def test_positive_override(self):
        with mock.patch.dict(os.environ, {'QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE': '25'}):
            self.assertEqual(G._fallback_limit('fapi.binance.com'), 25)
            self.assertEqual(G._fallback_limit('api.binance.com'), 25)

    def test_unusable_override_is_ignored(self):
        for value in ('0', '-5', 'many', '', '1.5'):
            with self.subTest(value=value), mock.patch.dict(os.environ, {'QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE': value}):
                self.assertEqual(G._fallback_limit('fapi.binance.com'), 60)

    def test_one_is_accepted(self):
        with mock.patch.dict(os.environ, {'QF_BINANCE_FALLBACK_WEIGHT_PER_MINUTE': '1'}):
            self.assertEqual(G._fallback_limit('fapi.binance.com'), 1)


class RequestWeight(unittest.TestCase):
    def test_published_zero_weight_routes(self):
        for family, policy in G.ENDPOINT_FAMILY_POLICIES.items():
            with self.subTest(family=family):
                url = FAPI + policy['path'] + '?symbol=BTCUSDT'
                expected = 0 if policy.get('request_weight') == 0 else 7
                self.assertEqual(G._request_weight(url, 7), expected)

    def test_other_routes_use_the_supplied_weight(self):
        self.assertEqual(G._request_weight(FAPI + '/fapi/v1/klines?symbol=BTCUSDT', 5), 5)
        self.assertEqual(G._request_weight(FAPI + '/fapi/v1/klines', 0), 0)
        self.assertEqual(G._request_weight(FAPI + '/fapi/v1/klines', -3), 0)
        self.assertEqual(G._request_weight(FAPI + '/futures/data/openInterestHistX', 5), 5)

    def test_a_weighted_policy_keeps_the_supplied_weight(self):
        weighted = {'path': '/fapi/v1/weightedFixture', 'request_weight': 3}
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'fixture_weighted': weighted}):
            self.assertEqual(G._request_weight(FAPI + '/fapi/v1/weightedFixture', 7), 7)
            self.assertEqual(G._request_weight(FAPI + '/fapi/v1/weightedFixture', -1), 0)

    def test_family_lookup_is_exact(self):
        path = G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist']['path']
        self.assertEqual(G._endpoint_family(path), 'futures_data_open_interest_hist')
        self.assertIsNone(G._endpoint_family(path + '/'))
        self.assertIsNone(G._endpoint_family(path.upper()))
        self.assertIsNone(G._endpoint_policy(None))
        self.assertIsNone(G._endpoint_policy(''))
        self.assertIsNone(G._endpoint_policy('unknown_family'))

    def test_policy_is_a_copy(self):
        policy = G._endpoint_policy('futures_data_open_interest_hist')
        policy['limit'] = 1
        self.assertEqual(G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist']['limit'], 1000)


class Routes(unittest.TestCase):
    def test_host_and_route_keys(self):
        self.assertEqual(G._host('https://FAPI.Binance.com:443/fapi/v1/time?x=1'), 'fapi.binance.com')
        self.assertEqual(G._host('not a url'), 'unknown')
        self.assertEqual(G._route_key(FAPI + '/fapi/v1/time?x=1#f'), '/fapi/v1/time')
        self.assertEqual(G._route_key(FAPI), '/')

    def test_safe_probe_routes(self):
        self.assertTrue(G._safe_host_probe('/fapi/v1/time'))
        self.assertTrue(G._safe_host_probe('/fapi/v1/exchangeInfo'))
        for route in ('/fapi/v1/klines', '/fapi/v1/time/', '/api/v3/time', ''):
            with self.subTest(route=route):
                self.assertFalse(G._safe_host_probe(route))


class SafeProbeBackoff(unittest.TestCase):
    def test_doubles_from_ten_minutes_and_stops_at_one_hour(self):
        minute = 60_000
        expected = {0: 10, 1: 10, 2: 20, 3: 40, 4: 60, 5: 60, 7: 60, 50: 60, -3: 10}
        for streak, minutes in expected.items():
            with self.subTest(streak=streak):
                self.assertEqual(G._safe_probe_backoff_ms(streak), minutes * minute)

    def test_doubling_is_capped_before_the_hour_limit(self):
        with mock.patch.object(G, 'SAFE_PROBE_FAILURE_BACKOFF_MAX_SECONDS', 10 ** 9):
            self.assertEqual(G._safe_probe_backoff_ms(7), 600 * 64 * 1000)
            self.assertEqual(G._safe_probe_backoff_ms(8), 600 * 64 * 1000)
            self.assertEqual(G._safe_probe_backoff_ms(6), 600 * 32 * 1000)

    def test_failure_records_the_next_probe(self):
        circuit = {'safe_probe_failure_streak': 2, 'probe_in_flight': True}
        result = G._safe_probe_failed(circuit, now_ms=NOW, category='HTTP_TIMEOUT', detail='x' * 300)
        self.assertEqual(circuit['safe_probe_failure_streak'], 3)
        self.assertEqual(circuit['next_safe_probe_at_ms'], NOW + 40 * 60_000)
        self.assertFalse(circuit['probe_in_flight'])
        self.assertEqual(circuit['last_safe_probe_at_ms'], NOW)
        self.assertIs(circuit['last_safe_probe_result'], result)
        self.assertEqual(result, {'at': G._iso(NOW), 'category': 'HTTP_TIMEOUT', 'outcome': 'FAILED_OR_DEFERRED',
                                  'retry_at_ms': NOW + 40 * 60_000, 'detail': 'x' * 240})

    def test_failure_waits_for_a_later_server_time(self):
        circuit = {}
        late = NOW + 3 * 3_600_000
        G._safe_probe_failed(circuit, now_ms=NOW, category='HTTP_418', retry_at_ms=late)
        self.assertEqual(circuit['safe_probe_failure_streak'], 1)
        self.assertEqual(circuit['next_safe_probe_at_ms'], late)
        self.assertIsNone(circuit['last_safe_probe_result']['detail'])
        G._safe_probe_failed(circuit, now_ms=NOW, category='TCP', retry_at_ms=NOW + 1)
        self.assertEqual(circuit['next_safe_probe_at_ms'], NOW + 20 * 60_000)

    def test_missing_streak_starts_at_one(self):
        circuit = {'safe_probe_failure_streak': None}
        G._safe_probe_failed(circuit, now_ms=NOW, category='TCP', detail='')
        self.assertEqual(circuit['safe_probe_failure_streak'], 1)
        self.assertIsNone(circuit['last_safe_probe_result']['detail'])

    def test_recovery_clears_the_back_off(self):
        circuit = {'safe_probe_failure_streak': 4, 'next_safe_probe_at_ms': NOW + 1, 'probe_in_flight': True}
        result = G._safe_probe_recovered(circuit, now_ms=NOW, status='200')
        self.assertEqual(circuit, {'safe_probe_failure_streak': 0, 'next_safe_probe_at_ms': 0, 'probe_in_flight': False,
                                   'last_safe_probe_at_ms': NOW, 'last_safe_probe_result': result})
        self.assertEqual(result, {'at': G._iso(NOW), 'category': 'SAFE_PROBE_RECOVERED', 'outcome': 'RECOVERED',
                                  'status': 200, 'retry_at_ms': None})


class QuotaBuckets(unittest.TestCase):
    def bucket(self, *ages, window=300_000):
        return {'window_ms': window, 'requests': [{'at_ms': NOW - age} for age in ages]}

    def test_requests_older_than_the_window_are_dropped(self):
        bucket = self.bucket(0, 299_999, 300_000, 300_001)
        self.assertEqual(G._quota_usage(bucket, NOW), 2)
        self.assertEqual([r['at_ms'] for r in bucket['requests']], [NOW, NOW - 299_999])

    def test_bad_rows_are_dropped(self):
        bucket = {'window_ms': 300_000, 'requests': [None, 'x', {'at_ms': None}, {}, {'at_ms': NOW}]}
        self.assertEqual(G._quota_usage(bucket, NOW), 1)

    def test_no_window_leaves_the_history(self):
        for window in (0, None, -1):
            with self.subTest(window=window):
                bucket = self.bucket(10 ** 9, window=window)
                self.assertEqual(G._quota_usage(bucket, NOW), 1)

    def test_history_is_bounded_to_the_newest(self):
        with mock.patch.object(G, 'QUOTA_EVENT_LIMIT', 3):
            bucket = self.bucket(5, 4, 3, 2, 1)
            G._prune_quota_bucket(bucket, NOW)
            self.assertEqual([NOW - r['at_ms'] for r in bucket['requests']], [3, 2, 1])
            bucket = self.bucket(3, 2, 1)
            G._prune_quota_bucket(bucket, NOW)
            self.assertEqual(len(bucket['requests']), 3)
            G._record_quota_request(bucket, now_ms=NOW, producer='p', route='/r')
            self.assertEqual([NOW - r['at_ms'] for r in bucket['requests']], [2, 1, 0])
            self.assertEqual(bucket['requests'][-1], {'at_ms': NOW, 'producer': 'p', 'route': '/r'})

    def test_record_prunes_first(self):
        bucket = self.bucket(400_000, 1)
        G._record_quota_request(bucket, now_ms=NOW, producer='p', route='/r')
        self.assertEqual([NOW - r['at_ms'] for r in bucket['requests']], [1, 0])


class Release(unittest.TestCase):
    def state(self, reservation):
        return {'reservations': {'r1': reservation},
                'hosts': {'fapi.binance.com': {'inflight': 2, 'reserved_weight': 10}}}

    def test_release_returns_weight_and_slot(self):
        state = self.state({'host': 'fapi.binance.com', 'weight': 4})
        self.assertEqual(G._release(state, 'r1'), {'host': 'fapi.binance.com', 'weight': 4})
        host = state['hosts']['fapi.binance.com']
        self.assertEqual((host['inflight'], host['reserved_weight']), (1, 6))
        self.assertEqual(state['reservations'], {})

    def test_reservation_without_weight_counts_one(self):
        state = self.state({'host': 'fapi.binance.com'})
        G._release(state, 'r1')
        self.assertEqual(state['hosts']['fapi.binance.com']['reserved_weight'], 9)

    def test_zero_weight_reservation_frees_no_weight(self):
        state = self.state({'host': 'fapi.binance.com', 'weight': 0})
        G._release(state, 'r1')
        self.assertEqual(state['hosts']['fapi.binance.com']['reserved_weight'], 10)

    def test_counts_never_go_negative(self):
        state = self.state({'host': 'fapi.binance.com', 'weight': 50})
        state['hosts']['fapi.binance.com'].update(inflight=0, reserved_weight=3)
        G._release(state, 'r1')
        host = state['hosts']['fapi.binance.com']
        self.assertEqual((host['inflight'], host['reserved_weight']), (0, 0))

    def test_empty_id_never_releases_a_stored_reservation(self):
        for rid in (None, ''):
            with self.subTest(rid=rid):
                state = self.state({'host': 'fapi.binance.com', 'weight': 4})
                state['reservations'][''] = {'host': 'fapi.binance.com', 'weight': 4}
                self.assertIsNone(G._release(state, rid))
                self.assertIn('', state['reservations'])
                self.assertEqual(state['hosts']['fapi.binance.com']['inflight'], 2)

    def test_unknown_or_missing_reservation(self):
        for rid in (None, '', 'r2'):
            with self.subTest(rid=rid):
                state = self.state({'host': 'fapi.binance.com', 'weight': 4})
                self.assertIsNone(G._release(state, rid))
                self.assertEqual(state['hosts']['fapi.binance.com']['inflight'], 2)
        state = {'reservations': {'r1': 'broken'}, 'hosts': {}}
        self.assertIsNone(G._release(state, 'r1'))
        self.assertEqual(state, {'reservations': {}, 'hosts': {}})


class ClassifyException(unittest.TestCase):
    def test_direct_types(self):
        cases = [(socket.gaierror('x'), 'DNS'), (ssl.SSLError('x'), 'TLS'), (TimeoutError('x'), 'HTTP_TIMEOUT'),
                 (socket.timeout('x'), 'HTTP_TIMEOUT')]
        for exc, expected in cases:
            with self.subTest(exc=exc):
                self.assertEqual(G.classify_exception(exc), expected)

    def test_url_error_reasons(self):
        cases = [(socket.gaierror('x'), 'DNS'), (ssl.SSLError('x'), 'TLS'), ('SSL handshake', 'TLS'),
                 ('read timed out', 'HTTP_TIMEOUT'), ('connection refused', 'TCP')]
        for reason, expected in cases:
            with self.subTest(reason=reason):
                self.assertEqual(G.classify_exception(urllib.error.URLError(reason)), expected)

    def test_other_messages(self):
        cases = [('Read Timed Out', 'HTTP_TIMEOUT'), ('timeout while reading', 'HTTP_TIMEOUT'),
                 ('bad SSL record', 'TLS'), ('certificate verify failed', 'TLS'), ('connection reset', 'TCP'),
                 ('', 'TCP')]
        for message, expected in cases:
            with self.subTest(message=message):
                self.assertEqual(G.classify_exception(OSError(message)), expected)

    def test_url_error_is_not_read_by_message(self):
        self.assertEqual(G.classify_exception(urllib.error.URLError('certificate thing')), 'TCP')


class Counters(unittest.TestCase):
    def test_counter_and_event_bound(self):
        host = {}
        G._counter(host, 'HTTP_429')
        G._counter(host, 'HTTP_429')
        host['counters']['TCP'] = None
        G._counter(host, 'TCP')
        self.assertEqual(host['counters'], {'HTTP_429': 2, 'TCP': 1})
        state = {}
        with mock.patch.object(G, 'EVENT_LIMIT', 3):
            for n in range(5):
                G._event(state, {'n': n})
        self.assertEqual(state['events'], [{'n': 2}, {'n': 3}, {'n': 4}])


if __name__ == '__main__':
    unittest.main()
