"""Binding tests for the intent input checks in AccountGate._reserve_intent_in.

reserve_intent repeats these checks before opening its transaction, so a
change to either copy alone is masked when entering through it. The incident
batch path calls _reserve_intent_in directly, so these tests call it inside
the gate's own transaction: the exact key set, TEST-only entry source, the
0..1 fee rate, the frozen order plan (keys, order type, string fields,
positive amount and price, amount x price = plan notional = intent notional,
the legacy order cap and the fee rate) and the identity fields.
"""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor.account_gate_v1 import AccountGate, GateError, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

NOW = datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc)
CHECKS = {'complete_intent_required', 'TEST_entry_source_only', 'entry_fee_rate_required',
          'frozen_order_plan_required', 'intent_identity_required'}


def intent(**over):
    value = dict(intent_id='i1', client_order_id='qf-c1', signal_id='s1', signal_at=stamp(NOW), run_id='r1',
                 package_sha256='a' * 64, execution_version='v1', strategy_id='st1', pair='ETH/USDT:USDT',
                 notional='40', leverage='1')
    value.update(over)
    return {k: v for k, v in value.items() if v is not None}


def plan(**over):
    value = dict(amount='0.02', price='2000', notional='40', fee_rate='0.0005', ordertype='limit')
    value.update(over)
    return value


class ReserveChecks(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.count = 0

    def gate(self, mode):
        self.count += 1
        path = self.root / ('consumer%d.sqlite3' % self.count)
        with sqlite3.connect(path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        policy = dynamic_policy() if mode == 'LIVE' else dict(LEGACY_POLICY)
        return AccountGate(path, environment=mode, exchange='binance', account_id='acct', policy=policy, clock=lambda: NOW)

    def outcome(self, gate, value):
        """The check that refused the intent, or PASSED if the input checks let it through."""
        try:
            with gate.tx() as c:
                gate._reserve_intent_in(c, value)
        except GateError as error:
            if str(error) in CHECKS:
                return str(error)
        return 'PASSED'

    def assert_cases(self, mode, cases):
        for name, (value, expected) in cases.items():
            with self.subTest(mode=mode, case=name):
                self.assertEqual(self.outcome(self.gate(mode), value), expected)

    def test_key_set_is_exact(self):
        full = intent(fee_rate='0.0005', order_plan=plan(), position_plan={}, commission_quote={}, entry_source={})
        self.assert_cases('TEST', {
            'required only': (intent(), 'PASSED'),
            'every optional key': (full, 'PASSED'),
            'missing pair': (intent(pair=None), 'complete_intent_required'),
            'unknown key': (intent(extra='1'), 'complete_intent_required'),
            'not a dict': ([('intent_id', 'i1')], 'complete_intent_required'),
        })

    def test_entry_source_is_test_only(self):
        self.assertEqual(self.outcome(self.gate('TEST'), intent(entry_source={})), 'PASSED')
        self.assertEqual(self.outcome(self.gate('LIVE'), intent(entry_source={})), 'TEST_entry_source_only')
        self.assertEqual(self.outcome(self.gate('LIVE'), intent()), 'PASSED')

    def test_fee_rate_bounds_are_inclusive(self):
        self.assert_cases('LIVE', {
            'zero': (intent(fee_rate='0'), 'PASSED'), 'one': (intent(fee_rate='1'), 'PASSED'),
            'above one': (intent(fee_rate='1.0001'), 'entry_fee_rate_required'),
            'negative': (intent(fee_rate='-0.0001'), 'entry_fee_rate_required'),
        })

    def test_frozen_order_plan(self):
        bad = 'frozen_order_plan_required'
        cases = {
            'limit': (intent(fee_rate='0.0005', order_plan=plan()), 'PASSED'),
            'market': (intent(fee_rate='0.0005', order_plan=plan(ordertype='market')), 'PASSED'),
            'plan fee defaults to zero': (intent(order_plan=plan(fee_rate='0')), 'PASSED'),
            'not a dict': (intent(order_plan=[1]), bad),
            'missing key': (intent(fee_rate='0.0005', order_plan={k: v for k, v in plan().items() if k != 'ordertype'}), bad),
            'extra key': (intent(fee_rate='0.0005', order_plan=dict(plan(), side='buy')), bad),
            'stop order': (intent(fee_rate='0.0005', order_plan=plan(ordertype='stop')), bad),
            'numeric amount': (intent(fee_rate='0.0005', order_plan=plan(amount=0.02)), bad),
            'numeric fee': (intent(fee_rate='0.0005', order_plan=plan(fee_rate=0.0005)), bad),
            'zero amount': (intent(fee_rate='0.0005', notional='0', order_plan=plan(amount='0', notional='0')), bad),
            'zero price': (intent(fee_rate='0.0005', notional='0', order_plan=plan(price='0', notional='0')), bad),
            'negative amount and price': (intent(fee_rate='0.0005', order_plan=plan(amount='-0.02', price='-2000')), bad),
            'amount x price off': (intent(fee_rate='0.0005', order_plan=plan(price='2001')), bad),
            'intent notional off': (intent(fee_rate='0.0005', notional='41', order_plan=plan()), bad),
            'plan fee off': (intent(fee_rate='0.0004', order_plan=plan()), bad),
        }
        self.assert_cases('LIVE', cases)
        self.assert_cases('TEST', cases)

    def test_legacy_order_cap_is_inclusive_and_dynamic_has_none(self):
        at_cap = intent(notional='50', order_plan=plan(amount='0.025', notional='50', fee_rate='0'))
        over = intent(notional='60', order_plan=plan(amount='0.03', notional='60', fee_rate='0'))
        self.assertEqual(self.outcome(self.gate('TEST'), at_cap), 'PASSED')
        self.assertEqual(self.outcome(self.gate('TEST'), over), 'frozen_order_plan_required')
        self.assertEqual(self.outcome(self.gate('LIVE'), over), 'PASSED')

    def test_identity_fields(self):
        bad = 'intent_identity_required'
        self.assert_cases('LIVE', {
            'longest client id': (intent(client_order_id='qf-' + 'x' * 30), 'PASSED'),
            'intent id': (intent(intent_id='i 1'), bad), 'signal id': (intent(signal_id=''), bad),
            'run id': (intent(run_id='r/1'), bad), 'execution version': (intent(execution_version=7), bad),
            'strategy id': (intent(strategy_id='s' * 129), bad),
            'client id prefix': (intent(client_order_id='xx-c1'), bad),
            'client id too long': (intent(client_order_id='qf-' + 'x' * 31), bad),
            'client id not text': (intent(client_order_id=5), bad),
            'package digest': (intent(package_sha256='A' * 64), bad),
            'pair': (intent(pair='ETH/USDC:USDC'), bad),
        })


if __name__ == '__main__':
    unittest.main()
