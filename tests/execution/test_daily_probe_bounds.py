"""Order sizing and pre-dispatch refusals of the daily probe controller.

daily_probe_ctl.minimum_order turns exchange filters into the smallest legal
quantity and refuses one above the 50 USDT order cap, the owner capital,
the available balance or a filter's ceiling. The controller then refuses a
stale or unbound observation, an unreconciled or pending account, an old risk
day or a stale quote, and reserves margin under the shared-funds, per-pair
and single-writer limits before it dispatches. None of these refusals had a
test. Synthetic filters, ledger and a mock writer; no engine, account or order.
"""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from executor import daily_probe_ctl as D, freqtrade_bootstrap as B

PAIR = 'ETH/USDT:USDT'


def filters(step='0.001', market_step='0.001', max_qty='1000', market_max='100', notional='5', **extra):
    rows = [dict(filterType='LOT_SIZE', minQty='0.001', maxQty=max_qty, stepSize=step),
            dict(filterType='MARKET_LOT_SIZE', minQty='0.001', maxQty=market_max, stepSize=market_step),
            dict(filterType='MIN_NOTIONAL', notional=notional, **extra)]
    return rows


def order(price='2000', rows=None, capital='500', leverage=1, available='500', **kw):
    return D.minimum_order(price, filters() if rows is None else rows, capital, leverage, available, **kw)


class MinimumOrder(unittest.TestCase):
    def test_minimum_rounds_up_to_the_step_and_the_notional_floor(self):
        # 5 USDT / 2000 = 0.0025, rounded up to the 0.001 step.
        self.assertEqual(order(), dict(amount='0.003', notional='6.000', margin='6.000'))
        # A larger target sets the floor; a coarser common step rounds it up.
        self.assertEqual(Decimal(order(target_notional='20')['amount']), Decimal('0.01'))
        self.assertEqual(order(rows=filters(step='0.002', market_step='0.005'))['amount'], '0.01')

    def test_inputs_outside_the_probe_scope_are_refused(self):
        for args in (dict(price='0'), dict(price='-1'), dict(capital='0'), dict(capital='500.01'),
                     dict(leverage=2), dict(leverage=1.0), dict(leverage=True)):
            with self.subTest(**{k: str(v) for k, v in args.items()}):
                with self.assertRaisesRegex(D.Blocked, 'capital_price_or_leverage'):
                    order(**args)
        with self.assertRaisesRegex(D.Blocked, 'nonfinite_number'):
            order(price='NaN')

    def test_missing_or_unusable_step_is_refused(self):
        notional_only = [dict(filterType='MIN_NOTIONAL', notional='5')]
        for rows in (notional_only, filters(step='0', market_step='0'), filters(step='1E-19', market_step='1E-19')):
            with self.subTest(rows=rows[0]):
                with self.assertRaisesRegex(D.Blocked, 'market_step_missing_or_excess_precision'):
                    order(rows=rows)

    def test_minimum_above_a_lot_maximum_is_refused(self):
        self.assertEqual(order(rows=filters(market_max='0.003'))['amount'], '0.003')
        with self.assertRaisesRegex(D.Blocked, 'minimum_quantity_exceeds_filter'):
            order(rows=filters(market_max='0.002'))

    def test_order_cap_capital_balance_and_ceiling(self):
        cap = 'minimum_exceeds_owner_or_balance_cap'
        self.assertEqual(Decimal(order(price='1000', rows=filters(notional='50'))['notional']), 50)
        with self.assertRaisesRegex(D.Blocked, cap):
            order(price='1000', rows=filters(notional='50.001'))
        self.assertEqual(order(available='6')['margin'], '6.000')
        self.assertEqual(order(capital='6')['margin'], '6.000')
        for args in (dict(available='5.99'), dict(capital='5.99'), dict(rows=filters(maxNotional='5.99'))):
            with self.subTest(**{k: str(v)[:40] for k, v in args.items()}):
                with self.assertRaisesRegex(D.Blocked, cap):
                    order(**args)
        self.assertEqual(order(rows=filters(maxNotional='6'))['notional'], '6.000')


class ControllerPreDispatch(unittest.TestCase):
    AT = '2026-11-10T00:00:01Z'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        path = Path(tmp.name).resolve()
        self.cfg = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/r40_native_daily.TEST.json').read_text())
        self.cfg['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16',
                                  valid_from='2026-11-10T00:00:00Z', valid_until='2026-11-17T00:00:00Z')
        self.controller = D.Controller(B.EntryGuard({}, path / 'entry_gate.json', path).db, self.cfg,
                                       execution_path='FREQTRADE_NATIVE')
        self.controller.enable(owner_confirm=True, now=D.utc('2026-11-09T23:59:00Z'), readiness=dict(
            mode='TEST', execution_path='freqtrade_native', config_sha256=self.controller.fingerprint,
            native_run_id=self.cfg['native_run_id'], receipt_id='synthetic-only',
            valid_until=self.cfg['window']['valid_until']))

    def snapshot(self, **changes):
        body = dict(execution_path='FREQTRADE_NATIVE', mode='TEST', pair=PAIR, run_id=self.cfg['native_run_id'],
                    writer_id=self.cfg['writer_id'], account_id=self.cfg['account_id'], observed_at=self.AT,
                    orders={}, position_amount='0', pending_entry=False, reconciled=True, market_ready=True,
                    kill_switch=False, equity='500', day_start_equity='500', peak_equity='500',
                    risk_day_utc=self.AT[:10], quote_at=self.AT, available_usdt='500')
        body.update(changes)
        return body

    def tick(self, request=None, **changes):
        self.writer = Mock(requires_account_permit=False)
        self.writer.observe.return_value = self.snapshot(**changes)
        if request is None:
            self.writer.minimum_order.side_effect = D.Blocked('reached_order_sizing')
        else:
            self.writer.minimum_order.return_value = request
        return self.controller.tick(self.writer, now=D.utc(self.AT))

    def reservations(self):
        return self.controller.status()['reservations']

    def test_unbound_or_stale_observation_reaches_nothing(self):
        for change in (dict(writer_id='other'), dict(account_id='other'), dict(run_id='other'),
                       dict(mode='LIVE'), dict(execution_path='OTHER'), dict(pair='SOL/USDT:USDT'),
                       dict(observed_at='2026-11-09T23:59:45Z'), dict(observed_at='2026-11-10T00:00:02Z')):
            with self.subTest(change=change):
                result = self.tick(**change)
                self.assertEqual(result['observation'], 'UNKNOWN')
                self.assertFalse(result['new_entries_allowed'])
                self.writer.minimum_order.assert_not_called()
        self.assertEqual(self.tick(observed_at='2026-11-09T23:59:46Z')['reason'], 'reached_order_sizing')

    def test_unsettled_account_is_refused_before_sizing(self):
        reason = 'market_position_pending_reconciliation_or_kill_switch'
        for change in (dict(market_ready=False), dict(reconciled=False), dict(pending_entry=True),
                       dict(position_amount='0.001'), dict(kill_switch=True)):
            with self.subTest(change=change):
                self.setUp()
                self.assertEqual(self.tick(**change)['reason'], reason)
                self.writer.minimum_order.assert_not_called()

    def test_old_risk_day_and_stale_quote_are_refused(self):
        self.assertEqual(self.tick(risk_day_utc='2026-11-09')['reason'], 'current_frozen_risk_basis_required')
        for quote_at, reason in (('2026-11-09T23:59:45Z', 'stale_market'), ('2026-11-10T00:00:02Z', 'stale_market'),
                                 ('2026-11-09T23:59:46Z', 'reached_order_sizing')):
            with self.subTest(quote_at=quote_at):
                self.setUp()
                self.assertEqual(self.tick(quote_at=quote_at)['reason'], reason)

    def test_reservation_respects_balance_capital_pair_cap_and_one_writer(self):
        fits = dict(amount='0.025', notional='50', margin='50')
        cases = ((dict(request=dict(fits, notional='50.01')), 'shared_funds_or_pair_cap'),
                 (dict(request=fits, available_usdt='49.99'), 'shared_funds_or_pair_cap'))
        for args, reason in cases:
            with self.subTest(args=args):
                self.setUp()
                result = self.tick(**args)
                self.assertEqual((result['status'], result['reason']), ('SKIPPED', reason))
                self.assertEqual(self.reservations(), [])
                self.writer.enter_once.assert_not_called()
        self.setUp()
        with self.controller.locked() as c:
            c.execute('INSERT INTO executor_reservations VALUES(?,?,?,?,?,?)',
                      ('older', self.cfg['account_id'], 'BNB/USDT:USDT', self.cfg['writer_id'], '10', '460.01'))
        self.assertEqual(self.tick(request=dict(amount='0.001', notional='2', margin='40'))['reason'],
                         'shared_funds_or_pair_cap')
        self.setUp()
        with self.controller.locked() as c:
            c.execute('INSERT INTO executor_pair_writers VALUES(?,?,?)', (self.cfg['account_id'], PAIR, 'other-writer'))
        self.assertEqual(self.tick(request=fits)['reason'], 'account_pair_single_writer_conflict')
        self.writer.enter_once.assert_not_called()

    def test_request_within_every_limit_is_reserved_then_dispatched(self):
        result = self.tick(request=dict(amount='0.025', notional='50', margin='50'), available_usdt='50')
        self.assertEqual(result['status'], 'ENTRY_INTENT')
        self.assertEqual(len(self.reservations()), 1)
        self.assertEqual([Decimal(x) for x in self.reservations()[0][1:]], [Decimal('50'), Decimal('50')])
        self.writer.enter_once.assert_called_once()
        self.assertEqual(self.writer.enter_once.call_args.kwargs['max_notional'], '50')


if __name__ == '__main__':
    unittest.main()
