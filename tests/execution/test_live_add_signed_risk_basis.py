"""The signed basis a live ADD's combined risk is computed from.

Before a live target ADD, LiveAccountRoot._signed_add_risk reads the signed
position and symbol configuration and refuses unless the symbol is on isolated
margin with automatic margin top-up off, at the order's leverage, with exactly
one position and one configuration, both received within 20 seconds and with
intact bytes. No test ran this function. The risk formula itself
(position_policy.live_target_add_risk) has its own tests, so it is recorded
here, not recomputed. Synthetic receipts only; no key, network or order.
"""
from base64 import b64encode
from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from executor.account_gate_v1 import stamp
from executor.live_account_v1 import LiveAccountRoot
from producer.contract_v1 import ContractError

NOW = datetime(2026, 12, 15, 3, tzinfo=timezone.utc)
SYMBOL = 'ETHUSDT'
ORDER = {'pair': 'ETH/USDT:USDT', 'leverage': '2', 'action': 'ADD'}
TRADE = {'stop_loss': 1900.5}
BASIS = 'live_net_add_signed_risk_basis_changed'


def receipt(endpoint, value, *, age=0, raw=None):
    raw = raw if raw is not None else json.dumps(value).encode()
    return {'endpoint': endpoint, 'body_base64': b64encode(raw).decode(), 'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(), 'received_at': stamp(NOW - timedelta(seconds=age))}


def config(**change):
    value = {'symbol': SYMBOL, 'marginType': 'ISOLATED', 'isAutoAddMargin': False, 'leverage': 2,
             'maxNotionalValue': '250000'}
    value.update(change)
    return value


def position(symbol=SYMBOL):
    return {'symbol': symbol, 'positionAmt': '0.007', 'isolatedMargin': '7'}


class SignedAddRiskBasis(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def recorded(order, **kwargs):
            self.calls.append((order, kwargs))
            return {'risk': 'recorded'}
        patcher = patch('executor.position_policy.live_target_add_risk', recorded)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_basis(self, *, positions=None, configs=None, position_age=0, sources=None):
        position_source = receipt('/fapi/v3/positionRisk', positions or [position()], age=position_age)
        if sources is None:
            sources = [position_source] + [receipt('/fapi/v1/symbolConfig', c) for c in
                                           (configs if configs is not None else [[config()]])]
        venue = {'positions': positions if positions is not None else [position(), position('BTCUSDT')],
                 'sources': sources}
        root = SimpleNamespace(venue=venue, _signed_entry_bracket=lambda source, now: {'bracket': source})
        return LiveAccountRoot._signed_add_risk(root, ORDER, TRADE, 'BRACKET', '0.0005', NOW)

    def refused(self, why=BASIS, **kwargs):
        with self.assertRaisesRegex(ContractError, why):
            self.run_basis(**kwargs)
        self.assertEqual(self.calls, [])

    def test_isolated_basis_reaches_the_risk_formula_with_the_signed_inputs(self):
        risk, position_receipt, config_receipt = self.run_basis(
            configs=[[config(), config(symbol='BTCUSDT', marginType='CROSSED')]])
        self.assertEqual(risk, {'risk': 'recorded'})
        self.assertEqual(position_receipt['endpoint'], '/fapi/v3/positionRisk')
        self.assertEqual(config_receipt['endpoint'], '/fapi/v1/symbolConfig')
        (order, kwargs), = self.calls
        self.assertEqual(order, ORDER)
        self.assertEqual(kwargs, {'position': position(), 'bracket': {'bracket': 'BRACKET'}, 'leverage': '2',
                                  'stop_price': '1900.5', 'fee_rate': '0.0005', 'liquidation_buffer': '0',
                                  'maximum_notional': '250000'})

    def test_auto_add_margin_reported_as_text_false_is_accepted(self):
        self.run_basis(configs=[[config(isAutoAddMargin='false')]])
        self.assertEqual(len(self.calls), 1)

    def test_cross_margin_is_refused(self):
        self.refused(configs=[[config(marginType='CROSSED')]])

    def test_automatic_margin_top_up_is_refused(self):
        for value in (True, 'true', None):
            with self.subTest(value=value):
                self.refused(configs=[[config(isAutoAddMargin=value)]])

    def test_leverage_other_than_the_order_is_refused(self):
        self.refused(configs=[[config(leverage=3)]])

    def test_position_count_must_be_exactly_one(self):
        self.refused(positions=[position('BTCUSDT')])
        self.refused(positions=[position(), position()])

    def test_configuration_count_must_be_exactly_one(self):
        self.refused(configs=[[config(symbol='BTCUSDT')]])
        self.refused(configs=[[config()], [config()]])
        self.refused(configs=[])

    def test_receipts_older_than_twenty_seconds_or_from_the_future_are_refused(self):
        self.refused(position_age=21)
        self.refused(position_age=-1)
        stale = receipt('/fapi/v1/symbolConfig', [config()], age=21)
        self.refused(sources=[receipt('/fapi/v3/positionRisk', [position()]), stale])

    def test_configuration_bytes_that_do_not_match_their_digest_are_refused(self):
        tampered = receipt('/fapi/v1/symbolConfig', [config()])
        tampered['sha256'] = '0' * 64
        self.refused('live_net_add_signed_symbol_changed',
                     sources=[receipt('/fapi/v3/positionRisk', [position()]), tampered])

    def test_missing_or_duplicate_position_receipt_fails_closed(self):
        for sources in ([receipt('/fapi/v1/symbolConfig', [config()])],
                        [receipt('/fapi/v3/positionRisk', [position()])] * 2
                        + [receipt('/fapi/v1/symbolConfig', [config()])]):
            with self.subTest(n=len(sources)), self.assertRaises(ValueError):
                self.run_basis(sources=sources)
        self.assertEqual(self.calls, [])


if __name__ == '__main__':
    unittest.main()
