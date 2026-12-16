"""Binance public-request guard: guarded fetch and the safe-probe recovery.

`fetch_bytes` and `fetch_json` reserve, send, and record the reply or the
failure; `safe_probe_recovery_status` reads the host circuit without sending
anything, and `run_safe_probe_recovery` sends the one allowed probe.  Each test
points the guard's state, lock and legacy files at a private temporary folder
and fixes the clock.  The network is never used: `urlopen` is replaced by a
stand-in, and any call the test did not hand a reply to fails the test.
"""
import io
import json
import socket
import sys
import tempfile
import unittest
import urllib.error
from email.message import Message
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
TIME = G.SAFE_PROBE_URL
INFO = 'https://fapi.binance.com/fapi/v1/exchangeInfo'


class Reply:
    def __init__(self, payload=b'{}', status=200, headers=None, has_status=True):
        self.payload = payload
        if has_status:
            self.status = status
        self.headers = headers or {}

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(url, code, reason='', headers=None, body=b'', broken=False):
    message = Message()
    for key, value in (headers or {}).items():
        message[key] = value
    error = urllib.error.HTTPError(url, code, reason, message, io.BytesIO(body))
    if broken:
        error.read = mock.Mock(side_effect=OSError('closed'))
    return error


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
        self.replies = []
        self.sent = []

        def urlopen(request, timeout=None):
            self.sent.append((request, timeout))
            if not self.replies:
                raise AssertionError('unexpected network call')
            reply = self.replies.pop(0)
            if isinstance(reply, BaseException):
                raise reply
            return reply

        patcher = mock.patch.object(G.urllib.request, 'urlopen', side_effect=urlopen)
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

    def with_host(self, circuit=None, routes=None, **fields):
        host = G._new_host_state(HOST)
        host.update(fields)
        host['circuit'].update(circuit or {})
        host['routes'] = routes or {}
        self.write({'hosts': {HOST: host}})

    @staticmethod
    def grace(until):
        return {'last_request_at_ms': 0, 'last_success_at_ms': 0, 'transient_until_ms': 0, 'transient_streak': 0,
                'last_category': None, 'counters': {}, 'rate_limit_streak': 1, 'rate_limit_until_ms': 0,
                'rate_limit_grace_until_ms': until}

    def guarded(self, call):
        with self.assertRaises(G.GuardedRequestError) as caught:
            call()
        return caught.exception

    @staticmethod
    def facts(error):
        return {'category': error.category, 'reason': error.reason, 'status': error.status, 'body': error.body,
                'headers': error.headers, 'retry_at_ms': error.retry_at_ms,
                'response_observed': error.response_observed, 'scope': error.scope,
                'endpoint_family': error.endpoint_family}


class Refused(GuardCase):
    def test_a_refused_reservation_sends_nothing(self):
        self.with_host(circuit={'state': 'open', 'ban_until_ms': NOW + 1})
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual(self.facts(error), {
            'category': 'RATE_LIMIT_418', 'reason': 'HTTP_418_CIRCUIT_OPEN', 'status': None, 'body': '',
            'headers': {}, 'retry_at_ms': NOW + 1, 'response_observed': False,
            'scope': 'local_guard_host_circuit', 'endpoint_family': None})
        self.assertEqual(str(error), 'RATE_LIMIT_418:HTTP_418_CIRCUIT_OPEN')
        self.assertEqual(self.sent, [])

    def test_a_bare_refusal_gets_default_words(self):
        for decision in ({'allowed': False}, {}, {'allowed': None, 'reservation_id': 'r'}):
            with self.subTest(decision=decision), mock.patch.object(G, 'reserve_request', return_value=decision):
                error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
                self.assertEqual(self.facts(error), {
                    'category': 'RATE_LIMIT_NEAR_LIMIT', 'reason': 'request_deferred', 'status': None, 'body': '',
                    'headers': {}, 'retry_at_ms': None, 'response_observed': False, 'scope': None,
                    'endpoint_family': None})
        self.assertEqual(self.sent, [])

    def test_every_refusal_fact_is_passed_on(self):
        decision = {'allowed': False, 'category': 'C', 'reason': 'R', 'status': 429, 'retry_at_ms': NOW + 3,
                    'response_observed': 1, 'scope': 'S', 'endpoint_family': 'F'}
        with mock.patch.object(G, 'reserve_request', return_value=decision):
            error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual(self.facts(error), {
            'category': 'C', 'reason': 'R', 'status': 429, 'body': '', 'headers': {}, 'retry_at_ms': NOW + 3,
            'response_observed': True, 'scope': 'S', 'endpoint_family': 'F'})

    def test_the_reservation_gets_the_weight_and_interval(self):
        with mock.patch.object(G, 'reserve_request', wraps=G.reserve_request) as spy:
            self.replies.extend([Reply(), Reply(b'[]')])
            G.fetch_bytes(KLINES, producer='p1')
            G.fetch_bytes(KLINES + '&x=1', producer='p2', weight=7, min_interval_seconds=0)
        self.assertEqual(spy.call_args_list, [
            mock.call(KLINES, producer='p1', weight=1, min_interval_seconds=30),
            mock.call(KLINES + '&x=1', producer='p2', weight=7, min_interval_seconds=0)])

    def test_the_interval_and_weight_reach_the_reservation(self):
        self.replies.append(Reply(b'1'))
        G.fetch_bytes(KLINES, producer='fixture', weight=6, min_interval_seconds=90)
        self.clock[0] = NOW + 89_999
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture', min_interval_seconds=90))
        self.assertEqual((error.category, error.retry_at_ms), ('DUPLICATE_REQUEST_SUPPRESSED', NOW + 90_000))
        self.assertEqual(self.host_state()['last_used_weight'], {})
        self.assertEqual(len(self.sent), 1)

    def test_the_default_interval_is_thirty_seconds(self):
        self.replies.append(Reply(b'1'))
        G.fetch_bytes(KLINES, producer='fixture')
        self.clock[0] = NOW + 29_999
        self.assertEqual(self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture')).retry_at_ms, NOW + 30_000)


class Sent(GuardCase):
    def test_a_good_reply_returns_the_bytes_and_frees_the_slot(self):
        self.replies.append(Reply(b'payload', headers={'X-MBX-USED-WEIGHT-1M': '3'}))
        self.assertEqual(G.fetch_bytes(KLINES, producer='fixture', weight=4), b'payload')
        request, timeout = self.sent[0]
        self.assertEqual((request.full_url, request.get_header('User-agent'), timeout),
                         (KLINES, 'quant-fabric-binance-rate-limit-guard/1', 20))
        state = self.state()
        host = state['hosts'][HOST]
        self.assertEqual((state['reservations'], host['inflight'], host['reserved_weight']), ({}, 0, 0))
        self.assertEqual((host['last_used_weight'], host['counters']), ({'1m': 3}, {'HTTP_OK': 1}))
        event = state['events'][-1]
        self.assertEqual((event['producer'], event['reservation_released'], event['status']), ('fixture', True, 200))

    def test_agent_and_timeout_are_passed_on(self):
        self.replies.append(Reply())
        G.fetch_bytes(KLINES, producer='fixture', timeout=3, user_agent='ua/9')
        request, timeout = self.sent[0]
        self.assertEqual((request.get_header('User-agent'), timeout), ('ua/9', 3))

    def test_a_reply_without_a_status_counts_as_200(self):
        for reply in (Reply(b'x', has_status=False), Reply(b'x', status=None), Reply(b'x', status=0)):
            with self.subTest(status=getattr(reply, 'status', 'missing')):
                self.write({})
                self.replies.append(reply)
                self.assertEqual(G.fetch_bytes(KLINES, producer='fixture', min_interval_seconds=0), b'x')
                self.assertEqual(self.state()['events'][-1]['status'], 200)

    def test_an_error_status_in_a_normal_reply_is_recorded_then_raised_as_a_route_failure(self):
        # Current behaviour: the reply is recorded as HTTP_404, but the error raised inside the
        # request block is caught by the general handler and raised again as a route failure.
        self.replies.append(Reply(b'nope', status=404, headers={'Server': 's', 'Content-Type': 'x'}))
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual(self.facts(error), {
            'category': 'TCP', 'reason': 'http_404:HTTP_404:http_error', 'status': None, 'body': '',
            'headers': {}, 'retry_at_ms': NOW + 5_000, 'response_observed': False,
            'scope': 'hub_host_route_failure', 'endpoint_family': None})
        self.assertIsInstance(error.__cause__, G.GuardedRequestError)
        self.assertEqual(self.facts(error.__cause__), {
            'category': 'HTTP_404', 'reason': 'http_error', 'status': 404, 'body': '', 'headers': {'server': 's'},
            'retry_at_ms': None, 'response_observed': True, 'scope': 'hub_host_egress_shared',
            'endpoint_family': None})
        state = self.state()
        self.assertEqual(state['reservations'], {})
        self.assertEqual(state['hosts'][HOST]['counters'].get('HTTP_404'), 1)
        self.assertEqual([event.get('status') for event in state['events']][-2:], [404, None])

    def test_a_399_reply_is_returned_and_a_400_reply_is_not(self):
        self.replies.append(Reply(b'moved', status=399))
        self.assertEqual(G.fetch_bytes(KLINES, producer='fixture'), b'moved')
        self.replies.append(Reply(b'bad', status=400))
        error = self.guarded(lambda: G.fetch_bytes(KLINES + '&x=1', producer='fixture'))
        self.assertEqual((error.__cause__.category, error.__cause__.status), ('HTTP_400', 400))

    def test_an_http_error_is_recorded_and_raised(self):
        cause = http_error(KLINES, 429, 'Too Many Requests', {'Retry-After': '7', 'Content-Type': 'x'}, b'slow down')
        self.replies.append(cause)
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual(self.facts(error), {
            'category': 'RATE_LIMIT_429', 'reason': 'Too Many Requests', 'status': 429, 'body': 'slow down',
            'headers': {'retry-after': '7'}, 'retry_at_ms': NOW + 7_000, 'response_observed': True,
            'scope': 'exchange_ip_throttle', 'endpoint_family': None})
        self.assertIs(error.__cause__, cause)
        state = self.state()
        self.assertEqual((state['reservations'], state['hosts'][HOST]['throttle_until_ms']), ({}, NOW + 7_000))
        self.assertIsNotNone(state['events'][-1]['body_sha256'])

    def test_a_ban_time_in_the_error_body_is_used(self):
        self.replies.append(http_error(KLINES, 418, "I'm a teapot", body=b'IP banned until 1793491830000'))
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual((error.category, error.retry_at_ms, error.scope),
                         ('RATE_LIMIT_418', NOW + 600_000, 'exchange_ip_ban'))
        self.assertEqual(self.host_state()['circuit']['state'], 'open')

    def test_an_unreadable_or_reasonless_error(self):
        self.replies.append(http_error(KLINES, 503, '', broken=True))
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual((error.category, error.reason, error.body, error.retry_at_ms),
                         ('HTTP_5XX', 'http_error', '', NOW + 5_000))
        self.assertIsNone(self.state()['events'][-1]['body_sha256'])

    def test_a_network_failure_is_classified_and_backs_off(self):
        cases = ((urllib.error.URLError(socket.gaierror(-2, 'Name or service not known')), 'DNS'),
                 (TimeoutError('timed out'), 'HTTP_TIMEOUT'),
                 (ConnectionResetError('reset by peer'), 'TCP'))
        for cause, category in cases:
            with self.subTest(category=category):
                self.write({})
                self.replies.append(cause)
                error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
                self.assertEqual(self.facts(error), {
                    'category': category, 'reason': str(cause), 'status': None, 'body': '', 'headers': {},
                    'retry_at_ms': NOW + 5_000, 'response_observed': False, 'scope': 'hub_host_route_failure',
                    'endpoint_family': None})
                self.assertIs(error.__cause__, cause)
                state = self.state()
                self.assertEqual(state['reservations'], {})
                self.assertEqual(state['hosts'][HOST]['routes'][ROUTE]['transient_until_ms'], NOW + 5_000)
                self.assertEqual(state['events'][-1]['detail'], str(cause))

    def test_a_long_failure_message_is_cut(self):
        self.replies.append(OSError('x' * 700))
        error = self.guarded(lambda: G.fetch_bytes(KLINES, producer='fixture'))
        self.assertEqual(error.reason, 'x' * 500)


class Json(GuardCase):
    def test_json_is_decoded_with_a_shorter_timeout(self):
        self.replies.append(Reply(b'{"a": [1, 2]}'))
        self.assertEqual(G.fetch_json(KLINES, producer='fixture'), {'a': [1, 2]})
        self.assertEqual(self.sent[0][1], 12)

    def test_options_are_passed_on(self):
        self.replies.append(Reply(b'[]'))
        with mock.patch.object(G, 'reserve_request', wraps=G.reserve_request) as spy:
            G.fetch_json(KLINES, producer='fixture', timeout=4, user_agent='ua/2', weight=5, min_interval_seconds=0)
        spy.assert_called_once_with(KLINES, producer='fixture', weight=5, min_interval_seconds=0)
        request, timeout = self.sent[0]
        self.assertEqual((request.get_header('User-agent'), timeout), ('ua/2', 4))
        self.replies.append(Reply(b'[]'))
        G.fetch_json(KLINES, producer='fixture', min_interval_seconds=0)
        self.assertEqual(len(self.sent), 2)

    def test_json_defaults(self):
        with mock.patch.object(G, 'fetch_bytes', return_value=b'[1]') as fetch:
            self.assertEqual(G.fetch_json(KLINES, producer='fixture'), [1])
        fetch.assert_called_once_with(KLINES, producer='fixture', timeout=12,
                                      user_agent='quant-fabric-binance-rate-limit-guard/1', weight=1,
                                      min_interval_seconds=30)

    def test_exchange_info_limits_are_recorded(self):
        rows = [{'rateLimitType': 'REQUEST_WEIGHT', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 2400}]
        self.replies.append(Reply(json.dumps({'rateLimits': rows}).encode()))
        G.fetch_json(INFO, producer='fixture')
        host = self.host_state()
        self.assertEqual((host['dynamic_limits'], host['limit_basis']), ([dict(rows[0], window_ms=60_000)],
                                                                       'exchange_info'))

    def test_other_routes_or_shapes_record_no_limits(self):
        rows = [{'rateLimitType': 'REQUEST_WEIGHT', 'intervalNum': 1, 'interval': 'MINUTE', 'limit': 2400}]
        cases = ((KLINES, {'rateLimits': rows}), (INFO, [{'rateLimits': rows}]),
                 (INFO + 'X', {'rateLimits': rows}))
        for url, value in cases:
            with self.subTest(url=url, shape=type(value).__name__):
                self.write({})
                self.replies.append(Reply(json.dumps(value).encode()))
                self.assertEqual(G.fetch_json(url, producer='fixture'), value)
                self.assertEqual(self.host_state()['dynamic_limits'], [])

    def test_bad_json_still_records_the_reply(self):
        self.replies.append(Reply(b'not json'))
        with self.assertRaises(ValueError):
            G.fetch_json(KLINES, producer='fixture')
        self.assertEqual(self.host_state()['counters'], {'HTTP_OK': 1})


class Status(GuardCase):
    def status(self, url=TIME):
        result = G.safe_probe_recovery_status(url)
        self.assertEqual(self.sent, [])
        return result

    def test_a_closed_circuit_has_recovered(self):
        self.assertEqual(self.status(), {
            'host': HOST, 'safe_probe_url': TIME, 'checked_at': G._iso(NOW), 'circuit_state': 'closed',
            'ban_until_ms': 0, 'throttle_until_ms': 0, 'route_grace_until_ms': 0, 'probe_in_flight': False,
            'next_safe_probe_at_ms': 0, 'last_safe_probe_result': None, 'response_observed': False,
            'action': 'NO_ACTION', 'semantic_state': 'RECOVERED'})

    def test_a_route_grace_keeps_a_closed_circuit_in_grace(self):
        self.with_host(routes={ROUTE: self.grace(NOW + 10), '/b': self.grace(NOW + 30), '/c': 'bad'},
                       circuit={'ban_until_ms': NOW + 99})
        result = self.status()
        self.assertEqual((result['action'], result['semantic_state'], result['retry_at_ms'],
                          result['route_grace_until_ms'], result['ban_until_ms']),
                         ('NO_ACTION', 'GRACE', NOW + 30, NOW + 30, NOW + 99))

    def test_a_grace_that_ended_is_recovered(self):
        self.with_host(routes={ROUTE: self.grace(NOW)})
        result = self.status()
        self.assertEqual((result['semantic_state'], result['route_grace_until_ms']), ('RECOVERED', NOW))
        self.assertNotIn('retry_at_ms', result)

    def test_an_active_ban(self):
        self.with_host(circuit={'state': 'open', 'ban_until_ms': NOW + 9}, throttle_until_ms=NOW + 99)
        result = self.status()
        self.assertEqual((result['action'], result['semantic_state'], result['retry_at_ms']),
                         ('NO_ACTION', 'REAL_EXCHANGE_418_ACTIVE', NOW + 9))

    def test_a_throttle_after_the_ban(self):
        for state in ('open', 'half_open'):
            with self.subTest(state=state):
                self.with_host(circuit={'state': state, 'ban_until_ms': NOW, 'next_safe_probe_at_ms': NOW + 99},
                               throttle_until_ms=NOW + 9)
                result = self.status()
                self.assertEqual((result['semantic_state'], result['retry_at_ms'], result['throttle_until_ms']),
                                 ('RATE_LIMIT_BACKOFF', NOW + 9, NOW + 9))

    def test_a_probe_in_flight(self):
        self.with_host(circuit={'state': 'half_open'})
        self.assertTrue(G.reserve_request(TIME, producer='fixture')['allowed'])
        result = self.status()
        self.assertEqual((result['probe_in_flight'], result['semantic_state'], result['retry_at_ms']),
                         (True, 'SAFE_PROBE_IN_PROGRESS', NOW + 5_000))

    def test_a_probe_backoff(self):
        self.with_host(circuit={'state': 'half_open', 'next_safe_probe_at_ms': NOW + 9})
        result = self.status()
        self.assertEqual((result['action'], result['semantic_state'], result['retry_at_ms']),
                         ('NO_ACTION', 'RATE_LIMIT_BACKOFF', NOW + 9))

    def test_an_open_or_half_open_circuit_may_probe(self):
        for state, ban in (('open', NOW), ('open', 0), ('half_open', NOW + 9)):
            with self.subTest(state=state, ban=ban):
                self.with_host(circuit={'state': state, 'ban_until_ms': ban, 'next_safe_probe_at_ms': NOW},
                               throttle_until_ms=NOW)
                result = self.status()
                self.assertEqual((result['action'], result['semantic_state'], result['retry_at_ms']),
                                 ('SAFE_PROBE_ELIGIBLE', 'SAFE_PROBE_ELIGIBLE', NOW))

    def test_an_unknown_circuit_state_waits(self):
        for state, shown in (('stuck', 'stuck'), ('', 'unknown')):
            with self.subTest(state=state):
                self.with_host(circuit={'state': state})
                result = self.status()
                self.assertEqual((result['circuit_state'], result['action'], result['semantic_state'],
                                  result['retry_at_ms']),
                                 (shown, 'NO_ACTION', 'LOCAL_GUARD_DEFERRED', NOW + 600_000))

    def test_the_host_comes_from_the_probe_url(self):
        result = self.status('https://api.binance.com/api/v3/time')
        self.assertEqual((result['host'], result['safe_probe_url']), ('api.binance.com',
                                                                      'https://api.binance.com/api/v3/time'))
        self.assertIn('api.binance.com', self.state()['hosts'])


class Recovery(GuardCase):
    def test_nothing_is_sent_unless_a_probe_is_allowed(self):
        self.with_host(circuit={'state': 'open', 'ban_until_ms': NOW + 9})
        self.assertEqual(G.run_safe_probe_recovery(), G.safe_probe_recovery_status())
        self.assertEqual(self.sent, [])

    def test_any_status_other_than_eligible_is_returned_as_is(self):
        for before in ({'action': 'NO_ACTION', 'semantic_state': 'GRACE'}, {'action': 'OTHER'}, {}):
            with self.subTest(before=before), \
                    mock.patch.object(G, 'safe_probe_recovery_status', return_value=before) as status, \
                    mock.patch.object(G, 'fetch_json') as fetch:
                self.assertIs(G.run_safe_probe_recovery(url='u'), before)
                status.assert_called_once_with('u')
                fetch.assert_not_called()

    def test_a_good_probe_closes_the_circuit(self):
        self.with_host(circuit={'state': 'open', 'ban_until_ms': NOW, 'ban_streak': 2})
        self.replies.append(Reply(b'{"serverTime": 1793491230123}'))
        result = G.run_safe_probe_recovery()
        request, timeout = self.sent[0]
        self.assertEqual((request.full_url, request.get_header('User-agent'), timeout),
                         (TIME, 'quant-fabric-binance-safe-probe/1', 8))
        self.assertEqual((result['action'], result['semantic_state'], result['host_probe_outcome'],
                          result['response_observed'], result['server_time'], result['circuit_state']),
                         ('SAFE_PROBE_RECOVERED', 'RECOVERED', 'RECOVERED', True, 1793491230123, 'closed'))
        self.assertEqual(result['last_safe_probe_result']['outcome'], 'RECOVERED')
        state = self.state()
        self.assertEqual(state['hosts'][HOST]['circuit']['last_safe_probe_result'], result['last_safe_probe_result'])
        self.assertEqual(state['events'][-1]['producer'], G.SAFE_PROBE_PRODUCER)
        self.assertEqual(list(state['recent_requests'].values()), [NOW])

    def test_a_good_probe_with_a_route_grace_still_recovers(self):
        self.with_host(circuit={'state': 'half_open'}, routes={ROUTE: self.grace(NOW + 9)})
        self.replies.append(Reply(b'[]'))
        result = G.run_safe_probe_recovery(producer='mine', timeout=2)
        self.assertEqual((result['action'], result['semantic_state'], result['retry_at_ms'], result['server_time']),
                         ('SAFE_PROBE_RECOVERED', 'GRACE', NOW + 9, None))
        self.assertEqual((self.sent[0][1], self.state()['events'][-1]['producer']), (2, 'mine'))

    def test_a_probe_followed_by_another_state_is_only_completed(self):
        eligible = {'action': 'SAFE_PROBE_ELIGIBLE', 'semantic_state': 'SAFE_PROBE_ELIGIBLE'}
        later = {'action': 'NO_ACTION', 'semantic_state': 'RATE_LIMIT_BACKOFF', 'retry_at_ms': NOW + 9}
        with mock.patch.object(G, 'safe_probe_recovery_status', side_effect=[eligible, later]), \
                mock.patch.object(G, 'fetch_json', return_value={'serverTime': 5}) as fetch:
            result = G.run_safe_probe_recovery(url='https://x.example/fapi/v1/time')
        self.assertEqual(result, {'action': 'SAFE_PROBE_COMPLETED', 'semantic_state': 'RATE_LIMIT_BACKOFF',
                                  'retry_at_ms': NOW + 9, 'host_probe_outcome': 'RECOVERED',
                                  'response_observed': True, 'server_time': 5})
        fetch.assert_called_once_with('https://x.example/fapi/v1/time', producer=G.SAFE_PROBE_PRODUCER,
                                      timeout=8, user_agent='quant-fabric-binance-safe-probe/1', weight=1,
                                      min_interval_seconds=60)

    def test_a_banned_probe_is_deferred(self):
        self.with_host(circuit={'state': 'half_open'})
        self.replies.append(http_error(TIME, 418, "I'm a teapot"))
        result = G.run_safe_probe_recovery()
        self.assertEqual((result['action'], result['guard_category'], result['guard_reason'], result['status'],
                          result['response_observed'], result['scope'], result['semantic_state']),
                         ('SAFE_PROBE_DEFERRED', 'RATE_LIMIT_418', "I'm a teapot", 418, True, 'exchange_ip_ban',
                          'REAL_EXCHANGE_418_ACTIVE'))

    def test_an_unreachable_probe_is_deferred(self):
        self.with_host(circuit={'state': 'half_open'})
        self.replies.append(urllib.error.URLError('connection refused'))
        result = G.run_safe_probe_recovery()
        self.assertEqual((result['action'], result['guard_category'], result['status'], result['response_observed'],
                          result['scope'], result['semantic_state']),
                         ('SAFE_PROBE_DEFERRED', 'TCP', None, False, 'hub_host_route_failure', 'RATE_LIMIT_BACKOFF'))

    def test_an_unreadable_probe_reply_is_invalid(self):
        self.with_host(circuit={'state': 'half_open'})
        self.replies.append(Reply(b'<html>'))
        result = G.run_safe_probe_recovery()
        self.assertEqual((result['action'], result['response_observed'], result['semantic_state']),
                         ('SAFE_PROBE_RESPONSE_INVALID', True, 'RECOVERED'))
        self.assertTrue(result['detail'].startswith('Expecting value'))

    def test_an_invalid_detail_is_cut(self):
        eligible = {'action': 'SAFE_PROBE_ELIGIBLE'}
        with mock.patch.object(G, 'safe_probe_recovery_status', side_effect=[eligible, {'semantic_state': 'X'}]), \
                mock.patch.object(G, 'fetch_json', side_effect=TypeError('y' * 300)):
            result = G.run_safe_probe_recovery()
        self.assertEqual(result, {'semantic_state': 'X', 'action': 'SAFE_PROBE_RESPONSE_INVALID',
                                  'response_observed': True, 'detail': 'y' * 240})


class Snapshot(GuardCase):
    def test_the_snapshot_is_a_detached_copy_of_the_locked_state(self):
        self.with_host(throttle_until_ms=NOW + 1)
        snapshot = G.state_snapshot()
        saved = self.state()
        self.assertEqual(saved.pop('updated_at'), G._iso(NOW))
        self.assertEqual(snapshot, saved)
        snapshot['hosts'][HOST]['throttle_until_ms'] = 0
        self.assertEqual(G.state_snapshot()['hosts'][HOST]['throttle_until_ms'], NOW + 1)


class Classify(unittest.TestCase):
    def test_each_failure_kind(self):
        url_error = urllib.error.URLError
        cases = (
            (socket.gaierror(-2, 'no name'), 'DNS'),
            (G.ssl.SSLError('bad handshake'), 'TLS'),
            (TimeoutError('slow'), 'HTTP_TIMEOUT'),
            (socket.timeout('slow'), 'HTTP_TIMEOUT'),
            (url_error(socket.gaierror(-3, 'again')), 'DNS'),
            (url_error(G.ssl.SSLError('x')), 'TLS'),
            (url_error('SSL alert'), 'TLS'),
            (url_error('Timed Out while reading'), 'HTTP_TIMEOUT'),
            (url_error('connection refused'), 'TCP'),
            (url_error('certificate verify failed'), 'TCP'),
            (OSError('Timed out'), 'HTTP_TIMEOUT'),
            (OSError('read TIMEOUT'), 'HTTP_TIMEOUT'),
            (OSError('SSL closed'), 'TLS'),
            (OSError('bad Certificate'), 'TLS'),
            (OSError('reset by peer'), 'TCP'),
            (ValueError(''), 'TCP'),
        )
        for error, category in cases:
            with self.subTest(error=repr(error)):
                self.assertEqual(G.classify_exception(error), category)

    def test_a_url_error_without_a_reason_reads_itself(self):
        quiet = type('Quiet', (urllib.error.URLError,), {'__str__': lambda self: self.words})
        for words, category in (('ssl gone', 'TLS'), ('timed out', 'HTTP_TIMEOUT'), ('refused', 'TCP')):
            with self.subTest(words=words):
                error = quiet('x')
                del error.reason
                error.words = words
                self.assertEqual(G.classify_exception(error), category)

if __name__ == '__main__':
    unittest.main()
