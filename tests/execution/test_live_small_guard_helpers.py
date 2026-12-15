"""Small guards on the live paths that had no direct test: the public limit-market decimal reader and writer, the
daily native entry window, and the distinct venue fill identity check. Pure values and a fixed clock; nothing here
opens a database, reads a venue, or reaches an order."""
from collections import OrderedDict
from datetime import datetime, timezone
from decimal import Decimal
import unittest

from executor import daily_native_intents as D, freqtrade_supervisor as S, live_account_v1 as A
from producer.contract_v1 import ContractError


class LimitMarketNumber(unittest.TestCase):
    def test_plain_decimal_text_or_integer_is_read_exactly(self):
        for value, expected in (('1', Decimal('1')), ('0.001', Decimal('0.001')), (7, Decimal(7)),
                                ('0', Decimal(0)), ('9' * 24 + '.' + '1' * 24, Decimal('9' * 24 + '.' + '1' * 24))):
            self.assertEqual(S._limit_market_number(value), expected)

    def test_other_shapes_are_refused(self):
        for value in ('', '-1', '+1', '1.', '.5', '1e3', '1,0', ' 1', '1 ', '1\n', 'NaN', 'Infinity', '0x1',
                      '1' * 25, '1.' + '1' * 25, 1.5, True, None, b'1', Decimal('1'), -1, '١'):
            with self.assertRaises(ContractError) as caught:
                S._limit_market_number(value)
            self.assertEqual(str(caught.exception), 'live_limit_market_decimal')


class LimitMarketFixed(unittest.TestCase):
    def test_trailing_zeros_and_point_are_dropped_without_exponent(self):
        for value, expected in (('0.00100', '0.001'), ('1.000', '1'), ('10', '10'), ('100', '100'),
                                ('1E+2', '100'), ('1E-7', '0.0000001'), ('0', '0'), ('0.0', '0'),
                                ('120.50', '120.5')):
            self.assertEqual(S._limit_market_fixed(Decimal(value)), expected)

    def test_non_finite_is_none(self):
        for value in ('NaN', 'Infinity', '-Infinity', 'sNaN'):
            self.assertIsNone(S._limit_market_fixed(Decimal(value)))


class EntryWindow(unittest.TestCase):
    def intents(self, now, slot='09:30', seconds=600, start='2026-12-01T00:00:00Z', until='2026-12-02T00:00:00Z'):
        intents = object.__new__(D.DailyNativeIntents)
        intents.config = {'slot_jst': slot, 'entry_window_s': seconds,
                          'window': {'valid_from': start, 'valid_until': until}}
        intents.clock = lambda: now
        return intents

    def test_window_opens_at_the_jst_slot_and_lasts_its_seconds(self):
        cases = (('2026-12-01T00:30:00Z', True), ('2026-12-01T00:39:59.999999Z', True),
                 ('2026-12-01T00:29:59.999999Z', False), ('2026-12-01T00:40:00Z', False))
        for now, expected in cases:
            self.assertIs(self.intents(now).entry_window(), expected, now)

    def test_clock_may_be_a_datetime(self):
        now = datetime(2026, 12, 1, 0, 31, tzinfo=timezone.utc)
        self.assertIs(self.intents(now).entry_window(), True)

    def test_signed_validity_bounds_the_slot(self):
        self.assertIs(self.intents('2026-12-01T00:30:00Z', start='2026-12-01T00:30:00Z').entry_window(), True)
        self.assertIs(self.intents('2026-12-01T00:30:00Z', start='2026-12-01T00:30:01Z').entry_window(), False)
        self.assertIs(self.intents('2026-12-01T00:30:00Z', until='2026-12-01T00:30:00Z').entry_window(), False)
        self.assertIs(self.intents('2026-12-01T00:30:00Z', until='2026-12-01T00:30:01Z').entry_window(), True)

    def test_slot_uses_the_jst_calendar_day(self):
        self.assertIs(self.intents('2026-12-01T15:00:00Z', slot='00:00', until='2026-12-03T00:00:00Z')
                      .entry_window(), True)
        self.assertIs(self.intents('2026-12-01T00:00:00Z', slot='00:00').entry_window(), False)

    def test_window_length_comes_from_config(self):
        self.assertIs(self.intents('2026-12-01T00:30:01Z', seconds=1).entry_window(), False)
        self.assertIs(self.intents('2026-12-01T00:30:00Z', seconds=1).entry_window(), True)
        self.assertIs(self.intents('2026-12-01T00:30:00Z', seconds=0).entry_window(), False)

    def test_minutes_of_the_slot_count(self):
        self.assertIs(self.intents('2026-12-01T00:00:00Z', slot='09:00').entry_window(), True)
        self.assertIs(self.intents('2026-12-01T00:00:00Z', slot='09:01').entry_window(), False)


class DistinctFillIds(unittest.TestCase):
    def test_distinct_non_negative_integer_ids_pass(self):
        for fills in ([], [{'id': 0}], [{'id': 1}, {'id': 2}], [{'id': 5, 'qty': '1'}, {'id': 3}]):
            self.assertIs(A._distinct_fill_ids(fills), True, fills)

    def test_anything_else_fails(self):
        for fills in (None, {}, ({'id': 1},), 'x', [{'id': 1}, {'id': 1}], [{'id': -1}], [{'id': '1'}],
                      [{'id': 1.0}], [{'id': True}], [{}], [{'id': 1}, None], [{'id': 1}, [1]], [None],
                      [OrderedDict(id=1)]):
            self.assertIs(A._distinct_fill_ids(fills), False, fills)


if __name__ == '__main__':
    unittest.main()
