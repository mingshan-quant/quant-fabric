"""Binding tests for AccountGate.observe_account's input checks.

Each whole-account observation field is checked on its own, before any
state is written: the exact key set, the dynamic available-balance source,
the account scope and source kind, the field types, a 0..20 second freshness
window and non-negative exposures. The edges of each bound are accepted.
"""
from datetime import datetime, timedelta, timezone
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


class ObserveAccountFields(unittest.TestCase):
    mode = 'LIVE'

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.now = NOW
        self.gate = self.make_gate()

    def make_gate(self):
        policy = dynamic_policy() if self.mode == 'LIVE' else dict(LEGACY_POLICY)
        return AccountGate(self.path, environment=self.mode, exchange='binance', account_id='acct',
                           policy=policy, clock=lambda: self.now)

    def observation(self, **over):
        value = dict(environment=self.mode, exchange='binance', account_id='acct',
                     source_kind='OWNER_ACCOUNT_ALL_WRITERS' if self.mode == 'LIVE' else 'SIMULATOR_ALL_RUNS',
                     source_sha256='c' * 64, observed_at=stamp(self.now), equity='800', position_margin='0',
                     pair_notionals={}, unknown_orders=0, reconciled=True, execution_version='v1')
        if self.mode == 'LIVE':
            value.update(available_balance='800', reflected_client_order_ids=[])
        value.update(over)
        return value

    def state(self):
        with self.gate.tx() as c:
            return self.gate._state(c)

    def rejects(self, reason, observation):
        before = self.state()
        with self.assertRaises(GateError) as caught:
            self.gate.observe_account(observation)
        self.assertEqual(str(caught.exception), reason)
        self.assertEqual(self.state(), before)

    def accepts(self, observation):
        result = self.gate.observe_account(observation)
        self.assertEqual(result['observation'], observation)

    def test_baseline_observation_is_accepted(self):
        self.accepts(self.observation())

    def test_exact_key_set_required(self):
        base = self.observation()
        cases = {'not_dict': [base], 'extra': dict(base, extra=1)}
        for key in base:
            cases['missing_' + key] = {k: v for k, v in base.items() if k != key}
        for name, value in cases.items():
            with self.subTest(name=name):
                self.rejects('complete_account_observation_required', value)

    def test_dynamic_available_balance_source(self):
        cases = {'negative': dict(available_balance='-0.01'),
                 'not_list': dict(reflected_client_order_ids=('a',)),
                 'non_string_id': dict(reflected_client_order_ids=['a', 1])}
        for name, over in cases.items():
            with self.subTest(name=name):
                self.rejects('available_balance_source_required', self.observation(**over))
        self.accepts(self.observation(available_balance='0', reflected_client_order_ids=['a', 'b']))

    def test_scope_and_source_kind(self):
        for key in ('environment', 'exchange', 'account_id'):
            with self.subTest(key=key):
                self.rejects('account_observation_scope_mismatch', self.observation(**{key: ({'LIVE': 'TEST', 'TEST': 'LIVE'}[self.mode] if key == 'environment' else 'other')}))
        other = 'SIMULATOR_ALL_RUNS' if self.mode == 'LIVE' else 'OWNER_ACCOUNT_ALL_WRITERS'
        self.rejects('whole_account_source_required', self.observation(source_kind=other))

    def test_identity_count_and_reconciliation_fields(self):
        cases = {'source_sha': dict(source_sha256='C' * 64), 'version': dict(execution_version='bad version'),
                 'unknown_float': dict(unknown_orders=0.0), 'unknown_bool': dict(unknown_orders=False),
                 'unknown_negative': dict(unknown_orders=-1), 'reconciled_int': dict(reconciled=1)}
        for name, over in cases.items():
            with self.subTest(name=name):
                self.rejects('account_observation_fields', self.observation(**over))

    def test_unknown_orders_and_unreconciled_values_are_recorded_not_rejected(self):
        self.accepts(self.observation(unknown_orders=0, reconciled=False))

    def test_freshness_window_edges(self):
        for name, delta in (('future', timedelta(milliseconds=-1)), ('stale', timedelta(seconds=20, milliseconds=1))):
            with self.subTest(name=name):
                self.rejects('fresh_account_observation_required', self.observation(observed_at=stamp(NOW - delta)))
        self.accepts(self.observation(observed_at=stamp(NOW - timedelta(seconds=20))))

    def test_freshness_at_read_time_is_accepted(self):
        self.accepts(self.observation(observed_at=stamp(NOW)))

    def test_exposure_fields(self):
        cases = {'zero_equity': dict(equity='0'), 'negative_margin': dict(position_margin='-1'),
                 'notionals_list': dict(pair_notionals=[])}
        for name, over in cases.items():
            with self.subTest(name=name):
                self.rejects('account_exposure_fields', self.observation(**over))

    def test_pair_exposure_fields(self):
        cases = {'spot_pair': {'ETH/USDT': '1'}, 'lower_case': {'eth/USDT:USDT': '1'},
                 'non_string_key': {1: '1'}, 'negative': {'ETH/USDT:USDT': '-1'},
                 'one_bad_of_two': {'ETH/USDT:USDT': '1', 'BTC/USDT:USDT': '-0.5'}}
        for name, notionals in cases.items():
            with self.subTest(name=name):
                self.rejects('pair_exposure_fields', self.observation(pair_notionals=notionals, position_margin='1'))

    def test_zero_margin_and_zero_notional_are_accepted(self):
        self.accepts(self.observation(position_margin='0', pair_notionals={'ETH/USDT:USDT': '0'}))

    def test_small_positive_equity_and_open_exposure_accepted(self):
        self.accepts(self.observation(equity='0.01', position_margin='5', pair_notionals={'ETH/USDT:USDT': '10'}))


class ObserveAccountFieldsLegacy(ObserveAccountFields):
    mode = 'TEST'

    def test_dynamic_available_balance_source(self):
        self.rejects('complete_account_observation_required',
                     self.observation(available_balance='1', reflected_client_order_ids=[]))


if __name__ == '__main__':
    unittest.main()
