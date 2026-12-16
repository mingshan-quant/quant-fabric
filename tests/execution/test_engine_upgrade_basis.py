"""The F70 engine upgrade may not reset the original risk basis.

account_native_root._engine_upgrade_basis compares the account gate's scope
after the upgrade with the scope recorded when the old engine stopped. Peak
equity, a drawdown halt, a same-day start equity or day halt, the observation
scope and time may only carry forward. _engine_upgrade_old accepts only the
exact F70 original record. Nothing here had a test. Pure values; no engine,
account, network or order.
"""
from copy import deepcopy
import unittest

from producer.contract_v1 import ContractError
from executor import account_native_root as A

SCOPE = ('TEST', 'binance', 'qfthin-isolated-20261027-r2')


def observation(at):
    return dict(zip(('environment', 'exchange', 'account_id'), SCOPE),
                source_kind='SIMULATOR_ALL_RUNS', reconciled=True, observed_at=at)


def state(at='2026-12-01T08:00:00Z', **changes):
    body = dict(observation=observation(at), risk_day=at[:10], day_start_equity='1000',
                peak_equity='1100', day_halt=False, drawdown_halt=False)
    body.update(changes)
    return body


class Basis(unittest.TestCase):
    def refused(self, current, stopped, reason):
        with self.assertRaisesRegex(ContractError, reason):
            A._engine_upgrade_basis(current, stopped)

    def test_scope_carried_forward_is_accepted(self):
        stopped = state()
        cases = {
            'unchanged': state(),
            'later same day, higher peak': state('2026-12-01T09:00:00Z', peak_equity='1200'),
            'next day, new start equity': state('2026-12-02T00:05:00Z', day_start_equity='900'),
            'halts kept': state(day_halt=True, drawdown_halt=True),
        }
        for name, current in cases.items():
            with self.subTest(name):
                self.assertIsNone(A._engine_upgrade_basis(current, deepcopy(stopped)))
        # A day halt belongs to its UTC day; the next day may clear it.
        self.assertIsNone(A._engine_upgrade_basis(state('2026-12-02T00:05:00Z'), state(day_halt=True)))

    def test_peak_and_drawdown_halt_never_reset(self):
        self.refused(state(peak_equity='1099.99'), state(), 'engine_upgrade_peak_or_scope_reset')
        self.refused(state(drawdown_halt=False), state(drawdown_halt=True), 'engine_upgrade_peak_or_scope_reset')
        # A truthy non-True value is not the original halt.
        self.refused(state(drawdown_halt=1), state(drawdown_halt=True), 'engine_upgrade_peak_or_scope_reset')

    def test_risk_day_never_moves_backwards(self):
        self.refused(state('2026-11-30T23:00:00Z'), state(), 'engine_upgrade_peak_or_scope_reset')

    def test_same_utc_day_keeps_start_equity_and_day_halt(self):
        self.refused(state(day_start_equity='1000.01'), state(), 'engine_upgrade_UTC_day_basis_reset')
        self.refused(state(day_halt=False), state(day_halt=True), 'engine_upgrade_UTC_day_basis_reset')

    def test_scope_must_have_the_original_fields_exactly(self):
        extra = state(); extra['entry_source'] = None
        missing = state(); del missing['day_halt']
        for current in (extra, missing, None, []):
            with self.subTest(current=type(current).__name__):
                self.refused(current, state(), 'engine_upgrade_peak_or_scope_reset')
        self.refused(state(), extra, 'engine_upgrade_peak_or_scope_reset')
        self.refused(state(observation=None), state(), 'engine_upgrade_peak_or_scope_reset')

    def test_observation_must_be_the_reconciled_original_account(self):
        for field, value in (('environment', 'LIVE'), ('exchange', 'okx'), ('account_id', 'other'),
                             ('source_kind', 'SINGLE_RUN'), ('reconciled', False)):
            current = state(); current['observation'][field] = value
            with self.subTest(field=field):
                self.refused(current, state(), 'engine_upgrade_observation_scope')
                self.refused(state(), current, 'engine_upgrade_observation_scope')

    def test_risk_day_is_the_observation_utc_day(self):
        self.refused(state(risk_day='2026-12-02', day_start_equity='1000'), state(),
                     'engine_upgrade_observation_scope')

    def test_observation_never_moves_backwards(self):
        self.refused(state('2026-12-01T07:59:59Z'), state(), 'engine_upgrade_observation_moved_backwards')


class Original(unittest.TestCase):
    def test_only_the_exact_F70_record_is_the_old_engine(self):
        exact = dict(freqtrade_version_required='2026.9', package_sha256=A._F70_PACKAGE, run_id=A._F70_RUN)
        for field, value in (('freqtrade_version_required', '2026.10'), ('package_sha256', '0' * 64),
                             ('run_id', 'dry-other')):
            record = dict(exact, **{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(ContractError, 'engine_upgrade_exact_F70_original'):
                A._engine_upgrade_old(record)
        # The right identifiers on a different body are still not the original.
        with self.assertRaisesRegex(ContractError, 'engine_upgrade_exact_F70_original'):
            A._engine_upgrade_old(dict(exact, mode='DRYRUN'))


if __name__ == '__main__':
    unittest.main()
