"""Binance public-request guard: reservations and the shared state file.

`reserve_request` decides, under the shared lock, whether one public request
may go out now.  Each test points the guard's state, lock and legacy files at
a private temporary folder and fixes the clock, so every refusal can be moved
on its own.  No request is sent: the guard only reserves.
"""
import hashlib
import json
import os
import sys
import tempfile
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

NOW = 1_793_491_230_000  # 30 s into a minute
WINDOW = NOW - 30_000
HOST = 'fapi.binance.com'
KLINES = 'https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h'
TIME = 'https://fapi.binance.com/fapi/v1/time'
INFO = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
OI_PATH = G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist']['path']
OI = 'https://fapi.binance.com' + OI_PATH + '?symbol=BTCUSDT&period=5m'


class GuardCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.clock = [NOW]
        for name, value in (('STATE_PATH', self.dir / 'state.json'), ('LOCK_PATH', self.dir / '.lock'),
                            ('LEGACY_MICROSTRUCTURE_STATE_PATH', self.dir / 'legacy.json')):
            patcher = mock.patch.object(G, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(G, '_now_ms', lambda: self.clock[0])
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, state):
        state.setdefault('schema_version', G.SCHEMA_VERSION)
        state.setdefault('legacy_seeded', True)
        (self.dir / 'state.json').write_text(json.dumps(state))

    def state(self):
        return json.loads((self.dir / 'state.json').read_text())

    def host(self, **fields):
        host = G._new_host_state(HOST)
        host.update(fields)
        return host

    def with_host(self, **fields):
        self.write({'hosts': {HOST: self.host(**fields)}})

    def reserve(self, url=KLINES, **kwargs):
        kwargs.setdefault('producer', 'fixture')
        return G.reserve_request(url, **kwargs)


class FreshReservation(GuardCase):
    def test_first_request_is_reserved_and_written(self):
        result = self.reserve(weight=5)
        key = hashlib.sha256(KLINES.encode()).hexdigest()
        rid = hashlib.sha256(f'{HOST}|/fapi/v1/klines|fixture|{key}|{NOW}|{os.getpid()}'.encode()).hexdigest()
        self.assertEqual(result, {
            'allowed': True, 'reservation_id': rid, 'host': HOST, 'route': '/fapi/v1/klines', 'weight': 5,
            'limit': 60, 'limit_basis': 'local_conservative_fallback', 'safe_limit': 48, 'used_weight': 0,
            'endpoint_family': None, 'endpoint_family_limit': None, 'endpoint_family_usage': None,
            'scope': 'hub_host_egress_shared', 'response_observed': False})
        state = self.state()
        self.assertEqual(state['schema_version'], G.SCHEMA_VERSION)
        self.assertTrue(state['legacy_seeded'])
        self.assertEqual(state['reservations'], {rid: {
            'host': HOST, 'route': '/fapi/v1/klines', 'producer': 'fixture', 'weight': 5, 'endpoint_family': None,
            'dedupe_key': key, 'started_at_ms': NOW, 'safe_probe': False}})
        self.assertEqual(state['recent_requests'], {key: NOW})
        host = state['hosts'][HOST]
        self.assertEqual((host['inflight'], host['reserved_weight'], host['current_window_start_ms']), (1, 5, WINDOW))
        self.assertEqual(host['routes']['/fapi/v1/klines']['last_request_at_ms'], NOW)
        self.assertEqual(state['updated_at'], G._iso(NOW))

    def test_custom_dedupe_key(self):
        self.reserve(dedupe_key='mine')
        self.assertEqual(list(self.state()['recent_requests']), ['mine'])

    def test_negative_weight_reserves_nothing(self):
        result = self.reserve(weight=-4)
        self.assertEqual(result['weight'], 0)
        self.assertEqual(self.state()['hosts'][HOST]['reserved_weight'], 0)
        reservation = self.state()['reservations'][result['reservation_id']]
        self.assertEqual(reservation['weight'], 0)

    def test_weight_adds_to_what_is_already_reserved(self):
        self.with_host(current_window_start_ms=WINDOW, reserved_weight=7, inflight=1)
        self.reserve(weight=5)
        host = self.state()['hosts'][HOST]
        self.assertEqual((host['inflight'], host['reserved_weight']), (2, 12))

    def test_lock_stamps_the_time_it_was_given(self):
        self.write({'updated_at': 'earlier'})
        with G._locked_state(NOW + 7_000):
            pass
        self.assertEqual(self.state()['updated_at'], G._iso(NOW + 7_000))
        with G._locked_state():
            pass
        self.assertEqual(self.state()['updated_at'], G._iso(NOW))

    def test_refused_request_still_restamps_the_file(self):
        self.write({'updated_at': 'earlier',
                    'hosts': {HOST: self.host(circuit=dict(G._new_host_state(HOST)['circuit'], state='open',
                                                           ban_until_ms=NOW + 1))}})
        self.assertFalse(self.reserve()['allowed'])
        self.assertEqual(self.state()['updated_at'], G._iso(NOW))

    def test_expired_reservations_are_returned_before_the_checks(self):
        old = {'host': HOST, 'route': '/fapi/v1/klines', 'producer': 'p', 'weight': 2, 'endpoint_family': None,
               'dedupe_key': 'old', 'started_at_ms': NOW - G.RESERVATION_TTL_MS - 1, 'safe_probe': False}
        self.write({'reservations': {'a': old, 'b': dict(old, dedupe_key='old2')},
                    'hosts': {HOST: self.host(inflight=2, reserved_weight=4, current_window_start_ms=WINDOW)}})
        result = self.reserve(weight=3)
        self.assertTrue(result['allowed'])
        state = self.state()
        self.assertEqual(list(state['reservations']), [result['reservation_id']])
        self.assertEqual((state['hosts'][HOST]['inflight'], state['hosts'][HOST]['reserved_weight']), (1, 3))


class HostCircuit(GuardCase):
    def circuit(self, **fields):
        circuit = G._new_host_state(HOST)['circuit']
        circuit.update(fields)
        return circuit

    def test_open_circuit_refuses_until_the_ban_ends(self):
        self.with_host(circuit=self.circuit(state='open', ban_until_ms=NOW + 1))
        result = self.reserve()
        self.assertEqual(result, {
            'allowed': False, 'category': 'RATE_LIMIT_418', 'reason': 'HTTP_418_CIRCUIT_OPEN', 'status': None,
            'retry_at_ms': NOW + 1, 'host': HOST, 'route': '/fapi/v1/klines', 'endpoint_family': None,
            'scope': 'local_guard_host_circuit', 'response_observed': False})
        state = self.state()
        self.assertEqual(state['hosts'][HOST]['counters'], {'HTTP_418_CIRCUIT_OPEN': 1})
        self.assertEqual(state['reservations'], {})
        self.assertEqual(state['recent_requests'], {})

    def test_open_circuit_refuses_even_the_safe_probe(self):
        self.with_host(circuit=self.circuit(state='open', ban_until_ms=NOW + 1))
        self.assertEqual(self.reserve(TIME)['reason'], 'HTTP_418_CIRCUIT_OPEN')

    def test_ended_ban_turns_half_open_and_needs_a_safe_probe(self):
        for ban in (NOW, NOW - 1, 0):
            with self.subTest(ban=ban):
                self.with_host(circuit=self.circuit(state='open', ban_until_ms=ban, probe_in_flight=True))
                result = self.reserve()
                self.assertEqual(result, {
                    'allowed': False, 'category': 'RATE_LIMIT_418', 'reason': 'HTTP_418_SAFE_PROBE_REQUIRED',
                    'status': None, 'retry_at_ms': NOW + 5_000, 'host': HOST, 'route': '/fapi/v1/klines',
                    'scope': 'local_guard_host_circuit', 'response_observed': False})
                circuit = self.state()['hosts'][HOST]['circuit']
                self.assertEqual((circuit['state'], circuit['probe_in_flight']), ('half_open', False))

    def test_half_open_lets_one_safe_probe_through(self):
        for url, route in ((TIME, '/fapi/v1/time'), (INFO, '/fapi/v1/exchangeInfo')):
            with self.subTest(route=route):
                self.with_host(circuit=self.circuit(state='half_open'))
                result = self.reserve(url)
                self.assertTrue(result['allowed'])
                state = self.state()
                self.assertTrue(state['reservations'][result['reservation_id']]['safe_probe'])
                circuit = state['hosts'][HOST]['circuit']
                self.assertTrue(circuit['probe_in_flight'])
                self.assertEqual(circuit['last_safe_probe_at_ms'], NOW)
                self.assertEqual(circuit['last_safe_probe_result'], {
                    'at': G._iso(NOW), 'category': 'SAFE_PROBE_IN_PROGRESS', 'outcome': 'IN_PROGRESS',
                    'retry_at_ms': None})
                self.assertEqual(self.reserve(INFO if url == TIME else TIME), {
                    'allowed': False, 'category': 'RATE_LIMIT_418', 'reason': 'HTTP_418_HALF_OPEN_PROBE_IN_FLIGHT',
                    'status': None, 'retry_at_ms': NOW + 5_000, 'host': HOST,
                    'route': '/fapi/v1/exchangeInfo' if url == TIME else '/fapi/v1/time',
                    'scope': 'local_guard_host_circuit', 'response_observed': False})

    def test_closed_circuit_probe_is_an_ordinary_request(self):
        result = self.reserve(TIME)
        self.assertTrue(result['allowed'])
        state = self.state()
        self.assertFalse(state['reservations'][result['reservation_id']]['safe_probe'])
        self.assertFalse(state['hosts'][HOST]['circuit']['probe_in_flight'])
        self.assertIsNone(state['hosts'][HOST]['circuit']['last_safe_probe_result'])

    def test_only_an_open_circuit_enforces_the_ban_time(self):
        self.with_host(circuit=self.circuit(state='closed', ban_until_ms=NOW + 1_000))
        self.assertTrue(self.reserve()['allowed'])
        self.with_host(circuit=self.circuit(state='half_open', ban_until_ms=NOW + 1_000))
        self.assertEqual(self.reserve()['reason'], 'HTTP_418_SAFE_PROBE_REQUIRED')

    def test_stale_probe_flag_only_blocks_a_half_open_circuit(self):
        self.with_host(circuit=self.circuit(state='closed', probe_in_flight=True))
        self.assertTrue(self.reserve(TIME)['allowed'])


class RouteAndHostBackoff(GuardCase):
    def route(self, **fields):
        route = {'last_request_at_ms': 0, 'last_success_at_ms': 0, 'transient_until_ms': 0, 'transient_streak': 0,
                 'last_category': None, 'counters': {}, 'rate_limit_streak': 0, 'rate_limit_until_ms': 0,
                 'rate_limit_grace_until_ms': 0}
        route.update(fields)
        return route

    def test_route_grace_refuses_ordinary_routes(self):
        self.with_host(routes={'/fapi/v1/klines': self.route(rate_limit_grace_until_ms=NOW + 9)})
        self.assertEqual(self.reserve(), {
            'allowed': False, 'category': 'RATE_LIMIT_418', 'reason': 'HTTP_418_ROUTE_GRACE_ACTIVE', 'status': None,
            'retry_at_ms': NOW + 9, 'host': HOST, 'route': '/fapi/v1/klines', 'endpoint_family': None,
            'scope': 'local_guard_route_circuit', 'response_observed': False})

    def test_route_grace_ends_on_time_and_skips_safe_probes(self):
        self.with_host(routes={'/fapi/v1/klines': self.route(rate_limit_grace_until_ms=NOW)})
        self.assertTrue(self.reserve()['allowed'])
        self.with_host(routes={'/fapi/v1/time': self.route(rate_limit_grace_until_ms=NOW + 9)})
        self.assertTrue(self.reserve(TIME)['allowed'])

    def test_two_requests_in_flight_fill_the_host(self):
        self.with_host(inflight=2)
        self.assertEqual(self.reserve(), {
            'allowed': False, 'category': 'RATE_LIMIT_NEAR_LIMIT', 'reason': 'HOST_CONCURRENCY_HEADROOM',
            'retry_at_ms': NOW + 1_000, 'host': HOST, 'route': '/fapi/v1/klines', 'max_inflight': 2,
            'scope': 'local_guard_concurrency', 'response_observed': False})
        self.with_host(inflight=1)
        self.assertTrue(self.reserve()['allowed'])
        self.assertEqual(self.state()['hosts'][HOST]['inflight'], 2)

    def test_host_throttle_after_429(self):
        self.with_host(throttle_until_ms=NOW + 7)
        self.assertEqual(self.reserve(), {
            'allowed': False, 'category': 'RATE_LIMIT_429', 'reason': 'HTTP_429_BACKOFF_ACTIVE', 'status': None,
            'retry_at_ms': NOW + 7, 'host': HOST, 'route': '/fapi/v1/klines', 'scope': 'local_guard_host_throttle',
            'response_observed': False})
        self.with_host(throttle_until_ms=NOW)
        self.assertTrue(self.reserve()['allowed'])

    def test_route_transient_backoff(self):
        self.with_host(routes={'/fapi/v1/klines': self.route(transient_until_ms=NOW + 3, last_category='TCP')})
        self.assertEqual(self.reserve(), {
            'allowed': False, 'category': 'TCP', 'reason': 'ROUTE_TRANSIENT_BACKOFF_ACTIVE', 'retry_at_ms': NOW + 3,
            'host': HOST, 'route': '/fapi/v1/klines', 'scope': 'local_guard_route_backoff', 'response_observed': False})
        self.with_host(routes={'/fapi/v1/klines': self.route(transient_until_ms=NOW + 3)})
        self.assertEqual(self.reserve()['category'], 'HTTP_TRANSIENT_BACKOFF')
        self.with_host(routes={'/fapi/v1/klines': self.route(transient_until_ms=NOW)})
        self.assertTrue(self.reserve()['allowed'])

    def test_backoff_on_another_route_does_not_block(self):
        self.with_host(routes={'/fapi/v1/depth': self.route(transient_until_ms=NOW + 3,
                                                            rate_limit_grace_until_ms=NOW + 3)})
        self.assertTrue(self.reserve()['allowed'])

    def test_checks_run_in_order(self):
        circuit = G._new_host_state(HOST)['circuit']
        circuit.update(state='open', ban_until_ms=NOW + 1)
        self.with_host(circuit=circuit, inflight=5, throttle_until_ms=NOW + 1)
        self.assertEqual(self.reserve()['reason'], 'HTTP_418_CIRCUIT_OPEN')
        self.with_host(inflight=5, throttle_until_ms=NOW + 1,
                       routes={'/fapi/v1/klines': self.route(rate_limit_grace_until_ms=NOW + 1)})
        self.assertEqual(self.reserve()['reason'], 'HTTP_418_ROUTE_GRACE_ACTIVE')
        self.with_host(inflight=5, throttle_until_ms=NOW + 1)
        self.assertEqual(self.reserve()['reason'], 'HOST_CONCURRENCY_HEADROOM')
        self.with_host(throttle_until_ms=NOW + 1, routes={'/fapi/v1/klines': self.route(transient_until_ms=NOW + 1)})
        self.assertEqual(self.reserve()['reason'], 'HTTP_429_BACKOFF_ACTIVE')


class Duplicates(GuardCase):
    def test_same_request_inside_the_interval_is_suppressed(self):
        self.assertTrue(self.reserve(min_interval_seconds=30)['allowed'])
        state = self.state()
        state['reservations'] = {}
        state['hosts'][HOST]['inflight'] = 0
        self.write(state)
        self.clock[0] = NOW + 29_999
        self.assertEqual(self.reserve(min_interval_seconds=30), {
            'allowed': False, 'category': 'DUPLICATE_REQUEST_SUPPRESSED', 'reason': 'EXACT_REQUEST_DEDUPLICATED',
            'retry_at_ms': NOW + 30_000, 'host': HOST, 'route': '/fapi/v1/klines', 'scope': 'local_guard_dedupe',
            'response_observed': False})
        self.clock[0] = NOW + 30_000
        self.assertTrue(self.reserve(min_interval_seconds=30)['allowed'])

    def test_negative_interval_means_no_wait(self):
        key = hashlib.sha256(KLINES.encode()).hexdigest()
        self.write({'recent_requests': {key: NOW - 1}})
        self.assertTrue(self.reserve(min_interval_seconds=-30)['allowed'])

    def test_negative_interval_counts_as_zero(self):
        key = hashlib.sha256(KLINES.encode()).hexdigest()
        results = []
        for interval in (0, -10):
            with self.subTest(interval=interval):
                self.write({'recent_requests': {key: NOW + 5_000}})
                results.append(self.reserve(min_interval_seconds=interval))
        self.assertEqual(results[0], results[1])
        self.assertEqual((results[0]['allowed'], results[0]['retry_at_ms']), (False, NOW + 5_000))

    def test_another_url_is_not_a_duplicate(self):
        self.write({'recent_requests': {hashlib.sha256(KLINES.encode()).hexdigest(): NOW}})
        self.assertTrue(self.reserve(KLINES + '&limit=2')['allowed'])

    def test_same_request_still_in_flight_is_single_flight(self):
        first = self.reserve(dedupe_key='k', min_interval_seconds=0)
        self.assertTrue(first['allowed'])
        self.assertEqual(self.reserve(dedupe_key='k', min_interval_seconds=0), {
            'allowed': False, 'category': 'DUPLICATE_IN_FLIGHT', 'reason': 'EXACT_REQUEST_SINGLE_FLIGHT',
            'retry_at_ms': NOW + 1_000, 'host': HOST, 'route': '/fapi/v1/klines', 'scope': 'local_guard_dedupe',
            'response_observed': False})
        self.assertTrue(self.reserve(dedupe_key='other', min_interval_seconds=0)['allowed'])


class WeightHeadroom(GuardCase):
    def test_fallback_limit_keeps_twenty_percent_free(self):
        self.with_host(current_window_start_ms=WINDOW, reserved_weight=40, last_used_weight={'1m': 3})
        self.assertTrue(self.reserve(weight=5)['allowed'])
        self.with_host(current_window_start_ms=WINDOW, reserved_weight=40, last_used_weight={'1m': 3})
        self.assertEqual(self.reserve(weight=6), {
            'allowed': False, 'category': 'RATE_LIMIT_NEAR_LIMIT', 'reason': 'REQUEST_WEIGHT_SAFETY_HEADROOM',
            'retry_at_ms': WINDOW + 60_000, 'host': HOST, 'route': '/fapi/v1/klines', 'limit': 60,
            'limit_basis': 'local_conservative_fallback', 'used_weight': 3, 'safe_limit': 48,
            'scope': 'local_guard_request_weight', 'response_observed': False})
        self.assertEqual(self.state()['hosts'][HOST]['counters'], {'RATE_LIMIT_NEAR_LIMIT': 1})

    def test_largest_numeric_used_weight_counts(self):
        self.with_host(current_window_start_ms=WINDOW, last_used_weight={'1m': 40, '10s': 7, 'x': '47', 'y': 4.5e1})
        result = self.reserve(weight=8)
        self.assertEqual((result['allowed'], result['used_weight']), (True, 40))
        self.with_host(current_window_start_ms=WINDOW, last_used_weight={'1m': 41, '10s': 7})
        self.assertFalse(self.reserve(weight=8)['allowed'])

    def test_exchange_limit_is_used_when_observed(self):
        rows = [{'rateLimitType': 'REQUEST_WEIGHT', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 2400}]
        self.with_host(current_window_start_ms=WINDOW, dynamic_limits=rows, reserved_weight=1900)
        result = self.reserve(weight=20)
        self.assertEqual((result['allowed'], result['limit'], result['safe_limit'], result['limit_basis']),
                         (True, 2400, 1920, 'exchange_info'))
        self.with_host(current_window_start_ms=WINDOW, dynamic_limits=rows, reserved_weight=1900)
        self.assertFalse(self.reserve(weight=21)['allowed'])

    def test_safe_limit_is_at_least_one(self):
        self.with_host(current_window_start_ms=WINDOW, fallback_soft_limit_per_minute=1)
        result = self.reserve(weight=1)
        self.assertEqual((result['allowed'], result['safe_limit']), (True, 1))

    def test_a_new_minute_clears_the_previous_weights(self):
        self.with_host(current_window_start_ms=WINDOW - 60_000, reserved_weight=48, last_used_weight={'1m': 48})
        result = self.reserve(weight=48)
        self.assertEqual((result['allowed'], result['used_weight']), (True, 0))
        host = self.state()['hosts'][HOST]
        self.assertEqual((host['current_window_start_ms'], host['reserved_weight'], host['last_used_weight']),
                         (WINDOW, 48, {}))

    def test_minute_boundaries(self):
        for now, window in ((WINDOW, WINDOW), (WINDOW + 59_999, WINDOW), (WINDOW + 60_000, WINDOW + 60_000)):
            with self.subTest(now=now):
                self.clock[0] = now
                self.write({})
                self.reserve()
                self.assertEqual(self.state()['hosts'][HOST]['current_window_start_ms'], window)


class EndpointFamilyQuota(GuardCase):
    def requests(self, count, age=1):
        return [{'at_ms': NOW - age, 'producer': 'p', 'route': OI_PATH} for _ in range(count)]

    def test_family_request_is_recorded_and_costs_no_weight(self):
        self.with_host(current_window_start_ms=WINDOW, reserved_weight=48)
        result = self.reserve(OI, weight=9)
        self.assertEqual((result['allowed'], result['weight'], result['endpoint_family'],
                          result['endpoint_family_limit'], result['endpoint_family_usage']),
                         (True, 0, 'futures_data_open_interest_hist', 1000, 1))
        bucket = self.state()['hosts'][HOST]['quota_buckets']['futures_data_open_interest_hist']
        self.assertEqual(bucket['requests'], [{'at_ms': NOW, 'producer': 'fixture', 'route': OI_PATH}])
        self.assertEqual(self.state()['reservations'][result['reservation_id']]['weight'], 0)

    def test_family_keeps_its_own_headroom(self):
        self.reserve(OI)
        state = self.state()
        bucket = state['hosts'][HOST]['quota_buckets']['futures_data_open_interest_hist']
        bucket['requests'] = self.requests(799)
        state['reservations'] = {}
        state['recent_requests'] = {}
        state['hosts'][HOST]['inflight'] = 0
        self.write(state)
        self.assertTrue(self.reserve(OI)['allowed'])
        state = self.state()
        state['reservations'] = {}
        state['recent_requests'] = {}
        state['hosts'][HOST]['inflight'] = 0
        self.write(state)
        result = self.reserve(OI)
        self.assertEqual(result, {
            'allowed': False, 'category': 'RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT',
            'reason': 'ENDPOINT_FAMILY_SAFETY_HEADROOM', 'retry_at_ms': NOW + 300_000, 'host': HOST,
            'route': OI_PATH, 'endpoint_family': 'futures_data_open_interest_hist', 'family_usage': 800,
            'family_limit': 1000, 'family_safe_limit': 800, 'scope': 'local_guard_endpoint_family',
            'response_observed': False})
        host = self.state()['hosts'][HOST]
        self.assertEqual(host['counters'], {'RATE_LIMIT_ENDPOINT_FAMILY_NEAR_LIMIT': 1})
        self.assertEqual(host['quota_buckets']['futures_data_open_interest_hist']['last_rejection'], {
            'at': G._iso(NOW), 'reason': 'ENDPOINT_FAMILY_SAFETY_HEADROOM', 'usage': 800, 'safe_limit': 800,
            'producer': 'fixture'})

    def test_old_family_requests_fall_out_of_the_window(self):
        self.reserve(OI)
        state = self.state()
        state['hosts'][HOST]['quota_buckets']['futures_data_open_interest_hist']['requests'] = \
            self.requests(800, age=300_000)
        state['reservations'] = {}
        state['recent_requests'] = {}
        state['hosts'][HOST]['inflight'] = 0
        self.write(state)
        self.assertEqual(self.reserve(OI)['endpoint_family_usage'], 1)

    def test_bucket_headroom_ratio_is_read_from_the_policy(self):
        policy = dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist'], limit=10, headroom_ratio=0.5)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'futures_data_open_interest_hist': policy}):
            for count, allowed in ((4, True), (5, False)):
                with self.subTest(count=count):
                    self.write({'hosts': {HOST: self.host(quota_buckets={'futures_data_open_interest_hist': {
                        'requests': self.requests(count)}})}})
                    result = self.reserve(OI)
                    self.assertEqual(result['allowed'], allowed)
                    if not allowed:
                        self.assertEqual(result['family_safe_limit'], 5)

    def test_refusal_waits_one_policy_window(self):
        policy = dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist'], limit=10, window_ms=60_000)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'futures_data_open_interest_hist': policy}):
            self.write({'hosts': {HOST: self.host(quota_buckets={'futures_data_open_interest_hist': {
                'requests': self.requests(8)}})}})
            result = self.reserve(OI)
        self.assertEqual((result['allowed'], result['retry_at_ms']), (False, NOW + 60_000))

    def test_family_without_a_positive_limit_is_not_capped(self):
        policy = dict(G.ENDPOINT_FAMILY_POLICIES['futures_data_open_interest_hist'], limit=0)
        with mock.patch.dict(G.ENDPOINT_FAMILY_POLICIES, {'futures_data_open_interest_hist': policy}):
            self.write({'hosts': {HOST: self.host(quota_buckets={'futures_data_open_interest_hist': {
                'requests': self.requests(5000)}})}})
            result = self.reserve(OI)
        self.assertTrue(result['allowed'])
        self.assertEqual(result['endpoint_family_limit'], 0)


class StateFile(GuardCase):
    def test_legacy_schema_is_migrated(self):
        (self.dir / 'state.json').write_text(json.dumps({
            'schema_version': G.LEGACY_SCHEMA_VERSION, 'legacy_seeded': True, 'hosts': {HOST: {'inflight': 0}}}))
        self.reserve()
        state = self.state()
        self.assertEqual((state['schema_version'], state['migrated_from']), (G.SCHEMA_VERSION, G.LEGACY_SCHEMA_VERSION))

    def test_unknown_or_broken_state_starts_fresh(self):
        for raw in ('{"schema_version": "other", "hosts": {"x": 1}}', '[]', '{broken'):
            with self.subTest(raw=raw):
                (self.dir / 'state.json').write_text(raw)
                state = G._read_state()
                self.assertEqual(state['hosts'], {})
                self.assertEqual((state['schema_version'], state['scope'], state['legacy_seeded']),
                                 (G.SCHEMA_VERSION, 'hub_host_egress_shared', False))

    def test_read_fills_missing_sections(self):
        (self.dir / 'state.json').write_text(json.dumps({'schema_version': G.SCHEMA_VERSION,
                                                         'hosts': {HOST: {}, 'bad': 1}}))
        state = G._read_state()
        self.assertEqual((state['reservations'], state['recent_requests'], state['events']), ({}, {}, []))
        self.assertEqual(state['hosts'][HOST], {'quota_buckets': {}, 'last_rate_limit_observation': None})
        self.assertEqual(state['hosts']['bad'], 1)


class Prune(GuardCase):
    def reservation(self, started, weight=3, **fields):
        row = dict(host=HOST, route='/fapi/v1/klines', producer='p', weight=weight, started_at_ms=started)
        row.update(fields)
        return row

    def test_expired_reservation_is_returned(self):
        state = {'reservations': {'old': self.reservation(NOW - G.RESERVATION_TTL_MS - 1),
                                  'edge': self.reservation(NOW - G.RESERVATION_TTL_MS),
                                  'zero': self.reservation(0)},
                 'hosts': {HOST: self.host(inflight=3, reserved_weight=9)}}
        G._prune(state, NOW)
        self.assertEqual(set(state['reservations']), {'edge', 'zero'})
        host = state['hosts'][HOST]
        self.assertEqual((host['inflight'], host['reserved_weight']), (2, 6))
        self.assertEqual(host['counters'], {})

    def test_expired_reservation_without_weight_frees_one(self):
        old = self.reservation(NOW - G.RESERVATION_TTL_MS - 1)
        del old['weight']
        state = {'reservations': {'old': old}, 'hosts': {HOST: self.host(inflight=0, reserved_weight=0)}}
        G._prune(state, NOW)
        host = state['hosts'][HOST]
        self.assertEqual((host['inflight'], host['reserved_weight']), (0, 0))
        state = {'reservations': {'old': dict(old)}, 'hosts': {HOST: self.host(inflight=1, reserved_weight=4)}}
        G._prune(state, NOW)
        self.assertEqual(state['hosts'][HOST]['reserved_weight'], 3)

    def test_expired_safe_probe_counts_as_a_failed_probe(self):
        circuit = G._new_host_state(HOST)['circuit']
        circuit.update(state='half_open', probe_in_flight=True)
        state = {'reservations': {'probe': self.reservation(NOW - G.RESERVATION_TTL_MS - 1, route='/fapi/v1/time',
                                                             safe_probe=True)},
                 'hosts': {HOST: self.host(inflight=1, reserved_weight=3, circuit=circuit)}}
        G._prune(state, NOW)
        circuit = state['hosts'][HOST]['circuit']
        self.assertEqual((circuit['probe_in_flight'], circuit['safe_probe_failure_streak']), (False, 1))
        self.assertEqual(circuit['next_safe_probe_at_ms'], NOW + 600_000)
        self.assertEqual(circuit['last_safe_probe_result']['category'], 'SAFE_PROBE_RESERVATION_EXPIRED')
        self.assertEqual(state['hosts'][HOST]['counters'], {'SAFE_PROBE_RESERVATION_EXPIRED': 1})
        self.assertEqual(state['events'], [{
            'at': G._iso(NOW), 'host': HOST, 'route': '/fapi/v1/time', 'producer': 'p',
            'category': 'SAFE_PROBE_RESERVATION_EXPIRED', 'scope': 'local_guard_recovery', 'response_observed': False,
            'retry_at_ms': NOW + 600_000, 'reservation_id': 'probe'}])

    def test_half_open_probe_without_a_live_reservation_is_orphaned(self):
        circuit = G._new_host_state(HOST)['circuit']
        circuit.update(state='half_open', probe_in_flight=True)
        state = {'reservations': {'other': self.reservation(NOW, safe_probe=False)},
                 'hosts': {HOST: self.host(circuit=circuit)}}
        G._prune(state, NOW)
        circuit = state['hosts'][HOST]['circuit']
        self.assertFalse(circuit['probe_in_flight'])
        self.assertEqual(circuit['last_safe_probe_result']['category'], 'SAFE_PROBE_ORPHANED')
        self.assertEqual(state['hosts'][HOST]['counters'], {'SAFE_PROBE_ORPHANED': 1})
        self.assertEqual(state['events'][0]['category'], 'SAFE_PROBE_ORPHANED')
        self.assertEqual(state['events'][0]['producer'], G.SAFE_PROBE_PRODUCER)

    def test_live_probe_on_the_same_host_keeps_the_circuit(self):
        for host_name, orphaned in ((HOST, False), ('api.binance.com', True)):
            with self.subTest(host=host_name):
                circuit = G._new_host_state(HOST)['circuit']
                circuit.update(state='half_open', probe_in_flight=True)
                state = {'reservations': {'probe': dict(self.reservation(NOW, safe_probe=True), host=host_name)},
                         'hosts': {HOST: self.host(circuit=circuit)}}
                G._prune(state, NOW)
                self.assertEqual(state['hosts'][HOST]['circuit']['probe_in_flight'], not orphaned)

    def test_open_or_idle_circuit_is_not_orphaned(self):
        for fields in ({'state': 'open', 'probe_in_flight': True}, {'state': 'half_open', 'probe_in_flight': False}):
            with self.subTest(fields=fields):
                circuit = G._new_host_state(HOST)['circuit']
                circuit.update(fields)
                state = {'reservations': {}, 'hosts': {HOST: self.host(circuit=circuit)}}
                G._prune(state, NOW)
                self.assertEqual(state['hosts'][HOST]['counters'], {})
                self.assertNotIn('events', state)

    def test_recent_requests_are_kept_for_one_hour(self):
        state = {'recent_requests': {'a': NOW - 3_600_000, 'b': NOW - 3_600_001, 'c': None}}
        G._prune(state, NOW)
        self.assertEqual(state['recent_requests'], {'a': NOW - 3_600_000})

    def test_quota_buckets_are_pruned(self):
        bucket = {'window_ms': 1000, 'requests': [{'at_ms': NOW - 1000}, {'at_ms': NOW - 999}]}
        state = {'hosts': {HOST: self.host(quota_buckets={'f': bucket}), 'junk': 'x'}}
        G._prune(state, NOW)
        self.assertEqual(bucket['requests'], [{'at_ms': NOW - 999}])


class LegacySeed(GuardCase):
    def legacy(self, **cooldowns):
        (self.dir / 'legacy.json').write_text(json.dumps({'rate_limit_cooldowns': cooldowns}))

    def seed(self):
        state = {'hosts': {}}
        G._seed_legacy_circuit(state, NOW)
        return state

    def test_observed_418_opens_the_circuit(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'response_observed': True})
        state = self.seed()
        circuit = state['hosts'][HOST]['circuit']
        self.assertEqual((circuit['state'], circuit['ban_until_ms'], circuit['next_safe_probe_at_ms']),
                         ('open', NOW + 50, NOW + 50))
        self.assertTrue(state['legacy_seeded'])
        self.assertEqual(state['events'], [{
            'at': G._iso(NOW), 'host': HOST, 'route': 'legacy-v7-state', 'producer': 'binance_rate_limit_guard',
            'category': 'LEGACY_COOLDOWN_SEEDED', 'status': 418, 'retry_at_ms': NOW + 50,
            'source': 'legacy_rate_limit_cooldown'}])

    def test_observed_429_throttles_the_host(self):
        self.legacy(a={'status': 429, 'blocked_until_ms': NOW + 50, 'response_headers': {'retry-after': '1'}})
        host = self.seed()['hosts'][HOST]
        self.assertEqual((host['throttle_until_ms'], host['circuit']['state']), (NOW + 50, 'closed'))

    def test_the_latest_ban_wins(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'body_sha256': 'f' * 64},
                    b={'status': 418, 'blocked_until_ms': NOW + 90, 'response_observed': True},
                    c={'status': 418, 'blocked_until_ms': NOW + 70, 'response_observed': True})
        self.assertEqual(self.seed()['hosts'][HOST]['circuit']['ban_until_ms'], NOW + 90)

    def test_a_non_empty_body_alone_proves_the_ban(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'body_sha256': 'f' * 64})
        circuit = self.seed()['hosts'][HOST]['circuit']
        self.assertEqual((circuit['state'], circuit['ban_until_ms']), ('open', NOW + 50))

    def test_seeding_never_shortens_existing_waits(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'response_observed': True},
                    b={'status': 429, 'blocked_until_ms': NOW + 50, 'response_observed': True})
        host = G._new_host_state(HOST)
        host['throttle_until_ms'] = NOW + 500
        host['circuit'].update(ban_until_ms=NOW + 500, next_safe_probe_at_ms=NOW + 500)
        state = {'hosts': {HOST: host}}
        G._seed_legacy_circuit(state, NOW)
        host = state['hosts'][HOST]
        self.assertEqual((host['throttle_until_ms'], host['circuit']['ban_until_ms'],
                          host['circuit']['next_safe_probe_at_ms'], host['circuit']['state']),
                         (NOW + 500, NOW + 500, NOW + 500, 'open'))

    def test_unproven_expired_or_other_cooldowns_are_ignored(self):
        empty = hashlib.sha256(b'').hexdigest()
        cases = [{'status': 418, 'blocked_until_ms': NOW + 50},
                 {'status': 418, 'blocked_until_ms': NOW + 50, 'body_sha256': empty},
                 {'status': 418, 'blocked_until_ms': NOW, 'response_observed': True},
                 {'status': 500, 'blocked_until_ms': NOW + 50, 'response_observed': True},
                 'not a row']
        for row in cases:
            with self.subTest(row=row):
                self.legacy(a=row)
                state = self.seed()
                self.assertEqual(state, {'hosts': {}, 'legacy_seeded': True})

    def test_seeding_happens_once(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'response_observed': True})
        state = {'hosts': {}, 'legacy_seeded': True}
        G._seed_legacy_circuit(state, NOW)
        self.assertEqual(state, {'hosts': {}, 'legacy_seeded': True})

    def test_missing_or_broken_legacy_file(self):
        self.assertEqual(self.seed(), {'hosts': {}, 'legacy_seeded': True})
        (self.dir / 'legacy.json').write_text('{broken')
        self.assertEqual(self.seed(), {'hosts': {}, 'legacy_seeded': True})

    def test_first_reservation_reads_the_legacy_ban(self):
        self.legacy(a={'status': 418, 'blocked_until_ms': NOW + 50, 'response_observed': True})
        self.assertEqual(self.reserve()['reason'], 'HTTP_418_CIRCUIT_OPEN')


if __name__ == '__main__':
    unittest.main()
