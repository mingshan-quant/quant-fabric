"""Binance public-request guard: what is recorded after a reply or a failure.

`observe_exchange_info`, `observe_response` and `observe_exception` write what
came back into the shared state: limits, bans, throttles, back-offs, the safe
probe result and the event log.  Each test points the guard's state, lock and
legacy files at a private temporary folder and fixes the clock.  No request is
sent: replies are handed in as plain values.
"""
import hashlib
import json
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

NOW = 1_793_491_230_000
HOST = 'fapi.binance.com'
KLINES = 'https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=1h'
ROUTE = '/fapi/v1/klines'
TIME = 'https://fapi.binance.com/fapi/v1/time'
OI_FAMILY = 'futures_data_open_interest_hist'
OI_PATH = G.ENDPOINT_FAMILY_POLICIES[OI_FAMILY]['path']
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

    def host_state(self):
        return self.state()['hosts'][HOST]

    def route_state(self, route=ROUTE):
        return self.host_state()['routes'][route]

    @staticmethod
    def route(**fields):
        route = {'last_request_at_ms': 0, 'last_success_at_ms': 0, 'transient_until_ms': 0, 'transient_streak': 0,
                 'last_category': None, 'counters': {}, 'rate_limit_streak': 0, 'rate_limit_until_ms': 0,
                 'rate_limit_grace_until_ms': 0}
        route.update(fields)
        return route

    def with_host(self, circuit=None, routes=None, **fields):
        host = G._new_host_state(HOST)
        host.update(fields)
        host['circuit'].update(circuit or {})
        host['routes'] = routes or {}
        self.write({'hosts': {HOST: host}})

    def probe(self, **circuit):
        self.with_host(circuit=dict({'state': 'half_open'}, **circuit))
        reserved = G.reserve_request(TIME, producer='fixture')
        self.assertTrue(reserved['allowed'])
        return reserved['reservation_id']

    def respond(self, status, headers=None, body='', url=KLINES, rid=None):
        return G.observe_response(url, producer='fixture', reservation_id=rid, status=status,
                                  headers=headers, body=body)

    def failure(self, category='TIMEOUT', detail='', url=KLINES, rid=None):
        return G.observe_exception(url, producer='fixture', reservation_id=rid, category=category, detail=detail)


class ExchangeInfo(GuardCase):
    ROWS = [{'rateLimitType': 'REQUEST_WEIGHT', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 2400},
            {'rateLimitType': None, 'intervalNum': '10', 'interval': 'second', 'limit': 300},
            'not a row',
            {'rateLimitType': 'ORDERS', 'intervalNum': 0, 'interval': 'MINUTE', 'limit': 5},
            {'rateLimitType': 'ORDERS', 'intervalNum': 1, 'interval': 'WEEK', 'limit': 5},
            {'rateLimitType': 'ORDERS', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 0},
            {'rateLimitType': 'ORDERS', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': '5'}]
    KEPT = [{'rateLimitType': 'REQUEST_WEIGHT', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 2400,
             'window_ms': 60_000},
            {'rateLimitType': '', 'intervalNum': '10', 'interval': 'second', 'limit': 300, 'window_ms': 10_000}]

    def test_usable_rows_are_kept_and_become_the_limit_basis(self):
        result = G.observe_exchange_info('https://FAPI.binance.com/fapi/v1/exchangeInfo', self.ROWS)
        self.assertEqual(result, {'host': HOST, 'dynamic_limits': self.KEPT, 'limit_basis': 'exchange_info'})
        host = self.host_state()
        self.assertEqual((host['dynamic_limits'], host['limit_basis']), (self.KEPT, 'exchange_info'))
        self.assertEqual(self.state()['updated_at'], G._iso(NOW))

    def test_a_reply_without_usable_rows_keeps_what_was_known(self):
        for rows in (None, [], [self.ROWS[2], self.ROWS[5]]):
            with self.subTest(rows=rows):
                self.with_host(dynamic_limits=self.KEPT[:1], limit_basis='exchange_info')
                result = G.observe_exchange_info('https://fapi.binance.com/fapi/v1/exchangeInfo', rows)
                self.assertEqual(result, {'host': HOST, 'dynamic_limits': [], 'limit_basis': 'exchange_info'})
                self.assertEqual(self.host_state()['dynamic_limits'], self.KEPT[:1])

    def test_a_fresh_host_reports_the_fallback_basis(self):
        result = G.observe_exchange_info('https://api.binance.com/api/v3/exchangeInfo', [])
        self.assertEqual(result['limit_basis'], 'local_conservative_fallback_until_exchange_observation')
        self.assertEqual(list(self.state()['hosts']), ['api.binance.com'])


class Success(GuardCase):
    HEADERS = {'X-MBX-USED-WEIGHT-1M': '7', 'Server': 's', 'Content-Type': 'application/json'}
    SELECTED = {'x-mbx-used-weight-1m': '7', 'server': 's'}

    def test_a_good_reply_is_recorded(self):
        result = self.respond(200, self.HEADERS, body='abc')
        sha = hashlib.sha256(b'abc').hexdigest()
        self.assertEqual(result, {
            'category': 'HTTP_OK', 'status': 200, 'retry_at_ms': None, 'headers': self.SELECTED,
            'used_weight': {'1m': 7}, 'endpoint_family': None, 'scope': 'hub_host_egress_shared',
            'response_observed': True, 'body_sha256': sha})
        state = self.state()
        host = state['hosts'][HOST]
        self.assertEqual((host['last_used_weight'], host['last_response_headers'], host['last_response_at']),
                         ({'1m': 7}, self.SELECTED, G._iso(NOW)))
        self.assertEqual(host['counters'], {'HTTP_OK': 1})
        route = host['routes'][ROUTE]
        self.assertEqual((route['last_category'], route['counters'], route['last_success_at_ms']),
                         ('HTTP_OK', {'HTTP_OK': 1}, NOW))
        self.assertEqual(state['events'], [{
            'at': G._iso(NOW), 'host': HOST, 'route': ROUTE, 'producer': 'fixture', 'status': 200,
            'category': 'HTTP_OK', 'retry_at_ms': None, 'headers': self.SELECTED, 'endpoint_family': None,
            'scope': 'hub_host_egress_shared', 'response_observed': True, 'body_sha256': sha,
            'reservation_released': False, 'safe_probe': False, 'safe_probe_result': None}])

    def test_counts_add_up_per_route_and_host(self):
        self.respond(200)
        self.respond(204)
        self.respond(404)
        host = self.host_state()
        self.assertEqual(host['counters'], {'HTTP_OK': 2, 'HTTP_404': 1})
        self.assertEqual(host['routes'][ROUTE]['counters'], {'HTTP_OK': 2, 'HTTP_404': 1})
        self.assertEqual(host['routes'][ROUTE]['last_category'], 'HTTP_404')

    def test_an_empty_body_has_no_hash_and_missing_weights_keep_the_last(self):
        self.with_host(last_used_weight={'1m': 30})
        result = self.respond(200, {'Server': 's'})
        self.assertIsNone(result['body_sha256'])
        self.assertEqual(result['used_weight'], {})
        self.assertEqual(self.host_state()['last_used_weight'], {'1m': 30})

    def test_success_clears_throttle_and_transient_backoff(self):
        for status in (200, 399):
            with self.subTest(status=status):
                self.with_host(throttle_until_ms=NOW + 9, throttle_streak=3,
                               routes={ROUTE: self.route(transient_until_ms=NOW + 9, transient_streak=2)})
                self.assertEqual(self.respond(status)['category'], 'HTTP_OK')
                host = self.host_state()
                self.assertEqual((host['throttle_until_ms'], host['throttle_streak']), (0, 0))
                route = host['routes'][ROUTE]
                self.assertEqual((route['transient_until_ms'], route['transient_streak']), (0, 0))

    def test_other_statuses_clear_nothing(self):
        for status, category in ((199, 'HTTP_199'), (400, 'HTTP_400'), (404, 'HTTP_404'), (600, 'HTTP_600')):
            with self.subTest(status=status):
                self.with_host(throttle_until_ms=NOW + 9, throttle_streak=3,
                               routes={ROUTE: self.route(transient_until_ms=NOW + 9, transient_streak=2)})
                result = self.respond(status)
                self.assertEqual((result['category'], result['retry_at_ms'], result['scope']),
                                 (category, None, 'hub_host_egress_shared'))
                host = self.host_state()
                self.assertEqual((host['throttle_until_ms'], host['throttle_streak']), (NOW + 9, 3))
                route = host['routes'][ROUTE]
                self.assertEqual((route['transient_until_ms'], route['transient_streak'],
                                  route['last_success_at_ms']), (NOW + 9, 2, 0))

    def test_a_418_streak_is_forgiven_only_after_its_grace(self):
        for grace, cleared in ((NOW + 1, False), (NOW, True), (NOW - 1, True)):
            with self.subTest(grace=grace):
                self.with_host(routes={ROUTE: self.route(rate_limit_streak=2, rate_limit_until_ms=NOW - 5,
                                                         rate_limit_grace_until_ms=grace)})
                self.respond(200)
                route = self.route_state()
                expected = (0, 0, 0) if cleared else (2, NOW - 5, grace)
                self.assertEqual((route['rate_limit_streak'], route['rate_limit_until_ms'],
                                  route['rate_limit_grace_until_ms']), expected)

    def test_success_closes_a_half_open_circuit_on_any_route(self):
        self.probe(ban_until_ms=NOW - 1, ban_streak=3, next_safe_probe_at_ms=NOW + 5, safe_probe_failure_streak=2)
        in_progress = self.host_state()['circuit']['last_safe_probe_result']
        self.respond(200)
        circuit = self.host_state()['circuit']
        self.assertEqual((circuit['state'], circuit['ban_until_ms'], circuit['ban_streak'],
                          circuit['probe_in_flight']), ('closed', 0, 0, False))
        self.assertEqual((circuit['next_safe_probe_at_ms'], circuit['safe_probe_failure_streak'],
                          circuit['last_safe_probe_result']), (NOW + 5, 2, in_progress))
        self.assertEqual(in_progress['outcome'], 'IN_PROGRESS')
        self.assertFalse(self.state()['events'][-1]['safe_probe'])

    def test_success_leaves_a_closed_or_open_circuit_alone(self):
        for state in ('closed', 'open'):
            with self.subTest(state=state):
                self.with_host(circuit={'state': state, 'ban_until_ms': NOW + 50, 'ban_streak': 3})
                self.respond(200)
                circuit = self.host_state()['circuit']
                self.assertEqual((circuit['state'], circuit['ban_until_ms'], circuit['ban_streak']),
                                 (state, NOW + 50, 3))

    def test_a_good_safe_probe_reports_recovery(self):
        rid = self.probe(next_safe_probe_at_ms=NOW + 5, safe_probe_failure_streak=2)
        self.respond(200, url=TIME, rid=rid)
        circuit = self.host_state()['circuit']
        recovered = {'at': G._iso(NOW), 'category': 'SAFE_PROBE_RECOVERED', 'outcome': 'RECOVERED',
                     'status': 200, 'retry_at_ms': None}
        self.assertEqual((circuit['state'], circuit['next_safe_probe_at_ms'], circuit['safe_probe_failure_streak'],
                          circuit['last_safe_probe_at_ms'], circuit['last_safe_probe_result']),
                         ('closed', 0, 0, NOW, recovered))
        event = self.state()['events'][-1]
        self.assertEqual((event['safe_probe'], event['safe_probe_result'], event['reservation_released']),
                         (True, recovered, True))
        self.assertEqual(self.state()['reservations'], {})

    def test_a_probe_route_on_a_closed_circuit_is_an_ordinary_reply(self):
        self.respond(200, url=TIME)
        circuit = self.host_state()['circuit']
        self.assertEqual((circuit['last_safe_probe_at_ms'], circuit['last_safe_probe_result']), (0, None))
        event = self.state()['events'][-1]
        self.assertEqual((event['safe_probe'], event['safe_probe_result']), (False, None))

    def test_a_4xx_safe_probe_is_a_failed_probe(self):
        rid = self.probe()
        self.respond(400, url=TIME, rid=rid)
        circuit = self.host_state()['circuit']
        self.assertEqual((circuit['state'], circuit['next_safe_probe_at_ms'], circuit['last_safe_probe_result']),
                         ('half_open', NOW + 600_000,
                          {'at': G._iso(NOW), 'category': 'HTTP_400', 'outcome': 'FAILED_OR_DEFERRED',
                           'retry_at_ms': NOW + 600_000, 'detail': 'safe_probe_non_success_response'}))


    def test_the_reservation_is_released(self):
        reserved = G.reserve_request(KLINES, producer='fixture', weight=4)
        self.respond(200, rid=reserved['reservation_id'])
        state = self.state()
        self.assertEqual(state['reservations'], {})
        self.assertEqual((state['hosts'][HOST]['inflight'], state['hosts'][HOST]['reserved_weight']), (0, 0))
        self.assertTrue(state['events'][-1]['reservation_released'])
        self.respond(200, rid='unknown')
        self.assertFalse(self.state()['events'][-1]['reservation_released'])

    def test_the_event_log_keeps_the_latest_entries(self):
        self.write({'events': [{'n': index} for index in range(G.EVENT_LIMIT)]})
        self.respond(200)
        events = self.state()['events']
        self.assertEqual(len(events), G.EVENT_LIMIT)
        self.assertEqual(events[0], {'n': 1})
        self.assertEqual(events[-1]['category'], 'HTTP_OK')


class Ban(GuardCase):
    def observation(self, retry, source, body_sha=None, headers=None, route=ROUTE, family=None):
        return {'observed_at': G._iso(NOW), 'status': 418, 'response_observed': True, 'scope': 'exchange_ip_ban',
                'host': HOST, 'route': route, 'endpoint_family': family, 'producer': 'fixture',
                'retry_at_ms': retry, 'ban_horizon_source': source, 'body_sha256': body_sha,
                'response_headers': headers or {}}

    def test_a_first_418_opens_the_circuit_for_two_minutes(self):
        self.with_host(circuit={'probe_in_flight': True})
        result = self.respond(418)
        retry = NOW + 120_000
        self.assertEqual(result, {
            'category': 'RATE_LIMIT_418', 'status': 418, 'retry_at_ms': retry, 'headers': {}, 'used_weight': {},
            'endpoint_family': None, 'scope': 'exchange_ip_ban', 'response_observed': True, 'body_sha256': None})
        host = self.host_state()
        circuit = host['circuit']
        self.assertEqual((circuit['state'], circuit['probe_in_flight'], circuit['ban_streak'],
                          circuit['ban_until_ms'], circuit['next_safe_probe_at_ms']),
                         ('open', False, 1, retry, retry))
        route = host['routes'][ROUTE]
        self.assertEqual((route['rate_limit_streak'], route['rate_limit_until_ms'],
                          route['rate_limit_grace_until_ms']), (1, retry, retry + 7_200_000))
        self.assertEqual(host['last_rate_limit_observation'], self.observation(retry, 'fallback'))
        self.assertEqual((host['counters'], route['counters'], route['last_category']),
                         ({'RATE_LIMIT_418': 1}, {'RATE_LIMIT_418': 1}, 'RATE_LIMIT_418'))
        event = self.state()['events'][-1]
        self.assertEqual((event['scope'], event['retry_at_ms'], event['status']), ('exchange_ip_ban', retry, 418))

    def test_repeat_bans_double_up_to_a_cap(self):
        for streak, seconds in ((1, 240), (3, 960), (11, 245_760), (12, 245_760), (20, 245_760)):
            with self.subTest(previous=streak):
                self.with_host(circuit={'ban_streak': streak})
                self.assertEqual(self.respond(418)['retry_at_ms'], NOW + seconds * 1000)
                self.assertEqual(self.host_state()['circuit']['ban_streak'], streak + 1)

    def test_route_grace_doubles_up_to_a_cap(self):
        for streak, hours in ((0, 2), (1, 4), (2, 8), (3, 16), (4, 16), (9, 16)):
            with self.subTest(previous=streak):
                self.with_host(routes={ROUTE: self.route(rate_limit_streak=streak)})
                retry = self.respond(418)['retry_at_ms']
                route = self.route_state()
                self.assertEqual((route['rate_limit_streak'], route['rate_limit_grace_until_ms']),
                                 (streak + 1, retry + hours * 3_600_000))

    def test_retry_after_sets_the_ban_end(self):
        result = self.respond(418, {'Retry-After': '30', 'Date': 'd', 'Content-Type': 'text/html'})
        self.assertEqual(result['retry_at_ms'], NOW + 30_000)
        self.assertEqual(self.host_state()['last_rate_limit_observation'],
                         self.observation(NOW + 30_000, 'retry_after', headers={'retry-after': '30', 'date': 'd'}))

    def test_a_later_ban_time_in_the_body_wins(self):
        for stamp, until in (('1793491290000', NOW + 60_000), ('1793491290', NOW + 60_000)):
            with self.subTest(stamp=stamp):
                self.with_host()
                body = f'Way too much request weight used; IP banned until {stamp}.'
                result = self.respond(418, {'Retry-After': '30'}, body=body)
                self.assertEqual(result['retry_at_ms'], until)
                sha = hashlib.sha256(body.encode()).hexdigest()
                self.assertEqual(self.host_state()['last_rate_limit_observation'],
                                 self.observation(until, 'response_body', sha, {'retry-after': '30'}))

    def test_an_earlier_body_time_does_not_shorten_the_ban(self):
        result = self.respond(418, body=f'IP banned until {NOW + 1}')
        self.assertEqual(result['retry_at_ms'], NOW + 120_000)

    def test_a_body_without_a_ban_time_is_not_named_as_the_source(self):
        body = 'Too many requests.'
        self.respond(418, body=body)
        self.assertEqual(self.host_state()['last_rate_limit_observation'],
                         self.observation(NOW + 120_000, 'fallback', hashlib.sha256(body.encode()).hexdigest()))

    def test_a_family_route_is_named(self):
        result = self.respond(418, url=OI)
        self.assertEqual(result['endpoint_family'], OI_FAMILY)
        self.assertEqual(self.host_state()['last_rate_limit_observation'],
                         self.observation(NOW + 120_000, 'fallback', route=OI_PATH, family=OI_FAMILY))

    def test_a_failed_safe_probe_waits_the_longer_of_ban_and_probe_backoff(self):
        for retry_after, expected in (('30', NOW + 600_000), ('900', NOW + 900_000)):
            with self.subTest(retry_after=retry_after):
                rid = self.probe()
                self.respond(418, {'Retry-After': retry_after}, url=TIME, rid=rid)
                circuit = self.host_state()['circuit']
                failed = {'at': G._iso(NOW), 'category': 'RATE_LIMIT_418', 'outcome': 'FAILED_OR_DEFERRED',
                          'retry_at_ms': expected, 'detail': 'safe_probe_non_success_response'}
                self.assertEqual((circuit['state'], circuit['probe_in_flight'], circuit['safe_probe_failure_streak'],
                                  circuit['next_safe_probe_at_ms'], circuit['last_safe_probe_at_ms'],
                                  circuit['last_safe_probe_result']),
                                 ('open', False, 1, expected, NOW, failed))
                self.assertEqual(self.state()['events'][-1]['safe_probe_result'], failed)


class Throttle(GuardCase):
    def test_a_first_429_throttles_the_host_for_a_minute(self):
        result = self.respond(429, {'X-MBX-USED-WEIGHT-1M': '2401'})
        self.assertEqual(result, {
            'category': 'RATE_LIMIT_429', 'status': 429, 'retry_at_ms': NOW + 60_000,
            'headers': {'x-mbx-used-weight-1m': '2401'}, 'used_weight': {'1m': 2401}, 'endpoint_family': None,
            'scope': 'exchange_ip_throttle', 'response_observed': True, 'body_sha256': None})
        host = self.host_state()
        self.assertEqual((host['throttle_streak'], host['throttle_until_ms']), (1, NOW + 60_000))
        self.assertEqual(host['last_rate_limit_observation'], {
            'observed_at': G._iso(NOW), 'status': 429, 'response_observed': True, 'scope': 'exchange_ip_throttle',
            'host': HOST, 'route': ROUTE, 'endpoint_family': None, 'producer': 'fixture',
            'retry_at_ms': NOW + 60_000, 'ban_horizon_source': 'fallback', 'body_sha256': None,
            'response_headers': {'x-mbx-used-weight-1m': '2401'}})
        self.assertEqual(host['circuit']['state'], 'closed')
        self.assertEqual(self.state()['events'][-1]['scope'], 'exchange_ip_throttle')

    def test_repeat_throttles_double_up_to_fifteen_minutes(self):
        for streak, seconds in ((1, 120), (4, 900), (5, 900), (9, 900)):
            with self.subTest(previous=streak):
                self.with_host(throttle_streak=streak)
                self.assertEqual(self.respond(429)['retry_at_ms'], NOW + seconds * 1000)

    def test_retry_after_is_named_as_the_source(self):
        self.respond(429, {'retry-after': '5'})
        observation = self.host_state()['last_rate_limit_observation']
        self.assertEqual((observation['retry_at_ms'], observation['ban_horizon_source']), (NOW + 5_000, 'retry_after'))


class ServerError(GuardCase):
    def test_a_5xx_backs_the_route_off(self):
        for status in (500, 503, 599):
            with self.subTest(status=status):
                self.with_host()
                result = self.respond(status)
                self.assertEqual((result['category'], result['retry_at_ms'], result['scope']),
                                 ('HTTP_5XX', NOW + 5_000, 'hub_host_egress_shared'))
                route = self.route_state()
                self.assertEqual((route['transient_streak'], route['transient_until_ms']), (1, NOW + 5_000))
                self.assertIsNone(self.host_state()['last_rate_limit_observation'])

    def test_repeat_failures_double_up_to_a_cap(self):
        for streak, seconds in ((1, 10), (5, 160), (6, 160), (12, 160)):
            with self.subTest(previous=streak):
                self.with_host(routes={ROUTE: self.route(transient_streak=streak)})
                self.assertEqual(self.respond(502)['retry_at_ms'], NOW + seconds * 1000)

    def test_retry_after_overrides_the_backoff(self):
        self.assertEqual(self.respond(503, {'Retry-After': '20'})['retry_at_ms'], NOW + 20_000)

    def test_a_5xx_safe_probe_is_a_failed_probe(self):
        rid = self.probe(safe_probe_failure_streak=1)
        self.respond(503, url=TIME, rid=rid)
        circuit = self.host_state()['circuit']
        self.assertEqual((circuit['state'], circuit['probe_in_flight'], circuit['safe_probe_failure_streak'],
                          circuit['next_safe_probe_at_ms']), ('half_open', False, 2, NOW + 1_200_000))
        self.assertEqual(circuit['last_safe_probe_result']['category'], 'HTTP_5XX')


class Failure(GuardCase):
    def test_a_failure_backs_the_route_off_and_is_logged(self):
        result = self.failure('TIMEOUT', detail='x' * 300)
        self.assertEqual(result, {'category': 'TIMEOUT', 'retry_at_ms': NOW + 5_000, 'endpoint_family': None,
                                  'scope': 'hub_host_route_failure', 'response_observed': False})
        host = self.host_state()
        route = host['routes'][ROUTE]
        self.assertEqual((route['transient_streak'], route['transient_until_ms'], route['last_category'],
                          route['counters']), (1, NOW + 5_000, 'TIMEOUT', {}))
        self.assertEqual(host['counters'], {'TIMEOUT': 1})
        self.assertEqual(self.state()['events'], [{
            'at': G._iso(NOW), 'host': HOST, 'route': ROUTE, 'endpoint_family': None, 'producer': 'fixture',
            'category': 'TIMEOUT', 'scope': 'hub_host_route_failure', 'response_observed': False,
            'retry_at_ms': NOW + 5_000, 'detail': 'x' * 240, 'reservation_released': False,
            'safe_probe': False, 'safe_probe_result': None}])

    def test_repeat_failures_double_up_to_a_cap(self):
        for streak, seconds in ((1, 10), (4, 80), (5, 160), (6, 160), (30, 160)):
            with self.subTest(previous=streak):
                self.with_host(routes={ROUTE: self.route(transient_streak=streak)})
                self.assertEqual(self.failure()['retry_at_ms'], NOW + seconds * 1000)
                self.assertEqual(self.route_state()['transient_streak'], streak + 1)

    def test_a_family_route_is_named(self):
        self.assertEqual(self.failure(url=OI)['endpoint_family'], OI_FAMILY)

    def test_a_probe_route_failure_on_a_closed_circuit_is_not_a_probe(self):
        self.failure(url=TIME)
        circuit = self.host_state()['circuit']
        self.assertEqual((circuit['safe_probe_failure_streak'], circuit['last_safe_probe_result']), (0, None))
        self.assertFalse(self.state()['events'][-1]['safe_probe'])

    def test_a_failed_safe_probe_is_recorded(self):
        rid = self.probe()
        self.failure('DNS', detail='lookup failed', url=TIME, rid=rid)
        circuit = self.host_state()['circuit']
        failed = {'at': G._iso(NOW), 'category': 'DNS', 'outcome': 'FAILED_OR_DEFERRED',
                  'retry_at_ms': NOW + 600_000, 'detail': 'lookup failed'}
        self.assertEqual((circuit['state'], circuit['probe_in_flight'], circuit['safe_probe_failure_streak'],
                          circuit['next_safe_probe_at_ms'], circuit['last_safe_probe_result']),
                         ('half_open', False, 1, NOW + 600_000, failed))
        event = self.state()['events'][-1]
        self.assertEqual((event['safe_probe'], event['safe_probe_result'], event['reservation_released']),
                         (True, failed, True))

    def test_a_probe_wait_shorter_than_the_route_backoff_is_raised(self):
        rid = self.probe()
        with mock.patch.object(G, '_safe_probe_backoff_ms', return_value=1_000):
            self.failure(url=TIME, rid=rid)
        self.assertEqual(self.host_state()['circuit']['next_safe_probe_at_ms'], NOW + 5_000)

    def test_an_ordinary_route_failure_leaves_the_circuit_alone(self):
        self.probe()
        before = self.host_state()['circuit']
        self.failure()
        self.assertEqual(self.host_state()['circuit'], before)
        self.assertTrue(before['probe_in_flight'])

    def test_the_reservation_is_released(self):
        reserved = G.reserve_request(KLINES, producer='fixture', weight=2)
        self.failure(rid=reserved['reservation_id'])
        state = self.state()
        self.assertEqual((state['reservations'], state['hosts'][HOST]['inflight']), ({}, 0))
        self.assertTrue(state['events'][-1]['reservation_released'])


if __name__ == '__main__':
    unittest.main()
