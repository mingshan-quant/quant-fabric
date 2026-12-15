"""An entry's frozen position plan, order limits, commission read and signal window bind.

AccountGate._entry_reason sends any entry that carries a commission quote, or
whose run reads commissions, to the installed quote reader; on a dynamic
policy it requires the frozen position plan to repeat the entry's notional,
leverage, margin and policy with the liquidation outside the stop; on a legacy
policy it holds the notional within the order cap at the fixed leverage; and
it refuses a signal from the future or past its window. Each case breaks one
input while every other input stays valid.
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

from executor.account_gate_v1 import AccountGate, encoded, stamp  # noqa: E402
from executor.position_policy import LEGACY_POLICY, dynamic_policy  # noqa: E402

PAIR = 'ETH/USDT:USDT'
RUN, PACKAGE = 'run-writer', 'a' * 64
VERSION = 'c' * 40
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


class EntryPlanAndLimits(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name).resolve() / 'consumer.sqlite3'
        self.now = NOW
        self.record = dict(run_id=RUN, package_sha256=PACKAGE, strategy_class='Fixture', mode='DRYRUN',
                           pairs=[PAIR], expires_at=stamp(NOW + timedelta(minutes=2)))
        with sqlite3.connect(self.path) as c:
            c.executescript('CREATE TABLE runs(digest,run_id,status,record); CREATE TABLE order_events(event_id);')
        self.put_run()
        self.serial = 0

    def put_run(self, **change):
        with sqlite3.connect(self.path) as c:
            c.execute('DELETE FROM runs')
            c.execute('INSERT INTO runs VALUES (?,?,?,?)', (PACKAGE, RUN, 'RUNNING', encoded(dict(self.record, **change))))

    def make_gate(self, policy, **kwargs):
        self.policy = policy
        self.gate = AccountGate(self.path, environment='TEST', exchange='binance', account_id='fixture',
                                policy=policy, clock=lambda: self.now, **kwargs)
        observation = dict(environment='TEST', exchange='binance', account_id='fixture',
            source_kind='SIMULATOR_ALL_RUNS', source_sha256='d' * 64, observed_at=stamp(self.now),
            equity='500', position_margin='0', pair_notionals={}, unknown_orders=0, reconciled=True,
            execution_version=VERSION)
        if self.gate.dynamic:
            observation.update(available_balance='500', reflected_client_order_ids=[])
        self.gate.observe_account(observation)
        return self.gate

    def plan(self, **change):
        return dict(dict(leverage='2', notional='12', margin='6', policy=self.policy, price='2000',
                         stop_price='1900', liquidation_price='1000', side='long'), **change)

    def reason(self, *, signal_at=None, **change):
        self.serial += 1
        body = dict(intent_id=f'intent-{self.serial}', client_order_id=f'qf-{self.serial}',
                    signal_id=f'signal-{self.serial}', signal_at=stamp(signal_at or self.now), run_id=RUN,
                    package_sha256=PACKAGE, execution_version=VERSION, strategy_id='Fixture', pair=PAIR)
        if self.gate.dynamic:
            body.update(notional='12', leverage='2', position_plan=self.plan())
        else:
            body.update(notional='50', leverage='1')
        body.update(change)
        return self.gate.reserve_intent(body)['reason']

    # --- the dynamic position plan ----------------------------------------

    def test_frozen_plan_that_repeats_the_entry_reserves(self):
        self.make_gate(dynamic_policy())
        self.assertEqual(self.reason(), 'PASS')

    def test_leverage_of_exactly_one_is_allowed(self):
        self.make_gate(dynamic_policy())
        self.assertEqual(self.reason(leverage='1', position_plan=self.plan(leverage='1', margin='12')), 'PASS')

    def test_each_plan_mismatch_is_refused(self):
        self.make_gate(dynamic_policy())
        cases = [
            ('zero notional', dict(notional='0', position_plan=self.plan(notional='0', margin='0'))),
            ('leverage below one', dict(leverage='0.5', position_plan=self.plan(leverage='0.5', margin='24'))),
            ('plan leverage', dict(position_plan=self.plan(leverage='3'))),
            ('plan notional', dict(position_plan=self.plan(notional='13'))),
            ('plan policy', dict(position_plan=self.plan(policy=dynamic_policy('0.10')))),
            ('plan margin', dict(position_plan=self.plan(margin='7'))),
            ('liquidation inside the stop', dict(position_plan=self.plan(liquidation_price='1950'))),
        ]
        for name, change in cases:
            with self.subTest(name):
                self.assertEqual(self.reason(**change), 'POSITION_PLAN_INVALID')

    def test_a_plan_that_is_not_a_record_is_refused(self):
        self.make_gate(dynamic_policy())
        self.assertEqual(self.reason(position_plan=['not', 'a', 'plan']), 'POSITION_PLAN_INVALID')

    def test_sized_entry_needs_a_positive_original_allocation(self):
        self.put_run(account_gate_scope={'entry_sizing': 'FIXTURE_SIZING'})
        self.make_gate(dynamic_policy())
        sized = dict(entry_sizing='FIXTURE_SIZING', original_allocation_notional='12')
        self.assertEqual(self.reason(position_plan=self.plan(**sized)), 'PASS')
        self.assertEqual(self.reason(position_plan=self.plan(**dict(sized, original_allocation_notional='0'))),
                         'POSITION_PLAN_INVALID')
        self.assertEqual(self.reason(position_plan=self.plan()), 'POSITION_PLAN_INVALID')

    # --- the legacy order limit -------------------------------------------

    def test_legacy_notional_up_to_the_cap_at_the_fixed_leverage_reserves(self):
        self.make_gate(dict(LEGACY_POLICY))
        self.assertEqual(self.reason(), 'PASS')

    def test_legacy_order_outside_the_limit_is_refused(self):
        self.make_gate(dict(LEGACY_POLICY))
        for change in (dict(notional='0'), dict(notional='50.01'), dict(leverage='2')):
            with self.subTest(**change):
                self.assertEqual(self.reason(**change), 'ORDER_LIMIT')

    # --- the commission read ----------------------------------------------

    def test_a_commission_quote_or_a_commission_reading_run_needs_the_reader(self):
        self.make_gate(dict(LEGACY_POLICY))
        self.assertEqual(self.reason(commission_quote={'any': 'quote'}), 'COMMISSION_QUOTE_READER_NOT_INSTALLED')
        self.put_run(execution_commission_read={'mode': 'fixture'})
        self.assertEqual(self.reason(), 'COMMISSION_QUOTE_READER_NOT_INSTALLED')

    # --- the signal window ------------------------------------------------

    def test_signal_window_closes_exactly_at_its_expiry(self):
        self.make_gate(dict(LEGACY_POLICY))
        ttl = timedelta(seconds=LEGACY_POLICY['signal_ttl_seconds'])
        self.assertEqual(self.reason(signal_at=self.now - ttl), 'SIGNAL_EXPIRED')
        self.assertEqual(self.reason(signal_at=self.now + timedelta(seconds=1)), 'SIGNAL_FUTURE')
        self.assertEqual(self.reason(signal_at=self.now - ttl + timedelta(milliseconds=1)), 'PASS')

    def test_account_observation_may_be_twenty_seconds_old_but_no_older(self):
        self.make_gate(dict(LEGACY_POLICY))
        self.now += timedelta(seconds=21)
        self.assertEqual(self.reason(), 'ACCOUNT_SOURCE_STALE_OR_UNKNOWN')
        self.now -= timedelta(seconds=1)
        self.assertEqual(self.reason(), 'PASS')


if __name__ == '__main__':
    unittest.main()
