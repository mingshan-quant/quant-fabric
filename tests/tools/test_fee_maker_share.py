"""#1265 fee drag: maker/taker split of fills reads fees as paid and never fills gaps with 0."""
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
spec = importlib.util.spec_from_file_location('fee', ROOT / 'tools/fee_maker_share.py')
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)

MAKER, TAKER = '0.0002', '0.0005'


def fill(i, order, price, qty, maker, *, asset='USDT', commission=None, symbol='ETHUSDT'):
    quote = Decimal(price) * Decimal(qty)
    rate = Decimal(MAKER if maker else TAKER)
    if commission is None:
        commission = (quote * rate).quantize(Decimal('0.00000001'))
    return dict(id=i, orderId=order, symbol=symbol, price=price, qty=qty, quoteQty=str(quote),
                commission=str(commission), commissionAsset=asset, maker=maker, time=1_768_435_200_000 + i)


class Split(unittest.TestCase):
    def rows(self):
        # order 1: two maker fills; order 2: one maker, one taker; order 3: taker.
        return [fill(1, 1, '2000.00', '0.010', True), fill(2, 1, '2000.00', '0.015', True),
                fill(3, 2, '2001.50', '0.010', True), fill(4, 2, '2001.60', '0.010', False),
                fill(5, 3, '150.25', '1.0', False, symbol='SOLUSDT')]

    def test_split_and_bounds_from_the_fills_themselves(self):
        got = F.split(self.rows(), MAKER, TAKER)
        notional = Decimal('20') + Decimal('30') + Decimal('20.015') + Decimal('20.016') + Decimal('150.25')
        maker = Decimal('20') + Decimal('30') + Decimal('20.015')
        self.assertEqual((got['fills'], got['orders'], got['maker_fills']), (5, 3, 3))
        self.assertEqual((got['orders_all_maker'], got['orders_mixed']), (1, 1))
        self.assertEqual(Decimal(got['notional']), notional)
        self.assertEqual(Decimal(got['maker_notional']), maker)
        paid = sum(Decimal(r['commission']) for r in self.rows())
        self.assertEqual(Decimal(got['fee_paid']), paid)
        self.assertEqual(Decimal(got['fee_if_all_maker']), notional * Decimal(MAKER))
        self.assertEqual(Decimal(got['fee_if_all_taker']), notional * Decimal(TAKER))
        self.assertEqual(Decimal(got['saving_upper_bound']), paid - notional * Decimal(MAKER))
        self.assertLessEqual(Decimal(got['fee_if_all_maker']), Decimal(got['fee_paid']))
        self.assertLessEqual(Decimal(got['fee_paid']), Decimal(got['fee_if_all_taker']))
        self.assertEqual(got['fills_off_rate'], 0)
        self.assertEqual(got['saving_kind'], 'UPPER_BOUND_IGNORES_NON_FILL_AND_ADVERSE_SELECTION')

    def test_order_of_rows_does_not_matter(self):
        rows = self.rows()
        self.assertEqual(F.split(rows, MAKER, TAKER), F.split(rows[::-1], MAKER, TAKER))

    def test_other_commission_asset_is_unknown_not_zero(self):
        rows = self.rows()
        rows[4] = fill(5, 3, '150.25', '1.0', False, asset='BNB', commission='0.0001', symbol='SOLUSDT')
        got = F.split(rows, MAKER, TAKER)
        self.assertEqual((got['fee_paid'], got['saving_upper_bound'], got['fills_off_rate']),
                         ('UNKNOWN', 'UNKNOWN', 'UNKNOWN'))
        self.assertEqual(got['commission_assets_not_converted'], ['BNB'])
        # Notional figures stay known: they do not depend on the commission asset.
        self.assertEqual(got['maker_fills'], 3)

    def test_commission_off_the_given_rates_is_counted(self):
        rows = self.rows()
        rows[3] = fill(4, 2, '2001.60', '0.010', False, commission='0.00900000')
        self.assertEqual(F.split(rows, MAKER, TAKER)['fills_off_rate'], 1)

    def test_bad_input_is_refused(self):
        cases = {
            'fill_duplicate': lambda r: r.append(dict(r[0])),
            'fill_quote_mismatch': lambda r: r[0].update(quoteQty='21'),
            'fill_maker': lambda r: r[0].update(maker='true'),
            'fill_price': lambda r: r[0].update(price=2000.0),
            'fill_sign': lambda r: r[0].update(commission='-0.1'),
            'fill_fields': lambda r: r[0].pop('maker'),
            'fill_ids': lambda r: r[0].update(id='1'),
        }
        for reason, change in cases.items():
            rows = self.rows()
            change(rows)
            with self.subTest(reason), self.assertRaises(F.FillError) as raised:
                F.split(rows, MAKER, TAKER)
            self.assertEqual(str(raised.exception), reason)
        for maker, taker, reason in (('0.0005', '0.0002', 'rate_order'), ('-0.1', TAKER, 'rate_maker'),
                                     ('nan', TAKER, 'rate_maker'), (MAKER, '1', 'rate_taker')):
            with self.subTest(reason), self.assertRaises(F.FillError) as raised:
                F.split(self.rows(), maker, taker)
            self.assertEqual(str(raised.exception), reason)
        with self.assertRaises(F.FillError):
            F.split([], MAKER, TAKER)

    def test_command_line_reads_exchange_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fills.json'
            path.write_text(json.dumps(self.rows()))
            out = subprocess.run([sys.executable, str(ROOT / 'tools/fee_maker_share.py'), str(path),
                                  '--maker-rate', MAKER, '--taker-rate', TAKER],
                                 capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(out.stdout), F.split(self.rows(), MAKER, TAKER))


if __name__ == '__main__':
    unittest.main()
