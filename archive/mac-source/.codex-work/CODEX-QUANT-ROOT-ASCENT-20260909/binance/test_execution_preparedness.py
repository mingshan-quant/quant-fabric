"""Local journal tests; SSH stdin execution also uses installed Freqtrade methods."""
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from execution_preparedness import Coordinator, Deferred, Intent, Rejected, ROUTES
from guarded_clock_probe import clock_bounds, probe_once

try:
    import ccxt
    from freqtrade.exchange import Exchange
except ImportError:
    ccxt = Exchange = None


class InjectedFreqtradeAdapter:
    evidence_kind = 'INJECTED_FIXTURE_NOT_TESTNET'

    def __init__(self):
        self.calls = []
        self.responses = []
        self.last_client_id = None
        self.last_symbol = None
        self.engine = SimpleNamespace(
            _config={'dry_run': False},
            _get_params=lambda *args: {'newClientOrderId': self.last_client_id},
            amount_to_precision=lambda pair, amount: amount,
            _amount_to_contracts=lambda pair, amount: amount,
            _order_needs_price=lambda *args: True,
            price_to_precision=lambda pair, rate: rate,
            _lev_prep=lambda *args, **kwargs: None,
            _log_exchange_response=lambda *args: None,
            _order_contracts_to_amount=lambda order: order,
            exchange_has=lambda capability: True,
            _api=SimpleNamespace(create_order=self.create_order,
                                 fetch_order=self.fetch_order, cancel_order=self.cancel_order),
        )

    def response(self, action):
        self.calls.append(action)
        value = self.responses.pop(0)
        if isinstance(value, BaseException):
            raise value
        return dict({'id': 'fixture-order-1', 'clientOrderId': self.last_client_id,
                     'symbol': self.last_symbol, 'type': 'limit', 'average': 100,
                     'status': 'open', 'filled': '0'}, **value)

    def create_order(self, pair, kind, side, amount, price, params):
        assert params['newClientOrderId'] == self.last_client_id
        return self.response('submit')

    def fetch_order(self, order_id, pair, params):
        assert params['origClientOrderId'] == self.last_client_id
        return self.response('query')

    def cancel_order(self, order_id, pair, params):
        assert params['origClientOrderId'] == self.last_client_id
        return self.response('cancel')

    def prepare(self, intent, client_id):
        assert intent['product'] in ROUTES
        self.last_client_id, self.last_symbol = client_id, intent['symbol']

    def submit(self, intent, client_id, order_id):
        self.prepare(intent, client_id)
        if Exchange is None:
            return self.response('submit')
        return Exchange.create_order(self.engine, pair=intent['symbol'], ordertype='limit',
                                     side=intent['side'], amount=float(intent['quantity']),
                                     rate=float(intent['price']), leverage=1)

    def query(self, intent, client_id, order_id):
        self.prepare(intent, client_id)
        if Exchange is None:
            return self.response('query')
        # The coordinator owns retry budgets; do not nest Freqtrade's retrier.
        return Exchange.fetch_order.__wrapped__(self.engine, order_id or '', intent['symbol'],
                                                {'origClientOrderId': client_id})

    def cancel(self, intent, client_id, order_id):
        self.prepare(intent, client_id)
        if Exchange is None:
            return self.response('cancel')
        return Exchange.cancel_order.__wrapped__(self.engine, order_id or '', intent['symbol'],
                                                 {'origClientOrderId': client_id})


class StateMachineTests(unittest.TestCase):
    def setUp(self):
        self.network_guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        self.network_guard.start()
        self.addCleanup(self.network_guard.stop)
        self.now = 10000
        self.adapter = InjectedFreqtradeAdapter()
        self.engine = Coordinator(':memory:', self.adapter, lambda: self.now)
        self.addCleanup(self.engine.close)

    def submit(self, *responses, product='spot_testnet'):
        self.adapter.responses.extend(responses)
        return self.engine.submit(Intent('intent-1', product=product))

    def advance(self):
        self.now += 1001

    def test_submit_ack_dedup(self):
        self.assertEqual(self.submit({})['state'], 'OPEN')
        self.engine.submit(Intent('intent-1'))
        self.assertEqual(self.adapter.calls, ['submit'])

    def test_usdm_separate_product(self):
        self.assertEqual(self.submit({}, product='usdm_testnet')['state'], 'OPEN')
        with self.assertRaises(ValueError):
            self.engine.submit(Intent('intent-1', product='spot_testnet'))

    def test_identity_reuse_different_price_fails(self):
        self.submit({})
        with self.assertRaises(ValueError):
            self.engine.submit(Intent('intent-1', price='200'))
        self.assertEqual(self.adapter.calls, ['submit'])

    def test_partial_then_cancel_preserves_filled(self):
        self.submit({'filled': '0.0004'}, {'status': 'canceled', 'filled': '0.0004'})
        self.assertEqual(self.engine.get('intent-1')['state'], 'PARTIALLY_FILLED')
        row = self.engine.cancel('intent-1')
        self.assertEqual((row['state'], row['filled']), ('CANCELED', '0.0004'))

    def test_timeout_query_no_resubmit(self):
        error = ccxt.RequestTimeout('fixture-timeout') if ccxt else TimeoutError()
        row = self.submit(error, {'status': 'closed', 'filled': '0.001'})
        self.assertEqual(row['state'], 'SUBMIT_UNKNOWN')
        self.advance()
        self.assertEqual(self.engine.reconcile('intent-1')['state'], 'FILLED')
        self.engine.submit(Intent('intent-1'))
        self.assertEqual(self.adapter.calls, ['submit', 'query'])

    def test_cancel_timeout_then_reconcile(self):
        self.submit({}, TimeoutError(), {'status': 'canceled'})
        self.assertEqual(self.engine.cancel('intent-1')['state'], 'CANCEL_UNKNOWN')
        self.advance()
        self.assertEqual(self.engine.cancel('intent-1')['state'], 'CANCELED')
        self.assertEqual(self.adapter.calls, ['submit', 'cancel', 'query'])

    def test_cancel_fill_race(self):
        self.submit({}, {'status': 'closed', 'filled': '0.001'})
        self.assertEqual(self.engine.cancel('intent-1')['state'], 'FILLED')

    def test_rate_limit_retry_after(self):
        self.submit(Deferred(50000), {})
        self.now = 49999
        self.assertEqual(self.engine.reconcile('intent-1')['state'], 'SUBMIT_UNKNOWN')
        self.assertEqual(self.adapter.calls, ['submit'])
        self.now = 50000
        self.assertEqual(self.engine.reconcile('intent-1')['state'], 'OPEN')

    def test_ban_deadline_no_pressure(self):
        self.submit(Deferred(999999999, 'HTTP_418'))
        for _ in range(20):
            self.advance()
            self.engine.reconcile('intent-1')
        self.assertEqual(self.adapter.calls, ['submit'])

    def test_definitive_rejection(self):
        self.assertEqual(self.submit(Rejected())['state'], 'REJECTED')

    def test_not_found_stays_unknown_and_bounded(self):
        self.submit(*[TimeoutError() for _ in range(7)])
        for _ in range(10):
            self.advance()
            self.engine.reconcile('intent-1')
        row = self.engine.get('intent-1')
        self.assertEqual(row['state'], 'SUBMIT_UNKNOWN')
        self.assertEqual(row['error_category'], 'RECONCILE_BUDGET_EXHAUSTED')
        self.assertEqual(len(self.adapter.calls), 6)

    def test_fill_regression_rejected(self):
        self.submit({'filled': '0.0004'}, {'filled': '0.0001'})
        row = self.engine.reconcile('intent-1')
        self.assertEqual(row['filled'], '0.0004')
        self.assertEqual(row['error_category'], 'UNKNOWN_RECONCILE_REQUIRED')

    def test_mismatched_response_not_accepted(self):
        row = self.submit({'clientOrderId': 'not-this-intent'})
        self.assertEqual(row['state'], 'SUBMIT_UNKNOWN')

    def test_no_synthetic_cancel_fallback(self):
        self.submit({}, {}, {'id': None})
        self.engine.cancel('intent-1')
        row = self.engine.reconcile('intent-1')
        self.assertNotEqual(row['state'], 'CANCELED')

    def test_secrets_not_in_error_evidence(self):
        sentinel = 'DO_NOT_RECORD_PRIVATE_EXCEPTION_SENTINEL'
        self.submit(RuntimeError(sentinel))
        self.assertNotIn(sentinel, json.dumps(self.engine.get('intent-1')))

    def test_real_product_and_nonfixture_adapter_rejected(self):
        for product in ('spot', 'usdm', 'https://fapi.binance.com'):
            with self.assertRaises(ValueError):
                self.engine.submit(Intent(product, product=product))
        with self.assertRaises(ValueError):
            Coordinator(':memory:', SimpleNamespace(evidence_kind='ACTUAL_TESTNET'), lambda: 0)

    def test_nan_negative_and_zero_rejected(self):
        for value in ('NaN', '-1', '0', 'Infinity'):
            with self.assertRaises(ValueError):
                self.engine.submit(Intent(value, quantity=value))

    def test_terminal_dedup(self):
        self.submit({'status': 'closed', 'filled': '0.001'})
        self.engine.cancel('intent-1')
        self.engine.reconcile('intent-1')
        self.assertEqual(self.adapter.calls, ['submit'])

    def test_repeated_inconclusive_cancels_are_bounded(self):
        self.submit(*[{} for _ in range(20)])
        for _ in range(15):
            self.advance()
            self.engine.cancel('intent-1')
        self.assertEqual(len(self.adapter.calls), 6)
        self.assertEqual(self.engine.get('intent-1')['error_category'], 'RECONCILE_BUDGET_EXHAUSTED')


@unittest.skipIf(os.environ.get('QF_TEST_NO_DISK') == '1', 'remote readonly: local durable suite supplies disk proof')
class DurableLocalTests(unittest.TestCase):
    def test_hard_exit_after_intent_commit_before_ack(self):
        root = Path(__file__).resolve().parent / 'test-artifacts'
        root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as folder:
            path = str(Path(folder) / 'journal.sqlite')
            code = '''from execution_preparedness import Coordinator,Intent
import os,sys
class Crash:
    evidence_kind='INJECTED_FIXTURE_NOT_TESTNET'
    def submit(self,*args):os._exit(23)
c=Coordinator(sys.argv[1],Crash(),lambda:10000);c.submit(Intent('crash-intent'))
'''
            result = subprocess.run([sys.executable, '-B', '-c', code, path],
                                    cwd=Path(__file__).resolve().parent, check=False)
            self.assertEqual(result.returncode, 23)
            adapter = InjectedFreqtradeAdapter()
            adapter.responses = [{}]
            recovered = Coordinator(path, adapter, lambda: 20000)
            try:
                self.assertEqual(recovered.get('crash-intent')['state'], 'SUBMIT_UNKNOWN')
                recovered.submit(Intent('crash-intent'))
                recovered.reconcile('crash-intent')
                self.assertEqual(adapter.calls, ['query'])
            finally:
                recovered.close()

    def test_real_process_restart_and_dedup(self):
        root = Path(__file__).resolve().parent / 'test-artifacts'
        root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as folder:
            path = str(Path(folder) / 'journal.sqlite')
            adapter = InjectedFreqtradeAdapter()
            adapter.responses = [TimeoutError()]
            first = Coordinator(path, adapter, lambda: 10000)
            first.submit(Intent('durable-intent'))
            cid = first.get('durable-intent')['client_id']
            first.close()
            code = '''from execution_preparedness import Coordinator, Intent
from test_execution_preparedness import InjectedFreqtradeAdapter
import json,sys
a=InjectedFreqtradeAdapter();a.responses=[{'status':'closed','filled':'0.001'}]
c=Coordinator(sys.argv[1],a,lambda:20000)
c.submit(Intent('durable-intent'));r=c.reconcile('durable-intent')
print(json.dumps({'state':r['state'],'client_id':r['client_id'],'calls':a.calls}));c.close()
'''
            result = subprocess.check_output([sys.executable, '-B', '-c', code, path],
                                             cwd=Path(__file__).resolve().parent)
            result = json.loads(result)
            self.assertEqual(result, {'state': 'FILLED', 'client_id': cid, 'calls': ['query']})

    def test_two_connections_single_submit(self):
        root = Path(__file__).resolve().parent / 'test-artifacts'
        root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as folder:
            path = str(Path(folder) / 'journal.sqlite')
            a, b = InjectedFreqtradeAdapter(), InjectedFreqtradeAdapter()
            a.responses = [{}]
            one, two = Coordinator(path, a, lambda: 10000), Coordinator(path, b, lambda: 10000)
            try:
                one.submit(Intent('one'))
                two.submit(Intent('one'))
                self.assertEqual((a.calls, b.calls), (['submit'], []))
            finally:
                one.close(); two.close()


@unittest.skipIf(ccxt is None, 'runs against installed Hub ccxt, offline only')
class InstalledSignerTests(unittest.TestCase):
    def test_existing_sdk_hmac_and_routes(self):
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            for cls, api in ((ccxt.binance, 'private'), (ccxt.binanceusdm, 'fapiPrivate')):
                client = cls({'apiKey': 'fixture-only-not-a-key', 'secret': 'fixture-only-not-a-secret'})
                signed = client.sign('order', api, 'POST', {'symbol': 'BTCUSDT', 'side': 'BUY',
                                      'type': 'LIMIT', 'quantity': '0.001', 'price': '100',
                                      'timeInForce': 'GTC', 'recvWindow': 5000})
                encoded = signed.get('body') or urlsplit(signed['url']).query
                payload, signature = encoded.rsplit('&signature=', 1)
                self.assertEqual(signature, hmac.new(b'fixture-only-not-a-secret', payload.encode(), hashlib.sha256).hexdigest())
                values = parse_qs(payload)
                self.assertIn('timestamp', values)
                self.assertEqual(values['recvWindow'], ['5000'])


class ClockProbeTests(unittest.TestCase):
    def test_midpoint_bounds(self):
        result = clock_bounds(100100, 100000, 100200, 200)
        self.assertEqual(result['server_minus_local_bounds_ms'], [-100, 100])
        self.assertTrue(result['clock_only_recv_window_candidate'])
        self.assertFalse(result['signed_auth_proven'])

    def test_future_timestamp_stricter_than_recv_window(self):
        result = clock_bounds(99100, 100000, 100200, 200)
        self.assertFalse(result['clock_only_recv_window_candidate'])

    def test_clock_jump_rejected(self):
        self.assertFalse(clock_bounds(100000, 100000, 102000, 100)['sample_valid'])

    def test_guard_defer_never_retried(self):
        guard = SimpleNamespace(fetch_json=unittest.mock.Mock(side_effect=Deferred(900000)))
        identity = lambda: {'hostname': 'cloud-hub-01', 'region-id': 'cn-hongkong',
                            'instance-id': 'i-j6c5p1lit9c8w4oq4wlr', 'eipv4': '47.239.19.85'}
        result = probe_once('usdm', guard, coordination_reference='fixture', verify_identity=identity)
        self.assertEqual(guard.fetch_json.call_count, 1)
        self.assertEqual(result['status'], 'DEFERRED_OR_FAILED_NO_RETRY')
        self.assertEqual(result['retry_at_ms'], 900000)

    def test_identity_conflict_makes_zero_requests(self):
        guard = SimpleNamespace(fetch_json=unittest.mock.Mock())
        with self.assertRaises(ValueError):
            probe_once('usdm', guard, coordination_reference='fixture', verify_identity=lambda: {})
        guard.fetch_json.assert_not_called()


@unittest.skipUnless(os.environ.get('QF_TEST_NO_DISK') == '1', 'installed guard tested on Hub with memory-only state')
class InstalledGuardTests(unittest.TestCase):
    def setUp(self):
        path = '/opt/quant-fabric/10_scripts/binance_rate_limit_guard.py'
        spec = importlib.util.spec_from_file_location('existing_public_guard', path)
        self.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.guard)

    def test_open_ban_refuses_even_time(self):
        guard = self.guard
        host = guard._new_host_state('fapi.binance.com')
        host['circuit'].update(state='open', ban_until_ms=1000000)
        state = {'hosts': {'fapi.binance.com': host}, 'reservations': {}, 'recent_requests': {}}
        @contextmanager
        def memory_state(*args):
            yield state
        with patch.object(guard, '_locked_state', memory_state), patch.object(guard, '_now_ms', return_value=10000):
            result = guard.reserve_request('https://fapi.binance.com/fapi/v1/time', producer='fixture')
        self.assertFalse(result['allowed'])
        self.assertFalse(result['response_observed'])
        self.assertEqual(result['retry_at_ms'], 1000000)

    def test_recovery_backoff_capped_and_honors_deadline(self):
        guard = self.guard
        self.assertEqual([guard._safe_probe_backoff_ms(n) for n in (1, 2, 3, 20)],
                         [600000, 1200000, 2400000, 3600000])
        circuit = {'probe_in_flight': True}
        result = guard._safe_probe_failed(circuit, now_ms=10000,
                                          category='HTTP_418', retry_at_ms=9999999)
        self.assertEqual(result['retry_at_ms'], 9999999)
        self.assertFalse(circuit['probe_in_flight'])

    def test_half_open_blocks_non_recovery_route(self):
        guard = self.guard
        host = guard._new_host_state('fapi.binance.com')
        host['circuit'].update(state='open', ban_until_ms=1)
        state = {'hosts': {'fapi.binance.com': host}, 'reservations': {}, 'recent_requests': {}}
        @contextmanager
        def memory_state(*args):
            yield state
        with patch.object(guard, '_locked_state', memory_state), patch.object(guard, '_now_ms', return_value=10000):
            result = guard.reserve_request('https://fapi.binance.com/futures/data/basis', producer='fixture')
        self.assertFalse(result['allowed'])
        self.assertEqual(result['reason'], 'HTTP_418_SAFE_PROBE_REQUIRED')


if __name__ == '__main__':
    unittest.main(verbosity=2)
