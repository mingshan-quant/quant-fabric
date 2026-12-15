"""NativeWriter.prepare_account: the account permit for one daily entry.

The first dispatch writes a market order plan from the request at the
current ask and taker fee, taking a signed commission quote's fee when the
exchange fee does not exceed it. A retry of the same client keeps the
stored plan: it re-prices the stored amount and stops, without dispatch, if
that exceeds the stored notional, the fee rises or the request grows. A
prior permit without a plan is only bounded by its notional and fee. Each
case changes one input against an account double.
"""
from decimal import Decimal
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
sys.path.insert(0, str(ROOT))
from executor.daily_native_bridge import NativeWriter
from executor.daily_probe_ctl import Blocked

RUN = dict(entry_id='qf-dp-entry', slot='2026-12-01T01:00:00Z')
SNAPSHOT = dict(pair='BTC/USDT:USDT', ask='100')
QUOTE = dict(fee_rate='0.0005', quote_id='q1')


class AccountPlan(unittest.TestCase):
    def writer(self, *, prior=None, fee=0.0004, account=True):
        self.account = Mock()
        self.account.row.return_value = None if prior is None else dict(body=prior)
        self.account.predispatch.return_value = 'PERMIT'
        runtime = Mock(account=self.account if account else None)
        bot = Mock()
        bot.exchange.get_fee.return_value = fee
        self.bot = bot
        return NativeWriter(runtime, bot, collect=None, quotes=None, trade_get=None,
                            commit=None, exit_check=None)

    def prepare(self, request, **kw):
        writer = self.writer(**kw)
        self.request = dict(request)
        return writer.prepare_account('CONN', RUN, self.request, dict(SNAPSHOT))

    def dispatched(self):
        self.assertEqual(self.account.predispatch.call_count, 1)
        args, kwargs = self.account.predispatch.call_args
        self.assertEqual(args, ('CONN',))
        return kwargs

    # First dispatch: plan from the request.
    def test_first_dispatch_plans_the_request_at_ask_and_taker_fee(self):
        self.assertEqual(self.prepare(dict(amount='2', notional='200')), 'PERMIT')
        self.account.row.assert_called_once_with('CONN', 'qf-dp-entry')
        self.bot.exchange.get_fee.assert_called_once_with(symbol='BTC/USDT:USDT', taker_or_maker='taker')
        self.assertEqual(self.dispatched(), dict(
            client_id='qf-dp-entry', slot=RUN['slot'], pair='BTC/USDT:USDT', notional='200',
            fee_rate='0.0004', position_plan=None,
            order_plan=dict(amount='2', price='100', notional='200', fee_rate='0.0004',
                            ordertype='market')))

    def test_a_negative_exchange_fee_is_planned_as_zero(self):
        self.prepare(dict(amount='2', notional='200'), fee=-0.0002)
        kwargs = self.dispatched()
        self.assertEqual((kwargs['fee_rate'], kwargs['order_plan']['fee_rate']), ('0', '0'))

    def test_signed_quote_fee_is_planned_when_the_exchange_fee_does_not_exceed_it(self):
        for fee in (0.0004, 0.0005):
            with self.subTest(fee=fee):
                self.prepare(dict(amount='2', notional='200', commission_quote=QUOTE), fee=fee)
                kwargs = self.dispatched()
                self.assertEqual((kwargs['fee_rate'], kwargs['order_plan']['fee_rate']),
                                 ('0.0005', '0.0005'))
                self.assertEqual(kwargs['commission_quote'], QUOTE)

    def test_exchange_fee_above_the_signed_quote_is_refused_before_dispatch(self):
        with self.assertRaisesRegex(Blocked, '^native_daily_fee_above_protected_quote$'):
            self.prepare(dict(amount='2', notional='200', commission_quote=QUOTE), fee=0.00051)
        self.account.predispatch.assert_not_called()

    # Retry with a stored order plan.
    PLAN = dict(amount='2', price='99', notional='200', fee_rate='0.0005', ordertype='market')

    def prior(self, **plan):
        return dict(order_plan=dict(self.PLAN, **plan), leverage='4', notional='200',
                    position_plan=dict(kind='stored'), commission_quote=QUOTE)

    def test_retry_keeps_the_stored_amount_and_reprices_it(self):
        for amount in ('2', '1'):
            with self.subTest(request_amount=amount):
                self.assertEqual(self.prepare(dict(amount=amount, notional='100'),
                                              prior=self.prior(), fee=0.0005), 'PERMIT')
                self.assertEqual(self.request, dict(
                    amount='2', notional='200', margin='50', leverage='4',
                    position_plan=dict(kind='stored')))
                kwargs = self.dispatched()
                self.assertEqual(kwargs['order_plan'], self.PLAN)
                self.assertEqual((kwargs['notional'], kwargs['fee_rate']), ('200', '0.0005'))
                self.assertEqual(kwargs['position_plan'], dict(kind='stored'))
                self.assertEqual(kwargs['commission_quote'], QUOTE)

    def test_retry_stops_without_dispatch_when_one_bound_is_exceeded(self):
        cases = dict(
            repriced_above_notional=(dict(notional='199.99'), '2', 0.0005),
            fee_above_plan=(dict(), '2', 0.00051),
            request_above_plan=(dict(), '2.0001', 0.0005))
        for name, (plan, amount, fee) in cases.items():
            with self.subTest(name):
                self.assertIs(self.prepare(dict(amount=amount, notional='200'),
                                           prior=self.prior(**plan), fee=fee), False)
                self.account.predispatch.assert_not_called()

    def test_retry_of_a_non_market_plan_is_refused(self):
        with self.assertRaisesRegex(Blocked, '^daily_original_market_plan_required$'):
            self.prepare(dict(amount='2', notional='200'), prior=self.prior(ordertype='limit'))
        self.account.predispatch.assert_not_called()

    # Retry of a permit without a plan.
    def test_prior_without_plan_is_bounded_by_its_notional_and_fee(self):
        cases = dict(
            equal_notional_and_fee=(dict(notional='200', fee_rate='0.0005'), '200', 0.0005, True),
            notional_above=(dict(notional='200', fee_rate='0.0005'), '200.01', 0.0004, False),
            fee_above=(dict(notional='200', fee_rate='0.0005'), '200', 0.00051, False),
            no_fee_recorded=(dict(notional='200'), '200', 0.01, True))
        for name, (prior, notional, fee, ok) in cases.items():
            with self.subTest(name):
                result = self.prepare(dict(amount='2', notional=notional), prior=prior, fee=fee)
                if not ok:
                    self.assertIs(result, False)
                    self.account.predispatch.assert_not_called()
                    continue
                self.assertEqual(result, 'PERMIT')
                kwargs = self.dispatched()
                self.assertEqual((kwargs['notional'], kwargs['fee_rate'], kwargs['order_plan']),
                                 (notional, str(Decimal(str(fee))), None))
                self.assertNotIn('commission_quote', kwargs)

    def test_stored_position_plan_and_leverage_replace_the_request_only_when_present(self):
        self.prepare(dict(amount='2', notional='200', leverage='2', position_plan='new'),
                     prior=dict(notional='200', leverage='9', position_plan=None))
        self.assertEqual((self.request['leverage'], self.request['position_plan']), ('2', 'new'))
        self.assertEqual(self.dispatched()['position_plan'], 'new')
        self.prepare(dict(amount='2', notional='200', leverage='2', position_plan='new'),
                     prior=dict(notional='200', leverage='9', position_plan='old'))
        self.assertEqual((self.request['leverage'], self.request['position_plan']), ('9', 'old'))
        self.assertEqual(self.dispatched()['position_plan'], 'old')

    # Account errors.
    def test_expired_commission_quote_becomes_a_block_only_with_a_quote(self):
        def run(request, error):
            writer = self.writer()
            self.account.predispatch.side_effect = ValueError(error)
            return writer.prepare_account('CONN', RUN, request, dict(SNAPSHOT))
        with self.assertRaises(Blocked) as caught:
            run(dict(amount='2', notional='200', commission_quote=QUOTE), 'commission_quote_expired')
        self.assertEqual(str(caught.exception), 'commission_quote_expired')
        for request, error in ((dict(amount='2', notional='200'), 'commission_quote_expired'),
                               (dict(amount='2', notional='200', commission_quote=QUOTE), 'other')):
            with self.subTest(error=error, quote='commission_quote' in request):
                with self.assertRaises(ValueError) as caught:
                    run(request, error)
                self.assertNotIsInstance(caught.exception, Blocked)
                self.assertEqual(str(caught.exception), error)

    def test_abort_and_permit_requirement_follow_the_account(self):
        writer = self.writer()
        self.account.abort.return_value = 'ABORTED'
        self.assertIs(writer.requires_account_permit, True)
        self.assertEqual(writer.abort_account('CONN', RUN, 'why'), 'ABORTED')
        self.account.abort.assert_called_once_with('CONN', 'qf-dp-entry', 'why')
        writer = self.writer(account=False)
        self.assertIs(writer.requires_account_permit, False)
        self.assertIsNone(writer.abort_account('CONN', RUN, 'why'))
        self.account.abort.assert_not_called()


if __name__ == '__main__':
    unittest.main()
