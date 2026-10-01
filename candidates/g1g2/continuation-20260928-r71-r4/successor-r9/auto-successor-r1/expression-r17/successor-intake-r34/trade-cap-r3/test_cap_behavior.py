"""Offline tests of pinned official parser bytes, not economic trials."""
import ast
import copy
from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import textwrap
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'official_qf_research_cashflow.py'
PIN = 'bd4d0960a2b93b692e20adf639c263fc1b561ad25475e51530a2e9a9a124ba5b'
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == PIN
spec = importlib.util.spec_from_file_location('pinned_official_cashflow', SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
ORIGINAL = json.loads((HERE / 'original-observation.json').read_text())
CONTRACT = ORIGINAL['original_files'][0]['value']['cashflow_evidence_contract']

def params(cap=1000):
    contract = copy.deepcopy(CONTRACT)
    contract['max_trades'] = cap
    return {'require_trade_cashflows': True, 'cashflow_evidence_contract': contract}

def synthetic_export(count):
    trades = []
    for i in range(count):
        start = 1000000 + i * 10
        trades.append({
            'is_open': False, 'is_short': False, 'pair': 'BTC/USDT:USDT',
            'amount': '1', 'open_rate': '100', 'close_rate': '100',
            'leverage': '1', 'stake_amount': '100', 'open_timestamp': start,
            'close_timestamp': start + 1, 'fee_open': '0.0005',
            'fee_close': '0.0005', 'funding_fees': '0', 'profit_abs': '-0.1',
            'orders': [
                {'ft_is_entry': True, 'ft_order_side': 'buy', 'amount': '1',
                 'safe_price': '100', 'order_filled_timestamp': start},
                {'ft_is_entry': False, 'ft_order_side': 'sell', 'amount': '1',
                 'safe_price': '100', 'order_filled_timestamp': start + 1},
            ],
        })
    return {'strategy': {'synthetic': {'trades': trades, 'total_trades': count,
        'trading_mode': 'futures', 'stake_currency': 'USDT',
        'profit_total_abs': str(Decimal('-0.1') * count)}}}

class CapBehavior(unittest.TestCase):
    def test_shape_preflight_does_not_forecast_count(self):
        self.assertEqual(engine._contract(params())['max_trades'], 1000)
        for value in (False, True, 0, -1, 10001, '1000', None):
            with self.subTest(value=value), self.assertRaises(engine.CashflowError):
                engine._contract(params(value))

    def test_999_and_1000_complete_without_truncation(self):
        for count in (999, 1000):
            with self.subTest(count=count):
                report = engine.build_cashflow_evidence(synthetic_export(count), 'synthetic', params())
                self.assertEqual(report['status'], 'VALID')
                self.assertTrue(report['complete'])
                self.assertEqual(report['count']['emitted'], count)
                self.assertEqual(len(report['trades']), count)
                self.assertFalse(report['independent_acceptance'])
                self.assertFalse(report['oos_promotion_eligible'])

    def test_1001_rejects_before_any_trade_processing(self):
        with patch.object(engine, '_trade', side_effect=AssertionError('must not parse partial sample')) as per_trade:
            report = engine.build_cashflow_evidence({'strategy': {'synthetic': {'trades': [None] * 1001}}}, 'synthetic', params())
        per_trade.assert_not_called()
        self.assertEqual(report['errors'], [{'code': 'trade_limit_exceeded', 'field': 'trades'}])
        self.assertEqual(report['status'], 'INVALID')
        self.assertFalse(report['valid'])
        self.assertFalse(report['complete'])
        self.assertEqual(report['count'], {'observed': 1001, 'declared': None, 'emitted': 0})
        self.assertEqual(report['trades'], [])
        self.assertEqual(report['transactions'], [])
        self.assertIsNone(report['totals'])

    def test_4240_original_invalid_fingerprint_reproduced(self):
        report = engine.build_cashflow_evidence({'strategy': {'synthetic': {'trades': [None] * 4240}}}, 'synthetic', params())
        original = ORIGINAL['structured']['trade_cashflow_evidence']
        self.assertEqual(report, original)
        self.assertEqual(report['canonical_sha256'], '73fb461ae7e082b631914bd21f2fa3760dedfdc0dcb66b9e9d4c5028ee87f5b6')

    def test_larger_future_contract_does_not_mutate_old_contract(self):
        frozen = copy.deepcopy(CONTRACT)
        report = engine.build_cashflow_evidence(synthetic_export(1001), 'synthetic', params(10000))
        self.assertEqual(report['status'], 'VALID')
        self.assertFalse(report['independent_acceptance'])
        self.assertEqual(CONTRACT, frozen)
        self.assertEqual(CONTRACT['max_trades'], 1000)

    def test_overflow_precedes_declared_count_check(self):
        report = engine.build_cashflow_evidence({'strategy': {'synthetic': {'trades': [None] * 1001, 'total_trades': 0}}}, 'synthetic', params())
        self.assertEqual(report['errors'][0]['code'], 'trade_limit_exceeded')
        self.assertIsNone(report['count']['declared'])

    def test_current_classifier_mislabels_benign_config_log(self):
        observation = json.loads((HERE / 'preflight-terminal-source-observation-v2.json').read_text())
        lines = observation['sources'][0]['excerpts']
        selected = [item['text'] for item in lines if 8482 <= item['line'] <= 8539]
        source = textwrap.dedent('\n'.join(selected))
        tree = ast.parse(source)
        self.assertEqual(len(tree.body), 1)
        self.assertIsInstance(tree.body[0], ast.FunctionDef)
        self.assertEqual(tree.body[0].name, '_classify_process_failure_text')
        namespace = {}
        exec(compile(tree, '<pinned-official-classifier-method>', 'exec'), namespace)
        classify = namespace['_classify_process_failure_text']
        self.assertEqual(classify(None, '', 'INFO - Validating configuration ...', 0), 'config_error')

if __name__ == '__main__':
    unittest.main(verbosity=2)
