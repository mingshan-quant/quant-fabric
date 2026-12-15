"""Binding tests for LiveAccountRoot's signed net-target commission check.

_check_target_account_fee accepts only a fresh, byte-exact commission read
for the order's symbol with rates in [-1, 1]; _target_account_fee captures
it only for an order without a registered commission read.
"""
import json
import sys
import unittest
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import executor.live_account_v1 as L  # noqa: E402
from executor.account_gate_v1 import stamp  # noqa: E402
from producer.contract_v1 import ContractError, sha256  # noqa: E402

NOW = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
ORDER = {'pair': 'BTC/USDT:USDT', 'client_order_id': 'c1'}
check = L.LiveAccountRoot._check_target_account_fee


def source(maker='0.0002', taker='0.0004', *, symbol='BTCUSDT', age=timedelta(seconds=5), **over):
    raw = json.dumps({'symbol': symbol, 'makerCommissionRate': maker, 'takerCommissionRate': taker}).encode()
    value = {'endpoint': '/fapi/v1/commissionRate', 'received_at': stamp(NOW - age),
             'body_base64': b64encode(raw).decode(), 'bytes': len(raw), 'sha256': sha256(raw)}
    value.update(over)
    return value


class CheckTargetAccountFee(unittest.TestCase):
    def test_fee_is_the_larger_rate_floored_at_zero(self):
        for maker, taker, fee in (('0.0002', '0.0004', '0.0004'), ('0.0005', '0.0001', '0.0005'),
                                  ('-0.0001', '-0.0002', '0')):
            with self.subTest(maker=maker, taker=taker):
                src = source(maker, taker)
                self.assertEqual(check(ORDER, src, now=NOW),
                                 {'client_order_id': 'c1', 'fee_rate': fee, 'source': src})

    def test_age_window_is_zero_to_twenty_seconds_inclusive(self):
        for age in (timedelta(0), timedelta(seconds=20)):
            with self.subTest(age=age):
                check(ORDER, source(age=age), now=NOW)
        for age in (timedelta(seconds=20, milliseconds=1), timedelta(milliseconds=-1)):
            with self.subTest(age=age):
                with self.assertRaisesRegex(ContractError, 'live_net_account_fee_source'):
                    check(ORDER, source(age=age), now=NOW)

    def test_each_source_mismatch_alone_is_refused(self):
        cases = {'endpoint': source(endpoint='/fapi/v1/leverageBracket'), 'bytes': source(bytes=1),
                 'sha256': source(sha256='0' * 64), 'symbol': source(symbol='ETHUSDT')}
        for name, src in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(ContractError, 'live_net_account_fee_source'):
                    check(ORDER, src, now=NOW)

    def test_rate_bounds_are_inclusive_for_each_rate(self):
        for maker, taker in (('-1', '0'), ('1', '0'), ('0', '-1'), ('0', '1')):
            with self.subTest(maker=maker, taker=taker):
                check(ORDER, source(maker, taker), now=NOW)
        for maker, taker in (('-1.0001', '0'), ('1.0001', '0'), ('0', '-1.0001'), ('0', '1.0001')):
            with self.subTest(maker=maker, taker=taker):
                with self.assertRaisesRegex(ContractError, 'live_net_account_fee_source'):
                    check(ORDER, source(maker, taker), now=NOW)


class TargetAccountFee(unittest.TestCase):
    def root(self, record=None, sources=None):
        root = L.LiveAccountRoot.__new__(L.LiveAccountRoot)
        root.record = record or {}
        root.clock = lambda: NOW
        calls = []

        def commission(symbol, timeout):
            calls.append((symbol, timeout))
            return {'sources': [source()] if sources is None else sources}
        return root, SimpleNamespace(commission=commission), calls

    def test_captures_fee_for_unregistered_order(self):
        root, reader, calls = self.root()
        self.assertEqual(root._target_account_fee(reader, ORDER)['fee_rate'], '0.0004')
        self.assertEqual(calls, [('BTCUSDT', 3)])

    def test_no_order_or_registered_read_skips_venue(self):
        root, reader, calls = self.root()
        self.assertIsNone(root._target_account_fee(reader, None))
        root, reader, calls = self.root({'execution_commission_read': {}})
        self.assertIsNone(root._target_account_fee(reader, ORDER))
        self.assertEqual(calls, [])

    def test_bad_reads_become_none(self):
        for name, sources in (('two sources', [source(), source()]), ('stale', [source(age=timedelta(seconds=30))]),
                              ('bad rate', [source('x')])):
            with self.subTest(name):
                root, reader, _ = self.root(sources=sources)
                try:
                    self.assertIsNone(root._target_account_fee(reader, ORDER))
                except ContractError:
                    self.fail('ContractError escaped')


if __name__ == '__main__':
    unittest.main()
