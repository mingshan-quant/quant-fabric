"""#1181: rebuild the drawdown peak from Binance's own history, read only."""
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from qf.risk import rebuild_drawdown_peak as rb

H = 3_600_000
T0 = 1_796_601_600_000          # 2026-12-07 00:00 UTC
START, END = T0, T0 + 72 * H


def income(tran, at, amount, kind='TRANSFER', symbol=''):
    return {'tranId': tran, 'time': at, 'incomeType': kind, 'income': amount, 'asset': 'USDT', 'symbol': symbol}


def trade(tid, at, side, qty, price, pnl='0', fee='1'):
    return {'id': tid, 'time': at, 'side': side, 'qty': qty, 'price': price, 'realizedPnl': pnl,
            'commission': fee, 'commissionAsset': 'USDT', 'positionSide': 'BOTH', 'symbol': 'ETHUSDT'}


def bar(at, high, low):
    return [at - at % rb.MINUTE, high, high, low, low, '0', at - at % rb.MINUTE + 59_999]


def fees(trades):
    return [income(100 + t['id'], t['time'], '-' + t['commission'], 'COMMISSION', 'ETHUSDT') for t in trades]


def capture(rows, wallet_now, *, trades=None, klines=None, positions=(), observations=(), **extra):
    doc = {'start_ms': START, 'end_ms': END, 'multi_assets': False,
           'account': {'assets': [{'asset': 'USDT', 'walletBalance': wallet_now}],
                       'positions': [dict(symbol='ETHUSDT', positionSide='BOTH', positionAmt=q) for q in positions]},
           'income_pages': [{'startTime': START - H, 'endTime': END, 'rows': rows}],
           'trades': {} if trades is None else {'ETHUSDT': trades},
           'mark_klines': {} if klines is None else {'ETHUSDT': klines},
           'observations': [{'time_ms': t, 'equity': e} for t, e in observations]}
    # Unless a test says otherwise, the gate's peak at start is the wallet then.
    doc['start_peak'] = str(Decimal(wallet_now) - sum(Decimal(r['income']) for r in rows))
    doc.update(extra)
    return doc


class Rebuild(unittest.TestCase):
    def refused(self, doc, reason):
        with self.assertRaises(rb.Refused) as e:
            rb.rebuild(doc)
        self.assertEqual(str(e.exception), reason)

    def test_the_12_08_transfers_alone_clear_with_the_peak_rescaled(self):
        # 771.1 -> withdraw 271.1 -> 500 -> deposit 500 -> 1000, no fills.
        doc = capture([income(1, T0 + 20 * H, '-271.1'), income(2, T0 + 50 * H, '500')], '1000',
                      observations=[(T0 + 1 * H, '771.1'), (T0 + 30 * H, '500'), (T0 + 60 * H, '1000')])
        out = rb.rebuild(doc)
        self.assertEqual(out['verdict'], 'transfers')
        self.assertEqual(Decimal(out['max_drawdown']), 0)
        self.assertEqual(out['rebuilt_peak_equity'], '1000.00')
        self.assertEqual(out['transfers'], 2)

    def test_a_realised_loss_before_the_transfer_keeps_the_lock(self):
        rows = [income(1, T0 + 2 * H, '-200', 'REALIZED_PNL', 'ETHUSDT'),
                income(2, T0 + 20 * H, '-100'), income(3, T0 + 50 * H, '500')]
        trades = [trade(1, T0 + 1 * H, 'BUY', '1', '2000'), trade(2, T0 + 2 * H, 'SELL', '1', '1800', pnl='-200')]
        klines = [bar(T0 + 1 * H + m * rb.MINUTE, '2000', '1800') for m in range(61)]
        out = rb.rebuild(capture(rows + fees(trades), '1198', trades=trades, klines=klines))
        self.assertEqual(out['verdict'], 'real_loss')
        self.assertGreaterEqual(Decimal(out['max_drawdown']), Decimal('0.2'))

    def test_a_floating_loss_that_recovers_before_the_transfer_keeps_the_lock(self):
        # Main on #1169: the position falls to -300 floating, comes back, closes flat,
        # then 200 goes out. Ends agree with transfers only; the minute lows do not.
        rows = [income(1, T0 + 20 * H, '-200')]
        trades = [trade(1, T0 + 1 * H, 'BUY', '1', '3000'), trade(2, T0 + 3 * H, 'SELL', '1', '3000')]
        klines = [bar(T0 + 1 * H + m * rb.MINUTE, '3000', '2700' if m == 60 else '3000') for m in range(121)]
        out = rb.rebuild(capture(rows + fees(trades), '798', trades=trades, klines=klines))
        self.assertEqual(out['verdict'], 'real_loss')
        self.assertEqual(out['trough_at_ms'], T0 + 2 * H)

    def test_a_small_floating_dip_clears_and_the_peak_takes_the_minute_high(self):
        rows = [income(1, T0 + 20 * H, '-200')]
        trades = [trade(1, T0 + 1 * H, 'BUY', '1', '3000'), trade(2, T0 + 3 * H, 'SELL', '1', '3000')]
        klines = [bar(T0 + 1 * H + m * rb.MINUTE, '3100' if m == 10 else '3000', '2900' if m == 60 else '3000')
                  for m in range(121)]
        out = rb.rebuild(capture(rows + fees(trades), '798', trades=trades, klines=klines))
        self.assertEqual(out['verdict'], 'transfers')
        # 1099 high (1000 - 1 fee + 100) on 1000 shares; 200 out of 998 leaves 798/998 of them.
        self.assertEqual(out['rebuilt_peak_equity'],
                         str((Decimal(1099) * 798 / 998).quantize(Decimal('0.01'), rounding='ROUND_CEILING')))

    def _debit_then_profit(self, debit, *, same_minute):
        # Main on ae2ccd5e: flat, a 210 debit (not a transfer), then in the same minute a
        # position opens 80 in profit; it closes the next minute, then 100 goes out.
        M = T0 + 5 * H
        opened = M + 30_000 if same_minute else M + 2 * rb.MINUTE + 30_000
        trades = [trade(1, opened, 'BUY', '1', '3000'), trade(2, opened + rb.MINUTE, 'SELL', '1', '3080', pnl='80')]
        rows = [income(1, opened + rb.MINUTE, '80', 'REALIZED_PNL', 'ETHUSDT'), income(2, T0 + 20 * H, '-100')]
        if debit:
            rows.append(income(3, M + 10_000, '-' + debit, 'FUNDING_FEE', 'ETHUSDT'))
        klines = [bar(opened + m * rb.MINUTE, '3080', '3080') for m in range(2)]
        wallet_now = str(1000 - Decimal(debit or 0) + 80 - 2 - 100)
        return rb.rebuild(capture(rows + fees(trades), wallet_now, trades=trades, klines=klines, start_peak='1000'))

    def test_a_flat_debit_is_not_lifted_by_a_later_profit_in_the_same_minute(self):
        out = self._debit_then_profit('210', same_minute=True)
        self.assertEqual(out['verdict'], 'real_loss')
        self.assertGreaterEqual(Decimal(out['max_drawdown']), Decimal('0.21'))
        self.assertEqual(self._debit_then_profit('210', same_minute=False)['verdict'], 'real_loss')
        self.assertEqual(self._debit_then_profit(None, same_minute=True)['verdict'], 'transfers')

    def test_the_gate_peak_at_start_carries_in(self):
        doc = capture([income(1, T0 + 20 * H, '-271.1')], '500', start_peak='900')
        out = rb.rebuild(doc)
        # 771.1 at start against a 900 peak is 14.3% down, then only a transfer.
        self.assertEqual(out['verdict'], 'transfers')
        self.assertEqual(out['rebuilt_peak_equity'], str((Decimal(900) * 500 / Decimal('771.1')).quantize(
            Decimal('0.01'), rounding='ROUND_CEILING')))
        self.refused(capture([], '500', start_peak='400'), 'start_peak_below_equity')

    def test_a_loss_before_the_window_is_not_hidden_without_the_gate_peak(self):
        # Audit on 805055e: 1000 -> 790 lost before start, then 90 out. Taking equity at
        # start as the peak would say transfers and lift the lock.
        self.refused(capture([income(1, T0 + 20 * H, '-90')], '700', start_peak=None), 'start_peak_required')
        out = rb.rebuild(capture([income(1, T0 + 20 * H, '-90')], '700', start_peak='1000'))
        self.assertEqual(out['verdict'], 'real_loss')
        self.assertEqual((out['start_ms'], out['start_peak']), (START, '1000'))

    def test_refusals(self):
        flows = [income(1, T0 + 20 * H, '-271.1')]
        full = capture(flows, '500');full['income_pages'][0]['rows'] = flows * 0 + [income(i, T0 + H, '0', 'FUNDING_FEE', 'ETHUSDT') for i in range(1000)]
        self.refused(full, 'income_page_full')
        gap = capture(flows, '500');gap['income_pages'] = [{'startTime': START, 'endTime': T0 + H, 'rows': []},
                                                          {'startTime': T0 + 2 * H, 'endTime': END, 'rows': flows}]
        self.refused(gap, 'income_gap')
        late = capture(flows, '500');late['income_pages'][0]['startTime'] = START + 1
        self.refused(late, 'income_starts_late')
        bnb = capture(flows + [dict(income(9, T0 + H, '-1', 'COMMISSION', 'ETHUSDT'), asset='BNB')], '500')
        self.refused(bnb, 'non_usdt_income')
        other = capture(flows, '500');other['account']['assets'].append({'asset': 'BNB', 'walletBalance': '0.1'})
        self.refused(other, 'non_usdt_assets')
        self.refused(capture(flows, '500', observations=[(T0 + 30 * H, '450')]), 'observation_outside_bounds')

    def test_fills_must_match_binance(self):
        rows = [income(1, T0 + 2 * H, '-200', 'REALIZED_PNL', 'ETHUSDT'), income(2, T0 + 20 * H, '-100')]
        klines = [bar(T0 + 1 * H + m * rb.MINUTE, '2000', '1800') for m in range(61)]
        good = [trade(1, T0 + 1 * H, 'BUY', '1', '2000'), trade(2, T0 + 2 * H, 'SELL', '1', '1800', pnl='-200')]
        rows += fees(good)
        self.assertEqual(rb.rebuild(capture(rows, '698', trades=good, klines=klines))['verdict'], 'real_loss')
        self.refused(capture(rows, '698', klines=klines), 'trades_missing')
        self.refused(capture(rows, '698', trades=good[1:], klines=klines), 'entry_unproven')
        self.refused(capture(rows[1:], '898', trades=good, klines=klines), 'trades_incomplete')
        self.refused(capture(rows, '698', trades=good, klines=klines[:30]), 'mark_missing')
        self.refused(capture(rows, '698', trades=good[:1], klines=klines, positions=['1']), 'trades_incomplete')
        hedge = capture(rows, '698', trades=[dict(t, positionSide='LONG') for t in good], klines=klines)
        self.refused(hedge, 'hedge_mode')
        free = [dict(t, commission='0') for t in good]
        self.refused(capture(rows[:2], '700', trades=free, klines=klines), 'fill_without_fee')
        late = [dict(rows[0], time=T0 + 2 * H + 5000)] + rows[1:]
        self.refused(capture(late, '698', trades=good, klines=klines), 'realized_pnl_not_at_fill')

    def test_each_fill_needs_its_own_realized_pnl_row(self):
        # Audit on 411ac4a6: two fills half a second apart; one row on time, the other
        # 2 h late. The on-time row must not cover the late one.
        at = T0 + 2 * H
        trades = [trade(1, at - H, 'BUY', '2', '2000'), trade(2, at, 'SELL', '1', '1750', pnl='-250'),
                  trade(3, at + 500, 'SELL', '1', '1750', pnl='-250')]
        klines = [bar(at - H + m * rb.MINUTE, '2000', '1750') for m in range(62)]
        on_time = [income(1, at, '-250', 'REALIZED_PNL', 'ETHUSDT'), income(2, at + 500, '-250', 'REALIZED_PNL', 'ETHUSDT')]
        late = [on_time[0], dict(on_time[1], time=at + 2 * H)]
        self.assertEqual(rb.rebuild(capture(on_time + fees(trades), '497', trades=trades, klines=klines))['verdict'],
                         'real_loss')
        self.refused(capture(late + fees(trades), '497', trades=trades, klines=klines), 'realized_pnl_not_at_fill')
        own = [dict(r, tradeId=t) for r, t in zip(on_time, (2, 3))]
        self.assertEqual(rb.rebuild(capture(own + fees(trades), '497', trades=trades, klines=klines))['verdict'], 'real_loss')
        ids = [dict(r, tradeId=t) for r, t in zip(on_time, (2, 2))]   # both rows name the first fill
        self.refused(capture(ids + fees(trades), '497', trades=trades, klines=klines), 'realized_pnl_not_at_fill')

    def test_a_row_naming_a_fill_must_also_carry_its_amount(self):
        # Main on 4d79d9f3: two partial closes 500 ms apart at -200 and +100, rows with
        # trade ids. Swapping only the two amounts keeps times, ids and the total.
        at = T0 + 2 * H
        trades = [trade(1, at - H, 'BUY', '2', '2000'), trade(2, at, 'SELL', '1', '1800', pnl='-200'),
                  trade(3, at + 500, 'SELL', '1', '2100', pnl='100')]
        klines = [bar(at - H + m * rb.MINUTE, '2100', '1800') for m in range(62)]
        rows = [dict(income(1, at, '-200', 'REALIZED_PNL', 'ETHUSDT'), tradeId=2),
                dict(income(2, at + 500, '100', 'REALIZED_PNL', 'ETHUSDT'), tradeId=3)]
        swapped = [dict(rows[0], income='100'), dict(rows[1], income='-200')]
        self.assertEqual(rb.rebuild(capture(rows + fees(trades), '896', trades=trades, klines=klines))['verdict'],
                         'real_loss')
        self.refused(capture(swapped + fees(trades), '896', trades=trades, klines=klines), 'realized_pnl_not_at_fill')

    def test_a_transfer_with_a_position_open_is_refused(self):
        rows = [income(1, T0 + 2 * H, '-100'), income(2, T0 + 3 * H, '0', 'REALIZED_PNL', 'ETHUSDT')]
        trades = [trade(1, T0 + 1 * H, 'BUY', '1', '2000'), trade(2, T0 + 3 * H, 'SELL', '1', '2000')]
        klines = [bar(T0 + 1 * H + m * rb.MINUTE, '2000', '2000') for m in range(121)]
        self.refused(capture(rows + fees(trades), '898', trades=trades, klines=klines), 'position_open_at_transfer')

    def test_the_command_line_exit_codes(self):
        with TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            path.write_text(json.dumps(capture([income(1, T0 + 20 * H, '-271.1')], '500')))
            self.assertEqual(rb.main([str(path)]), 0)
            rows = [income(1, T0 + 2 * H, '-300', 'REALIZED_PNL', 'ETHUSDT')]
            trades = [trade(1, T0 + 1 * H, 'BUY', '1', '2000'), trade(2, T0 + 2 * H, 'SELL', '1', '1700', pnl='-300')]
            klines = [bar(T0 + 1 * H + m * rb.MINUTE, '2000', '1700') for m in range(61)]
            path.write_text(json.dumps(capture(rows + fees(trades), '698', trades=trades, klines=klines)))
            self.assertEqual(rb.main([str(path)]), 1)
            path.write_text('{}')
            self.assertEqual(rb.main([str(path)]), 2)


if __name__ == '__main__':
    unittest.main()


class Capture(unittest.TestCase):
    def test_capture_reads_what_rebuild_needs_and_only_marks_while_open(self):
        rows = [income(1, T0 + 20 * H, '-200')]
        trades = [trade(1, T0 + 1 * H, 'BUY', '1', '3000'), trade(2, T0 + 3 * H, 'SELL', '1', '3000')]
        asked, fetched = [], []

        class Reader:
            def read(self, path, params=None):
                asked.append(path)
                if path == rb.ASSET_MODE:
                    return {'multiAssetsMargin': False}
                if path == rb.ACCOUNT:
                    return {'assets': [{'asset': 'USDT', 'walletBalance': '798'}], 'positions': []}
                if path == rb.INCOME:
                    return [r for r in rows + fees(trades) if params['startTime'] <= r['time'] <= params['endTime']]
                if path == rb.TRADES:
                    return [t for t in trades if t['id'] >= params['fromId']]
                raise AssertionError(path)

        def fetch(url):
            fetched.append(url)
            return [bar(T0 + 1 * H + m * rb.MINUTE, '3000', '2990') for m in range(121)]

        doc = rb.capture(Reader(), fetch, START, '1000', lambda: END / 1000)
        self.assertNotIn('/fapi/v1/order', asked)
        self.assertEqual(len(fetched), 1)
        self.assertIn(f'startTime={T0 + 1 * H}', fetched[0])
        out = rb.rebuild(doc)
        self.assertEqual(out['verdict'], 'transfers')
        self.assertEqual(out['fills'], 2)
        self.assertEqual(out['end_ms'], END)

    def test_income_stamped_during_the_account_read_is_refused(self):
        clock = iter([END / 1000, (END + 2000) / 1000])

        class Reader:
            def read(self, path, params=None):
                if path == rb.ASSET_MODE:
                    return {'multiAssetsMargin': False}
                if path == rb.ACCOUNT:
                    return {'assets': [{'asset': 'USDT', 'walletBalance': '1000'}], 'positions': []}
                if path == rb.INCOME:
                    late = income(9, END + 1000, '-1', 'FUNDING_FEE', 'ETHUSDT')
                    return [late] if params['startTime'] <= late['time'] <= params['endTime'] else []
                raise AssertionError(path)

        with self.assertRaises(rb.Refused) as e:
            rb.capture(Reader(), lambda url: [], START, '1000', lambda: next(clock))
        self.assertEqual(str(e.exception), 'income_during_account_read')

    def test_multi_asset_mode_is_refused(self):
        doc = capture([], '1000')
        doc['multi_assets'] = True
        with self.assertRaises(rb.Refused) as e:
            rb.rebuild(doc)
        self.assertEqual(str(e.exception), 'multi_assets_mode')
