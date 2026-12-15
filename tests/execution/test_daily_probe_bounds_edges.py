"""Edges of daily probe sizing and reservation that the first bound tests left open.

minimum_order accepts a step of exactly 18 decimals, combines steps of different
precision on the finer grid, and accepts a quantity equal to a filter's minimum.
The controller counts earlier reservations on the same pair toward the 50 USDT
pair cap but not other pairs, and a dynamic-policy controller binds any USDT
perpetual pair by format and limits margin by the available balance only.
Synthetic filters, ledger and a mock writer; no engine, account or order.
"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from executor import daily_probe_ctl as D, freqtrade_bootstrap as B
from executor.position_policy import dynamic_policy

PAIR = 'ETH/USDT:USDT'
AT = '2026-11-10T00:00:01Z'


def lots(step='0.001', market_step='0.001', min_qty='0.001', market_min='0.001'):
    return [dict(filterType='LOT_SIZE', minQty=min_qty, maxQty='1000', stepSize=step),
            dict(filterType='MARKET_LOT_SIZE', minQty=market_min, maxQty='100', stepSize=market_step),
            dict(filterType='MIN_NOTIONAL', notional='5')]


def order(rows, price='2000'):
    return D.minimum_order(price, rows, '500', 1, '500')


class MinimumOrderEdges(unittest.TestCase):
    def test_a_step_of_exactly_eighteen_decimals_is_usable(self):
        self.assertEqual(order(lots(step='1E-18', market_step='1E-18'))['amount'], '0.0025')
        with self.assertRaisesRegex(D.Blocked, 'market_step_missing_or_excess_precision'):
            order(lots(step='1E-18', market_step='1E-19'))

    def test_steps_of_different_precision_combine_on_the_finer_grid(self):
        # 0.001 and 0.01: the common step is 0.01 on the 3-decimal grid; 0.004 and 0.0006 give 0.012.
        self.assertEqual(order(lots(market_step='0.01'))['amount'], '0.01')
        self.assertEqual(order(lots(step='0.01', market_step='0.001'))['amount'], '0.01')
        self.assertEqual(order(lots(step='0.004', market_step='0.0006'))['amount'], '0.012')

    def test_quantity_equal_to_a_filter_minimum_is_accepted(self):
        self.assertEqual(order(lots(min_qty='0.003'))['amount'], '0.003')
        self.assertEqual(order(lots(market_min='0.003'))['amount'], '0.003')


class Controller(unittest.TestCase):
    def setUp(self):
        self.build()

    def build(self, dynamic=False):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        path = Path(tmp.name).resolve()
        self.cfg = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/r40_native_daily.TEST.json').read_text())
        self.cfg['window'].update(first_date_jst='2026-11-10', last_date_jst='2026-11-16',
                                  valid_from='2026-11-10T00:00:00Z', valid_until='2026-11-17T00:00:00Z')
        if dynamic:
            self.cfg.update(account_policy=dict(dynamic_policy('0.10'), signal_ttl_seconds=30),
                            capital_usdt='ACCOUNT', leverage='DYNAMIC', pair='AUTO')
        self.controller = D.Controller(B.EntryGuard({}, path / 'entry_gate.json', path).db, self.cfg,
                                       execution_path='FREQTRADE_NATIVE')
        self.controller.enable(owner_confirm=True, now=D.utc('2026-11-09T23:59:00Z'), readiness=dict(
            mode='TEST', execution_path='freqtrade_native', config_sha256=self.controller.fingerprint,
            native_run_id=self.cfg['native_run_id'], receipt_id='synthetic-only',
            valid_until=self.cfg['window']['valid_until']))

    def tick(self, request=None, **changes):
        body = dict(execution_path='FREQTRADE_NATIVE', mode='TEST', pair=PAIR, run_id=self.cfg['native_run_id'],
                    writer_id=self.cfg['writer_id'], account_id=self.cfg['account_id'], observed_at=AT,
                    orders={}, position_amount='0', pending_entry=False, reconciled=True, market_ready=True,
                    kill_switch=False, equity='500', day_start_equity='500', peak_equity='500',
                    risk_day_utc=AT[:10], quote_at=AT, available_usdt='500')
        body.update(changes)
        self.writer = Mock(requires_account_permit=False)
        self.writer.observe.return_value = body
        if request is None:
            self.writer.minimum_order.side_effect = D.Blocked('reached_order_sizing')
        else:
            self.writer.minimum_order.return_value = request
        return self.controller.tick(self.writer, now=D.utc(AT))

    def reserve(self, pair, notional, margin):
        with self.controller.locked() as c:
            c.execute('INSERT INTO executor_reservations VALUES(?,?,?,?,?,?)',
                      ('older-' + pair, self.cfg['account_id'], pair, self.cfg['writer_id'], notional, margin))

    def test_earlier_reservations_on_the_same_pair_count_toward_the_pair_cap(self):
        request = dict(amount='0.005', notional='10', margin='10')
        self.reserve(PAIR, '40.01', '1')
        self.assertEqual(self.tick(request=request)['reason'], 'shared_funds_or_pair_cap')
        self.writer.enter_once.assert_not_called()
        self.build(); self.reserve(PAIR, '40', '1'); self.reserve('BNB/USDT:USDT', '45', '1')
        result = self.tick(request=request)
        self.assertNotEqual(result.get('reason'), 'shared_funds_or_pair_cap')
        with self.controller.locked() as c:
            pairs = sorted(r[0] for r in c.execute('SELECT pair FROM executor_reservations'))
        self.assertEqual(pairs, ['BNB/USDT:USDT', PAIR, PAIR])

    def test_dynamic_controller_binds_any_usdt_perpetual_by_format(self):
        self.build(dynamic=True)
        self.assertEqual(self.tick(pair='SOL/USDT:USDT')['reason'], 'reached_order_sizing')
        for pair in ('sol/USDT:USDT', 'SOL/USDC:USDC', 'SOL/USDT', 'A' * 33 + '/USDT:USDT', None):
            with self.subTest(pair=pair):
                self.build(dynamic=True)
                result = self.tick(pair=pair)
                self.assertEqual(result['observation'], 'UNKNOWN')
                self.writer.minimum_order.assert_not_called()

    def test_dynamic_controller_limits_margin_by_the_available_balance_only(self):
        self.build(dynamic=True)
        big = dict(amount='1', notional='900', margin='900')
        self.assertNotEqual(self.tick(request=big, available_usdt='900').get('reason'), 'shared_funds_or_pair_cap')
        self.build(dynamic=True)
        result = self.tick(request=big, available_usdt='899.99')
        self.assertEqual((result['status'], result['reason']), ('SKIPPED', 'shared_funds_or_pair_cap'))
        self.writer.enter_once.assert_not_called()


if __name__ == '__main__':
    unittest.main()
