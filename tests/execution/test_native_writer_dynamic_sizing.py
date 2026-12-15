"""NativeWriter sizing for a dynamic binding with no frozen plan yet.

A dynamic run asks the position policy for the plan. Only a live run
under the registered return rule first authorizes the entry, proves the
registered daily slot and checks the commission quote for the pair; the
quote's refusal blocks the step, and three planning refusals of that
rule mean the pair cannot be sized. Any other planning error escapes.
Each case changes one input against doubles for the bot, runtime and
the policy calls.
"""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.current_commission as current_commission
import executor.daily_native_bridge as bridge
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Blocked, Incompatible, stamp
from executor.position_policy import RULE_PROBE

PAIR, OTHER = 'ETH/USDT:USDT', 'BNB/USDT:USDT'
NOW = datetime(2026, 12, 1, 1, 0, 30, tzinfo=timezone.utc)
RATE = Decimal('100')
ORDER = dict(amount='0.2', notional='20', side='long')
POSITION = dict(margin='4', leverage='5', stop='80')
RULE_REFUSALS = ('dynamic_native_minimum_or_available_balance',
                 'dynamic_native_target_exceeds_tier', 'dynamic_liquidation_not_outside_stop')


class Base(unittest.TestCase):
    mode, algorithm = 'LIVE', RULE_PROBE

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / 'guard.sqlite3'
        sqlite3.connect(self.db).close()
        self.binding = dict(run_id='R1', pairs=[PAIR, OTHER], mode=self.mode,
            account_gate_scope=dict(account_policy=dict(schema_version=2, algorithm=self.algorithm)))
        self.control = dict(commission_quotes={PAIR: dict(fee_rate='0.0005', quote_id='Q1'),
                                               OTHER: dict(fee_rate='0.0009', quote_id='Q2')})
        self.now = NOW
        self.runtime = Mock(binding=self.binding, config=dict(slot_jst='09:30'))
        self.runtime.guard.db = self.db
        self.runtime.clock.side_effect = lambda: self.now
        self.runtime.read_entry_gate.side_effect = lambda: self.control
        self.runtime.account.row.return_value = None
        self.bot = Mock()
        self.writer = NativeWriter(self.runtime, self.bot, collect=None, quotes=None,
                                   trade_get=None, commit=None, exit_check=None)
        self.writer.entry_client_id = 'qf-dp-entry'
        self.proof = dict(slot='2026-12-01T00:30:00Z', registered=True)
        self.plan = Mock(return_value=(dict(ORDER), dict(POSITION)))
        self.check = Mock()
        self.entry = Mock(return_value=self.proof)
        for target, name, value in ((bridge, 'native_plan', self.plan),
                                    (bridge, 'registered_daily_entry', self.entry),
                                    (current_commission, 'check_quote', self.check)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def minimum(self, pair=PAIR):
        return self.writer._minimum(pair, RATE, '50')


class PlainDynamic(Base):
    mode = 'PAPER'

    def test_plan_comes_from_the_policy_without_the_rule_checks(self):
        result = self.minimum()
        self.assertEqual(result, dict(amount='0.2', notional='20', margin='4', leverage='5',
                                      position_plan=POSITION))
        self.plan.assert_called_once_with(self.bot, self.binding, self.control, PAIR, RATE, 'long', 'market')
        self.runtime.authorize_entry.assert_not_called()
        self.entry.assert_not_called()
        self.check.assert_not_called()
        self.runtime.read_entry_gate.assert_called_once_with()

    def test_rule_refusals_escape_unchanged_without_the_rule(self):
        for reason in RULE_REFUSALS + ('other_policy_error',):
            with self.subTest(reason):
                self.plan.side_effect = ValueError(reason)
                with self.assertRaises(ValueError) as caught:
                    self.minimum()
                self.assertNotIsInstance(caught.exception, Incompatible)
                self.assertEqual(str(caught.exception), reason)

    def test_unfrozen_retry_is_planned_again(self):
        # An entry id without a stored row has nothing frozen to reuse.
        self.assertEqual(self.minimum()['amount'], '0.2')
        self.runtime.account.row.assert_called_once()
        self.assertEqual(self.runtime.account.row.call_args.args[1], 'qf-dp-entry')
        self.plan.assert_called_once()

    def test_no_entry_id_skips_the_frozen_lookup(self):
        self.writer.entry_client_id = None
        self.assertEqual(self.minimum()['amount'], '0.2')
        self.runtime.account.row.assert_not_called()


class LiveOtherAlgorithm(Base):
    algorithm = 'SOME_OTHER_ALGORITHM'

    def test_live_run_without_the_rule_skips_the_rule_checks(self):
        result = self.minimum()
        self.assertNotIn('commission_quote', result)
        self.plan.assert_called_once_with(self.bot, self.binding, self.control, PAIR, RATE, 'long', 'market')
        self.runtime.authorize_entry.assert_not_called()
        self.check.assert_not_called()


class LiveRule(Base):
    def test_rule_run_authorizes_proves_the_slot_and_checks_the_quote(self):
        result = self.minimum()
        self.runtime.authorize_entry.assert_called_once_with()
        slot = datetime(2026, 12, 1, 9, 30, tzinfo=bridge.JST)
        self.entry.assert_called_once_with(self.binding, self.runtime.config, self.runtime.command.return_value,
            client_id='qf-dp-entry', pair=PAIR, slot=slot, now=NOW)
        quote = dict(fee_rate='0.0005', quote_id='Q1', decided_at=stamp(NOW))
        self.check.assert_called_once_with(self.binding, quote, PAIR, self.proof['slot'], now=NOW)
        self.plan.assert_called_once_with(self.bot, self.binding, self.control, PAIR, RATE, 'long', 'market',
                                          fee_rate='0.0005', daily_diagnostic=self.proof)
        self.assertEqual(result, dict(amount='0.2', notional='20', margin='4', leverage='5',
                                      position_plan=POSITION, commission_quote=quote))

    def test_quote_is_the_one_for_this_pair(self):
        result = self.minimum(OTHER)
        self.assertEqual(result['commission_quote']['quote_id'], 'Q2')
        self.assertEqual(self.plan.call_args.kwargs['fee_rate'], '0.0009')
        self.assertEqual(self.check.call_args.args[2], OTHER)
        self.assertEqual(self.entry.call_args.kwargs['pair'], OTHER)

    def test_stored_quote_is_not_changed(self):
        self.minimum()
        self.assertNotIn('decided_at', self.control['commission_quotes'][PAIR])

    def test_slot_is_the_configured_time_on_the_japan_date(self):
        # 23:45 UTC is 08:45 the next day in Japan.
        self.now = datetime(2026, 12, 1, 23, 45, 0, 123456, tzinfo=timezone.utc)
        self.runtime.config['slot_jst'] = '08:05'
        self.minimum()
        slot = self.entry.call_args.kwargs['slot']
        self.assertEqual(slot, datetime(2026, 12, 2, 8, 5, tzinfo=bridge.JST))
        self.assertEqual((slot.second, slot.microsecond), (0, 0))
        self.assertEqual(slot.utcoffset().total_seconds(), 9 * 3600)

    def test_missing_quote_is_checked_as_an_empty_quote(self):
        for control in (dict(), dict(commission_quotes={}), dict(commission_quotes={PAIR: None})):
            with self.subTest(control):
                self.control = control
                self.check.reset_mock()
                self.check.side_effect = ValueError('commission_quote_missing')
                with self.assertRaisesRegex(Blocked, '^commission_quote_missing$') as caught:
                    self.minimum()
                self.assertIs(type(caught.exception), Blocked)
                self.assertEqual(self.check.call_args.args[1], dict(decided_at=stamp(NOW)))
        self.plan.assert_not_called()

    def test_quote_refusal_blocks_before_planning(self):
        self.check.side_effect = ValueError('commission_quote_stale')
        with self.assertRaises(Blocked) as caught:
            self.minimum()
        self.assertEqual(str(caught.exception), 'commission_quote_stale')
        # A quote refusal waits; it does not mark the pair as unsizable.
        self.assertIs(type(caught.exception), Blocked)
        self.assertIsInstance(caught.exception.__cause__, ValueError)
        self.plan.assert_not_called()

    def test_failed_authorization_stops_before_the_proof(self):
        self.runtime.authorize_entry.side_effect = Blocked('daily_entry_gate_closed')
        with self.assertRaisesRegex(Blocked, '^daily_entry_gate_closed$'):
            self.minimum()
        self.entry.assert_not_called()
        self.check.assert_not_called()
        self.plan.assert_not_called()

    def test_failed_proof_stops_before_the_quote(self):
        self.entry.side_effect = Blocked('unbound_registered_daily_entry')
        with self.assertRaisesRegex(Blocked, '^unbound_registered_daily_entry$'):
            self.minimum()
        self.check.assert_not_called()
        self.plan.assert_not_called()

    def test_rule_refusals_mean_the_pair_cannot_be_sized(self):
        for reason in RULE_REFUSALS:
            with self.subTest(reason):
                self.plan.side_effect = ValueError(reason)
                with self.assertRaises(Incompatible) as caught:
                    self.minimum()
                self.assertEqual(str(caught.exception), reason)
                self.assertIsInstance(caught.exception.__cause__, ValueError)

    def test_other_planning_errors_escape(self):
        for error in (ValueError('dynamic_native_other'), ValueError(RULE_REFUSALS[0] + ':x'),
                      KeyError('fee_rate')):
            with self.subTest(repr(error)):
                self.plan.side_effect = error
                with self.assertRaises(type(error)) as caught:
                    self.minimum()
                self.assertIs(caught.exception, error)
                self.assertNotIsInstance(caught.exception, Incompatible)

    def test_frozen_plan_skips_the_rule_checks(self):
        self.runtime.account.row.return_value = dict(body=dict(pair=PAIR, leverage='5',
            order_plan=dict(amount='0.3'), position_plan=dict(POSITION)))
        result = self.minimum()
        self.assertEqual(result['amount'], '0.3')
        self.runtime.authorize_entry.assert_not_called()
        self.runtime.read_entry_gate.assert_not_called()
        self.check.assert_not_called()
        self.plan.assert_not_called()


if __name__ == '__main__':
    unittest.main()
