"""live_first_entry_v1: SDK profit bounds, typed JSON equality, rolling-model numbers and deadlines."""
import os
import time
import unittest
from decimal import Decimal

import executor.live_first_entry_v1 as L
from producer.contract_v1 import ContractError

CODE = 'live_development_realized_drawdown_profit'


class SdkProfit(unittest.TestCase):
    def refused(self, value):
        with self.assertRaises(ContractError) as raised:
            L._sdk_profit(value)
        self.assertEqual(str(raised.exception), CODE)

    def test_int_and_decimal_are_returned_as_decimal(self):
        for value, expected in ((5, Decimal(5)), (-7, Decimal(-7)), (0, Decimal(0)),
                                (Decimal('-12.5'), Decimal('-12.5'))):
            got = L._sdk_profit(value)
            self.assertEqual(got, expected)
            self.assertIs(type(got), Decimal)

    def test_other_types_are_refused(self):
        for value in (1.5, '1', True, None, [1]):
            self.refused(value)

    def test_non_finite_is_refused(self):
        for value in (Decimal('NaN'), Decimal('Infinity'), Decimal('-Infinity')):
            self.refused(value)

    def test_magnitude_stays_below_ten_to_eighteen(self):
        self.assertEqual(L._sdk_profit(10**18 - 1), Decimal(10**18 - 1))
        self.assertEqual(L._sdk_profit(Decimal(-(10**18) + 1)), Decimal(-(10**18) + 1))
        self.refused(10**18)
        self.refused(-(10**18))
        self.refused(Decimal('1E+18'))
        for value in (10**18 + 1, -(10**18) - 1, Decimal(10**18 + 1), Decimal(-(10**18) - 1)):
            self.refused(value)

    def test_at_most_eighteen_decimal_places(self):
        self.assertEqual(L._sdk_profit(Decimal('0.000000000000000001')), Decimal('1E-18'))
        self.assertEqual(L._sdk_profit(Decimal('1E+5')), Decimal(100000))
        self.refused(Decimal('0.0000000000000000001'))
        self.refused(Decimal('-1E-19'))


class SameTyped(unittest.TestCase):
    def test_equal_scalars(self):
        for value in (1, 1.5, 'a', None, True, False):
            self.assertIs(L._same_typed(value, value), True)

    def test_types_are_kept_apart(self):
        for left, right in ((True, 1), (1, True), (1, 1.0), (False, 0), (0, None), ('1', 1)):
            self.assertIs(L._same_typed(left, right), False)

    def test_scalars_must_be_equal(self):
        self.assertIs(L._same_typed(1, 2), False)
        self.assertIs(L._same_typed('a', 'b'), False)

    def test_dicts_need_the_same_keys_and_typed_values(self):
        self.assertIs(L._same_typed({'a': 1, 'b': [True]}, {'b': [True], 'a': 1}), True)
        self.assertIs(L._same_typed({'a': 1}, {'a': True}), False)
        self.assertIs(L._same_typed({'a': 1}, {'a': 1, 'b': 1}), False)
        self.assertIs(L._same_typed({'a': 1, 'b': 1}, {'a': 1}), False)
        self.assertIs(L._same_typed({'a': 1}, {'b': 1}), False)
        self.assertIs(L._same_typed({}, {}), True)

    def test_lists_need_the_same_length_and_typed_items(self):
        self.assertIs(L._same_typed([1, {'x': False}], [1, {'x': False}]), True)
        self.assertIs(L._same_typed([1, 2], [1, True]), False)
        self.assertIs(L._same_typed([1], [1, 1]), False)
        self.assertIs(L._same_typed([1, 1], [1]), False)
        self.assertIs(L._same_typed([], []), True)
        self.assertIs(L._same_typed([[1]], [[True]]), False)

    def test_subclasses_are_not_the_same_type(self):
        class Tagged(dict):
            pass
        self.assertIs(L._same_typed({'a': 1}, Tagged(a=1)), False)
        self.assertIs(L._same_typed([1], (1,)), False)

    def test_only_lists_and_dicts_are_compared_item_by_item(self):
        self.assertIs(L._same_typed((1,), (True,)), True)

    def test_nested_dict_value_types(self):
        self.assertIs(L._same_typed({'a': {'b': 1}}, {'a': {'b': 1.0}}), False)
        self.assertIs(L._same_typed({'a': {'b': 1}}, {'a': {'b': 1}}), True)


class FloatValues(unittest.TestCase):
    def test_numbers_become_floats(self):
        got = L._float_values([1, 2.5, [3, [-4]]])
        self.assertEqual(got, [1.0, 2.5, [3.0, [-4.0]]])
        self.assertIs(type(got[0]), float)
        self.assertIs(type(got[2][1][0]), float)
        self.assertIs(type(L._float_values(7)), float)

    def test_negative_zero_becomes_positive_zero(self):
        for value in (-0.0, 0, 0.0):
            got = L._float_values(value)
            self.assertEqual(str(got), '0.0')
        self.assertEqual(str(L._float_values([-0.0])[0]), '0.0')

    def test_non_numbers_are_refused(self):
        for value in (True, '1', None, (1,), {'a': 1}, Decimal(1), [1, 'x']):
            with self.assertRaises(ValueError) as raised:
                L._float_values(value)
            self.assertEqual(str(raised.exception), 'rolling_model_non_numeric')

    def test_empty_list(self):
        self.assertEqual(L._float_values([]), [])


class UtcSeconds(unittest.TestCase):
    def test_exact_zulu_second(self):
        self.assertEqual(L._utc_seconds('2026-12-15T00:00:00Z'), 1797292800)
        self.assertEqual(L._utc_seconds('1970-01-01T00:00:01Z'), 1)
        self.assertIs(type(L._utc_seconds('2026-12-15T00:00:00Z')), int)

    def test_host_time_zone_is_ignored(self):
        old = os.environ.get('TZ')
        os.environ['TZ'] = 'Asia/Tokyo'
        time.tzset()
        try:
            got = L._utc_seconds('2026-12-15T00:00:00Z')
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()
        self.assertEqual(got, 1797292800)

    def test_other_shapes_are_refused(self):
        for value in ('2026-12-15T00:00:00+00:00', '2026-12-15T00:00:00.5Z', '2026-12-15 00:00:00Z',
                      '2026-12-15T00:00:00z', '2026-12-15T00:00Z', ' 2026-12-15T00:00:00Z',
                      '2026-12-15T00:00:00Z\n', 1797292800, None, b'2026-12-15T00:00:00Z'):
            with self.assertRaises(ValueError) as raised:
                L._utc_seconds(value)
            self.assertEqual(str(raised.exception), 'rolling_deadline_format')

    def test_shaped_but_impossible_dates_fail(self):
        with self.assertRaises(ValueError):
            L._utc_seconds('2026-02-30T00:00:00Z')


if __name__ == '__main__':
    unittest.main()
