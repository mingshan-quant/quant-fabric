"""No real credentials or network. Validate guard input redaction and request caps."""
from contextlib import contextmanager
import json
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from authorized_readonly_probe import SafeRequestBoundary, ACCOUNT_PATH, TIME_PATH, HOST, safe_account, safe_headers
from sdk_demo_adapter import make_usdm_demo_client


class FakeGuard:
    def __init__(self, state='closed'):
        self.calls = []
        self.state = {'hosts': {'fapi.binance.com': {'circuit': {'state': state}}}}

    @contextmanager
    def _locked_state(self, now_ms=None):
        yield self.state

    def reserve_request(self, url, **kwargs):
        with self._locked_state():
            self.calls.append(('reserve', url, kwargs))
            return {'allowed': True, 'weight': kwargs['weight'], 'reservation_id': 'fixture-reservation'}

    def observe_response(self, url, **kwargs):
        self.calls.append(('response', url, kwargs))

    def observe_exception(self, url, **kwargs):
        self.calls.append(('exception', url, kwargs))

    def _banned_until_ms(self, body):
        return 9999999999999


class BoundaryTests(unittest.TestCase):
    def test_signed_data_never_reaches_guard_or_evidence(self):
        guard = FakeGuard()
        value = {'canTrade': True, 'canWithdraw': False, 'balance': 'PRIVATE_BALANCE', 'key': 'PRIVATE_KEY'}
        response = SimpleNamespace(status_code=200, headers={'X-MBX-USED-WEIGHT-1M': '6',
            'Set-Cookie': 'PRIVATE_COOKIE', 'X-PRIVATE': 'PRIVATE_HEADER'}, json=lambda: value)
        sent = []
        def request(*args, **kwargs):
            sent.append(kwargs)
            return response
        boundary = SafeRequestBoundary(guard, request)
        url = HOST + ACCOUNT_PATH + '?timestamp=1000&recvWindow=5000&signature=PRIVATE_SIGNATURE'
        boundary('GET', url, headers={'X-MBX-APIKEY': 'PRIVATE_KEY'})
        text = json.dumps({'calls': guard.calls, 'records': boundary.records})
        self.assertNotIn('PRIVATE_', text)
        self.assertNotIn('signature=', text)
        self.assertFalse(sent[0]['allow_redirects'])
        self.assertEqual(boundary.records[0]['account_metadata'], {'canTrade': True, 'canWithdraw': False})
        self.assertEqual(guard.calls[0][2]['weight'], 5)
        with self.assertRaises(RuntimeError):
            boundary('GET', url)
        self.assertEqual(boundary.counts[ACCOUNT_PATH], 1)

    def test_open_or_half_open_guard_zero_requests(self):
        for state in ('open', 'half_open'):
            sent = []
            boundary = SafeRequestBoundary(FakeGuard(state), lambda *a, **kw: sent.append(1))
            with self.assertRaises(RuntimeError):
                boundary('GET', HOST + TIME_PATH)
            self.assertEqual(sent, [])

    def test_unsafe_routes_methods_and_queries_rejected(self):
        boundary = SafeRequestBoundary(FakeGuard(), lambda *a, **kw: self.fail('unexpected request'))
        for method, url in [('POST', HOST + ACCOUNT_PATH), ('GET', HOST + '/fapi/v1/order'),
                            ('GET', 'https://demo-fapi.binance.com' + TIME_PATH),
                            ('GET', HOST + TIME_PATH + '?apiKey=PRIVATE')]:
            with self.assertRaises(RuntimeError):
                boundary(method, url)

    def test_418_sanitized_ban_deadline_no_body(self):
        guard = FakeGuard()
        response = SimpleNamespace(status_code=418, headers={}, text='PRIVATE_SIGNATURE',
                                   json=lambda: {'code': -1003, 'msg': 'PRIVATE_KEY'})
        boundary = SafeRequestBoundary(guard, lambda *a, **kw: response)
        boundary('GET', HOST + TIME_PATH)
        text = json.dumps([guard.calls, boundary.records])
        self.assertNotIn('PRIVATE_', text)
        observed = guard.calls[-1][2]
        self.assertEqual(observed['body'], '')
        self.assertTrue(observed['headers']['retry-after'].isdigit())

    def test_transport_error_is_sanitized_no_retry(self):
        guard = FakeGuard()
        def fail(*args, **kwargs):
            raise OSError('PRIVATE_SIGNATURE_URL')
        boundary = SafeRequestBoundary(guard, fail)
        with self.assertRaises(RuntimeError):
            boundary('GET', HOST + TIME_PATH)
        self.assertNotIn('PRIVATE_', json.dumps([guard.calls, boundary.records]))
        self.assertEqual(boundary.counts[TIME_PATH], 1)

    def test_projection_drops_unexpected_types(self):
        self.assertEqual(safe_account({'canTrade': 'PRIVATE_KEY', 'canDeposit': True}), {'canDeposit': True})
        self.assertEqual(safe_headers({'X-MBX-USED-WEIGHT-1M': 'PRIVATE_KEY'}), {})


class NativeDemoTests(unittest.TestCase):
    def test_installed_ccxt_native_demo_routes_without_network(self):
        try:
            import ccxt
        except ImportError:
            self.skipTest('installed SDK tested on Hub')
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            client = make_usdm_demo_client(ccxt.binanceusdm)
            self.assertEqual(client.urls['api']['fapiPrivate'], 'https://demo-fapi.binance.com/fapi/v1')
            self.assertEqual(client.urls['api']['fapiPrivateV3'], 'https://demo-fapi.binance.com/fapi/v3')
            self.assertTrue(client.options['enableDemoTrading'])
            self.assertFalse(client.isSandboxModeEnabled)
            self.assertFalse(client.apiKey)
            self.assertFalse(client.secret)
            # Production client is a separate fresh object and remains untouched.
            production = ccxt.binanceusdm()
            self.assertEqual(production.urls['api']['fapiPrivate'], 'https://fapi.binance.com/fapi/v1')
            production.session.close()
            client.session.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
