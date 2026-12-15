"""The account permit builds the one financial intent a request may carry.

The client id and pair must be this run's; a live signed-net target needs
the live original-strategy writer of a dynamic STRATEGY scope. The intent
names the run, package, source and strategy, the slot and a signal id
derived from both. A commission-bound run must check its quote with a fee
rate. A dynamic run must carry its position plan, without the peer
observation. A notional is positive and, outside a dynamic run, inside
the order cap; a fee rate lies between zero and one; a frozen order plan
must multiply to that notional with that fee. When the intent would not
fit one message, the signal context is dropped, never the money fields.
Synthetic values only; no exchange, key or order.
"""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import copy
import json
import sys
import unittest
from unittest.mock import patch

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
import executor.account_native_client as client
import executor.current_commission as commission
from executor.account_native_client import WorkerPermit
from executor.daily_probe_ctl import Blocked, encoded

PAIR = 'ETH/USDT:USDT'
SLOT = '2026-12-01T00:00:00Z'
NOW = datetime(2026, 12, 1, 0, 0, 5, tzinfo=timezone.utc)
PACKAGE = 'c' * 64
IDENTITY = 'account_request_identity'
WRITER = 'account_live_target_writer_required'
NOTIONAL = 'account_planned_notional'
FEE = 'account_entry_fee_rate'
PLAN = 'account_frozen_order_plan'


class Intent(unittest.TestCase):
    def setUp(self):
        permit = WorkerPermit.__new__(WorkerPermit)
        permit.environment = 'TEST'
        permit.binding = dict(pairs=[PAIR, 'SOL/USDT:USDT'], run_id='R1', package_sha256=PACKAGE,
                              strategy_class='Strat', account_execution_role='ORIGINAL_STRATEGY')
        permit.cfg = dict(source_commit='abc123', max_order_notional='50', entry_mode='DAILY')
        permit.clock = lambda: NOW
        self.permit = permit

    def dynamic(self):
        self.permit.cfg.update(account_policy=dict(schema_version=2), entry_mode='STRATEGY')

    def expected(self, client_id='qf-1', pair=PAIR, **kwargs):
        return self.permit.expected(client_id, SLOT, pair, **kwargs)

    def refused(self, why, **kwargs):
        with self.assertRaises(Blocked) as caught:
            self.expected(**kwargs)
        self.assertEqual(str(caught.exception), why)


class Identity(Intent):
    def test_the_intent_names_this_run_and_slot(self):
        self.assertEqual(self.expected(), dict(
            intent_id='qf-1', client_order_id='qf-1', signal_id='sig-' + client.h(['qf-1', SLOT]),
            signal_at=SLOT, run_id='R1', package_sha256=PACKAGE, execution_version='abc123',
            strategy_id='Strat', pair=PAIR, notional='50', leverage='1'))

    def test_the_run_may_set_its_order_notional(self):
        self.permit.cfg['order_notional'] = '20'
        self.assertEqual(self.expected()['notional'], '20')

    def test_the_client_id_has_the_request_shape(self):
        for client_id in ('qf-a', 'qf-' + 'Z9_-' * 7 + 'ab'):
            with self.subTest(client_id=client_id):
                self.assertEqual(self.expected(client_id)['client_order_id'], client_id)
        for client_id in ('qf-', 'qf-' + 'a' * 31, 'QF-a', 'xqf-a', 'qf-a b', 'qf-a.b', 'qf-a\n', None, 7):
            with self.subTest(client_id=client_id):
                self.refused(IDENTITY, client_id=client_id)

    def test_the_pair_must_be_one_of_the_run(self):
        self.assertEqual(self.expected(pair='SOL/USDT:USDT')['pair'], 'SOL/USDT:USDT')
        self.refused(IDENTITY, pair='BTC/USDT:USDT')

    def test_the_slot_must_carry_a_time_zone(self):
        with self.assertRaises(Blocked):
            self.permit.expected('qf-1', '2026-12-01T00:00:00', PAIR)
        with self.assertRaises(ValueError):
            self.permit.expected('qf-1', 'not a time', PAIR)


class LiveTarget(Intent):
    def plan(self):
        return dict(side='long', leverage='5', live_target_order=dict(action='OPEN'))

    def test_only_the_live_original_strategy_writer_carries_a_target(self):
        self.dynamic()
        self.permit.environment = 'LIVE'
        result = self.expected(position_plan=self.plan())
        self.assertEqual(result['position_plan'], self.plan())
        for change in (lambda: setattr(self.permit, 'environment', 'TEST'),
                       lambda: self.permit.cfg.pop('account_policy'),
                       lambda: self.permit.cfg.update(entry_mode='DAILY'),
                       lambda: self.permit.binding.update(account_execution_role='ORDINARY')):
            with self.subTest():
                self.setUp()
                self.dynamic()
                self.permit.environment = 'LIVE'
                change()
                self.refused(WRITER, position_plan=self.plan())

    def test_a_malformed_target_is_an_invalid_order(self):
        self.refused('account_live_target_order_invalid',
                     position_plan=dict(side='long', leverage='5', live_target_order=['OPEN']))


class Commission(Intent):
    QUOTE = dict(maker='0.0002', taker='0.0005')

    def setUp(self):
        super().setUp()
        patcher = patch.object(commission, 'check_quote')
        self.check = patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_commission_bound_run_needs_a_fee_rate(self):
        self.permit.binding['execution_commission_read'] = dict(source='x')
        self.refused('account_commission_fee_rate_required', commission_quote=self.QUOTE)
        self.refused('account_commission_fee_rate_required')
        self.check.assert_not_called()

    def test_the_quote_is_checked_for_this_pair_slot_and_fee_then_copied(self):
        for bound in (True, False):
            with self.subTest(bound=bound):
                self.setUp()
                if bound:
                    self.permit.binding['execution_commission_read'] = dict(source='x')
                quote = copy.deepcopy(self.QUOTE)
                result = self.expected(commission_quote=quote, fee_rate='0.0005')
                self.check.assert_called_once_with(self.permit.binding, quote, PAIR, SLOT, now=NOW,
                                                   fee_rate='0.0005')
                self.assertEqual(result['commission_quote'], self.QUOTE)
                self.assertIsNot(result['commission_quote'], quote)
                quote['maker'] = '1'
                self.assertEqual(result['commission_quote'], self.QUOTE)

    def test_a_refused_quote_stops_the_intent(self):
        self.check.side_effect = Blocked('commission_quote_stale')
        with self.assertRaises(Blocked) as caught:
            self.expected(commission_quote=self.QUOTE, fee_rate='0.0005')
        self.assertEqual(str(caught.exception), 'commission_quote_stale')

    def test_an_unbound_run_without_a_quote_checks_nothing(self):
        self.assertNotIn('commission_quote', self.expected(fee_rate='0.0005'))
        self.check.assert_not_called()


class Dynamic(Intent):
    def test_a_dynamic_run_needs_its_position_plan(self):
        self.dynamic()
        self.refused('account_dynamic_position_plan_required')

    def test_the_plan_is_kept_without_the_peer_observation(self):
        self.dynamic()
        plan = dict(side='long', leverage='3', amount='0.2', nr_peer_input=dict(analysis_json='{}'))
        result = self.expected(position_plan=plan)
        self.assertEqual(result['position_plan'], dict(side='long', leverage='3', amount='0.2'))
        self.assertEqual(result['leverage'], '3')
        self.assertIn('nr_peer_input', plan)

    def test_a_legacy_run_ignores_a_position_plan(self):
        result = self.expected(position_plan=dict(side='long', leverage='3'))
        self.assertNotIn('position_plan', result)
        self.assertEqual(result['leverage'], '1')


class Amounts(Intent):
    def test_a_legacy_notional_is_positive_and_inside_the_order_cap(self):
        for notional in ('50', '0.01', 50):
            with self.subTest(notional=notional):
                self.assertEqual(self.expected(notional=notional)['notional'], str(notional))
        for notional in ('0', '-1', '50.01'):
            with self.subTest(notional=notional):
                self.refused(NOTIONAL, notional=notional)

    def test_a_dynamic_notional_has_no_order_cap(self):
        self.dynamic()
        plan = dict(side='long', leverage='3')
        self.assertEqual(self.expected(notional='5000', position_plan=plan)['notional'], '5000')
        for notional in ('0', '-1'):
            with self.subTest(notional=notional):
                self.refused(NOTIONAL, notional=notional, position_plan=plan)

    def test_a_fee_rate_lies_between_zero_and_one(self):
        for fee in ('0', '1', '0.0005', 0, Decimal('0.0005')):
            with self.subTest(fee=fee):
                self.assertEqual(self.expected(fee_rate=fee)['fee_rate'], str(fee))
        for fee in ('-0.0001', '1.0001'):
            with self.subTest(fee=fee):
                self.refused(FEE, fee_rate=fee)


class OrderPlan(Intent):
    def plan(self, **change):
        value = dict(amount='0.2', price='100', notional='20', fee_rate='0.0005', ordertype='limit')
        value.update(change)
        return value

    def test_a_frozen_plan_multiplies_to_the_notional_with_the_fee(self):
        plan = self.plan()
        result = self.expected(notional='20', fee_rate='0.0005', order_plan=plan)
        self.assertEqual(result['order_plan'], plan)
        self.assertIsNot(result['order_plan'], plan)
        market = self.plan(ordertype='market', fee_rate='0')
        self.assertEqual(self.expected(notional='20.0', order_plan=market)['order_plan'], market)

    def test_a_plan_without_a_fee_rate_must_carry_zero(self):
        self.refused(PLAN, notional='20', order_plan=self.plan())

    def test_every_plan_field_is_checked(self):
        bad = [self.plan(ordertype='stop'), self.plan(amount=0.2), self.plan(price=100),
               self.plan(notional=20), self.plan(fee_rate=0.0005), self.plan(amount='0', notional='0'),
               self.plan(amount='-0.2', price='-100'), self.plan(price='0', notional='0'),
               self.plan(price='101'), self.plan(notional='20.01'), self.plan(fee_rate='0.0004'),
               dict(self.plan(), extra='1'), {k: v for k, v in self.plan().items() if k != 'fee_rate'},
               [self.plan()]]
        for plan in bad:
            with self.subTest(plan=plan):
                self.refused(PLAN, notional='20', fee_rate='0.0005', order_plan=plan)

    def test_a_zero_amount_or_price_is_refused_even_at_a_zero_run_notional(self):
        self.permit.cfg['order_notional'] = '0'
        for plan in (self.plan(amount='0', notional='0'), self.plan(price='0', notional='0')):
            with self.subTest(plan=plan):
                self.refused(PLAN, fee_rate='0.0005', order_plan=plan)

    def test_the_plan_must_match_the_intent_notional(self):
        self.refused(PLAN, notional='19', fee_rate='0.0005', order_plan=self.plan())
        self.refused(PLAN, fee_rate='0.0005', order_plan=self.plan(amount='0.5'))
        result = self.expected(fee_rate='0.0005', order_plan=self.plan(amount='0.5', notional='50'))
        self.assertEqual(result['notional'], '50')


class MessageBudget(Intent):
    def setUp(self):
        super().setUp()
        self.dynamic()

    def plan(self, size, second=0):
        inputs = dict(a=dict(signal_context_json='x' * size, signal_context_sha256='d' * 64,
                             signal_context_status='OK', price='1'))
        if second:
            inputs['b'] = dict(signal_context_json='y' * second, price='2', note='z' * second)
        return dict(side='long', leverage='3', signal_inputs=inputs)

    def size(self, result):
        return len(encoded(dict(schema_version=1, intent=result)).encode())

    def test_an_intent_that_fits_keeps_its_signal_context(self):
        base = self.size(self.expected(position_plan=self.plan(0)))
        room = client.MAX_MESSAGE_BYTES - base
        plan = self.plan(room)
        result = self.expected(position_plan=plan)
        self.assertEqual(self.size(result), client.MAX_MESSAGE_BYTES)
        self.assertEqual(result['position_plan']['signal_inputs'], plan['signal_inputs'])

    def test_an_oversized_intent_drops_only_the_context_body(self):
        base = self.size(self.expected(position_plan=self.plan(0)))
        plan = self.plan(client.MAX_MESSAGE_BYTES - base + 1)
        kept = copy.deepcopy(plan)
        result = self.expected(position_plan=plan, notional='20', fee_rate='0.0005')
        self.assertEqual(result['position_plan']['signal_inputs'],
                         dict(a=dict(signal_context_sha256='d' * 64, signal_context_status='UNKNOWN_MESSAGE_BUDGET',
                                     price='1')))
        self.assertEqual((result['notional'], result['fee_rate'], result['leverage']), ('20', '0.0005', '3'))
        self.assertEqual(plan, kept)

    def test_an_intent_still_too_large_drops_the_whole_signal_context(self):
        plan = self.plan(100, second=client.MAX_MESSAGE_BYTES)
        kept = copy.deepcopy(plan)
        result = self.expected(position_plan=plan)
        self.assertEqual(result['position_plan']['signal_inputs'],
                         dict(a=dict(price='1'), b=dict(price='2', note='z' * client.MAX_MESSAGE_BYTES)))
        self.assertEqual(plan, kept)

    def test_a_trimmed_intent_that_fits_exactly_keeps_the_context_marks(self):
        probe = self.expected(position_plan=self.plan(client.MAX_MESSAGE_BYTES, second=1))
        room = client.MAX_MESSAGE_BYTES - self.size(probe)
        result = self.expected(position_plan=self.plan(client.MAX_MESSAGE_BYTES, second=1 + room))
        self.assertEqual(self.size(result), client.MAX_MESSAGE_BYTES)
        self.assertEqual(result['position_plan']['signal_inputs']['a'],
                         dict(signal_context_sha256='d' * 64, signal_context_status='UNKNOWN_MESSAGE_BUDGET',
                              price='1'))

    def test_a_large_intent_without_context_keeps_every_field(self):
        plan = dict(side='long', leverage='3', note='n' * client.MAX_MESSAGE_BYTES)
        kept = copy.deepcopy(plan)
        self.assertEqual(self.expected(position_plan=plan)['position_plan'], dict(kept, signal_inputs={}))
        self.assertEqual(plan, kept)


if __name__ == '__main__':
    unittest.main()
