"""Closed hourly candle rows for the flow and panel features.  closed_flow_rows keeps exactly the 96 closed hours
before the boundary and binds each venue close to the SDK parse of the same hour; closed_panel_rows proves the extra
quote, trade-count and taker fields of every closed native hour, keeping the exchange's decimal text.  The panel
witness keeps one reading per pair per hour and quarantines a pair whose overlapping hours change.  Plain lists only;
no network, account, venue or order is touched."""
import unittest

from executor.account_native_ordinary import ClosedPanelWitness, closed_flow_rows, closed_panel_rows

HOUR = 3_600_000
BOUNDARY = 1_793_491_200_000
BEGIN = BOUNDARY - 96 * HOUR


def raw_row(opened, o='100', high='110', low='90', close='105', volume='12.5', quote='1312.50000000',
            count=7, taker_base='6', taker='630.25000000', close_time=None):
    return [opened, o, high, low, close, volume, opened + HOUR - 1 if close_time is None else close_time,
            quote, count, taker_base, taker, '0']


def native_row(row):
    return [row[0], *(float(value) for value in row[1:6])]


def flow_hours(count=96):
    raw = [raw_row(BEGIN + index * HOUR, close=str(100 + index)) for index in range(count)]
    return raw, [native_row(row) for row in raw]


def panel_hours(count=3):
    raw = [raw_row(BOUNDARY - (count - index) * HOUR, close=str(100 + index)) for index in range(count)]
    return raw, [native_row(row) for row in raw]


class Flow(unittest.TestCase):
    def test_the_96_closed_hours_give_close_quote_and_taker_buy(self):
        raw, native = flow_hours()
        rows = closed_flow_rows(raw, native, BOUNDARY)
        self.assertEqual(len(rows), 96)
        self.assertEqual(rows[0], (BEGIN, 100.0, 1312.5, 630.25))
        self.assertEqual(rows[-1], (BOUNDARY - HOUR, 195.0, 1312.5, 630.25))
        self.assertEqual([row[0] for row in rows], list(range(BEGIN, BOUNDARY, HOUR)))
        self.assertTrue(all(type(value) is float for row in rows for value in row[1:]))
        self.assertIs(type(rows), tuple)

    def test_rows_of_exactly_eleven_fields_are_enough(self):
        raw, native = flow_hours()
        self.assertEqual(closed_flow_rows([row[:11] for row in raw], native, BOUNDARY),
                         closed_flow_rows(raw, native, BOUNDARY))

    def test_hours_outside_the_window_are_ignored(self):
        raw, native = flow_hours()
        before, current = raw_row(BEGIN - HOUR), raw_row(BOUNDARY)
        rows = closed_flow_rows([before, *raw, current], [native_row(before), *native, native_row(current)], BOUNDARY)
        self.assertEqual([row[0] for row in rows], list(range(BEGIN, BOUNDARY, HOUR)))

    def test_any_hole_extra_or_reordered_hour_is_refused(self):
        raw, native = flow_hours()
        for name, rows in (('95 hours', raw[1:]), ('middle hole', raw[:40] + raw[41:]),
                           ('repeated hour', raw[:41] + raw[40:]), ('swapped', raw[:3] + [raw[4], raw[3]] + raw[5:]),
                           ('97 with an off-grid hour', raw[:50] + [raw_row(BEGIN + 50 * HOUR - 1)] + raw[50:])):
            with self.subTest(name):
                self.assertIsNone(closed_flow_rows(rows, native, BOUNDARY))

    def test_a_malformed_row_inside_the_window_is_a_hole(self):
        raw, native = flow_hours()
        for name, bad in (('short', raw[10][:10]), ('tuple', tuple(raw[10])), ('text time', [str(raw[10][0])] + raw[10][1:]),
                          ('bool time', [True] + raw[10][1:])):
            with self.subTest(name):
                self.assertIsNone(closed_flow_rows(raw[:10] + [bad] + raw[11:], native, BOUNDARY))

    def test_the_sdk_parse_must_be_a_list_of_unique_six_field_rows(self):
        raw, native = flow_hours()
        for name, parsed in (('tuple', tuple(native)), ('none', None), ('repeated hour', native + [native[5]]),
                             ('seven fields', native[:5] + [native[5] + [0.0]] + native[6:]),
                             ('text hour', native[:5] + [[str(native[5][0])] + native[5][1:]] + native[6:]),
                             ('float hour', native[:5] + [[float(native[5][0])] + native[5][1:]] + native[6:]),
                             ('not a row', native + ['x'])):
            with self.subTest(name):
                self.assertIsNone(closed_flow_rows(raw, parsed, BOUNDARY))

    def test_a_missing_or_different_sdk_close_is_refused(self):
        raw, native = flow_hours()
        missing = native[:7] + native[8:]
        changed = [list(row) for row in native]
        changed[7][4] += 0.5
        for name, parsed in (('missing', missing), ('different', changed)):
            with self.subTest(name):
                self.assertIsNone(closed_flow_rows(raw, parsed, BOUNDARY))

    def test_extra_sdk_rows_outside_the_window_do_not_matter(self):
        raw, native = flow_hours()
        self.assertEqual(len(closed_flow_rows(raw, [native_row(raw_row(BEGIN - HOUR)), *native], BOUNDARY)), 96)

    def test_numbers_and_numeric_text_are_both_accepted(self):
        raw, native = flow_hours()
        raw[3] = raw_row(BEGIN + 3 * HOUR, close=103, quote=1000.5, taker=0)
        raw[4] = raw_row(BEGIN + 4 * HOUR, close='104', quote='0', taker='0')
        raw[5] = raw_row(BEGIN + 5 * HOUR, close='105', quote='50', taker='50')
        rows = closed_flow_rows(raw, native, BOUNDARY)
        self.assertEqual(rows[3:6], ((BEGIN + 3 * HOUR, 103.0, 1000.5, 0.0), (BEGIN + 4 * HOUR, 104.0, 0.0, 0.0),
                                     (BEGIN + 5 * HOUR, 105.0, 50.0, 50.0)))

    def test_values_of_other_types_are_refused_even_when_they_convert(self):
        for field in ('close', 'quote', 'taker'):
            for value in (None, ['1'], True, b'1'):
                with self.subTest(field=field, value=value):
                    raw, native = flow_hours()
                    kw = dict(close='1', quote='5', taker='1')
                    kw[field] = value
                    raw[9] = raw_row(BEGIN + 9 * HOUR, **kw)
                    native[9][4] = 1.0
                    self.assertIsNone(closed_flow_rows(raw, native, BOUNDARY))

    def test_unreadable_or_infinite_values_are_refused(self):
        for field in ('close', 'quote', 'taker'):
            for value in ('abc', '', 'nan', 'inf', '-inf', '1e400', 10 ** 400):
                with self.subTest(field=field, value=value):
                    raw, native = flow_hours()
                    kw = dict(close='109', quote='5', taker='1')
                    kw[field] = value
                    raw[9] = raw_row(BEGIN + 9 * HOUR, **kw)
                    self.assertIsNone(closed_flow_rows(raw, native, BOUNDARY))

    def test_close_must_be_positive_and_taker_buy_within_quote(self):
        for name, kw in (('zero close', dict(close='0')), ('negative close', dict(close='-1')),
                         ('taker above quote', dict(quote='10', taker='10.000001')),
                         ('negative taker', dict(quote='10', taker='-0.1')),
                         ('negative quote', dict(quote='-1', taker='-2'))):
            with self.subTest(name):
                raw, native = flow_hours()
                raw[9] = raw_row(BEGIN + 9 * HOUR, **kw)
                native[9][4] = float(raw[9][4])
                self.assertIsNone(closed_flow_rows(raw, native, BOUNDARY))

    def test_close_time_must_be_the_last_millisecond_of_the_hour(self):
        for close_time in (BEGIN + 10 * HOUR + HOUR, BEGIN + 10 * HOUR + HOUR - 2, str(BEGIN + 11 * HOUR - 1),
                           float(BEGIN + 11 * HOUR - 1)):
            with self.subTest(close_time=close_time):
                raw, native = flow_hours()
                raw[10] = raw_row(BEGIN + 10 * HOUR, close='110', close_time=close_time)
                self.assertIsNone(closed_flow_rows(raw, native, BOUNDARY))


class Panel(unittest.TestCase):
    def test_closed_hours_keep_decimal_text_and_integer_counts(self):
        raw, native = panel_hours()
        raw[1] = raw_row(BOUNDARY - 2 * HOUR, close='101', quote='0.10000000', count='3', taker='0.00000000')
        self.assertEqual(closed_panel_rows(raw, native, BOUNDARY), (
            (BOUNDARY - 3 * HOUR, '1312.50000000', 7, '630.25000000'),
            (BOUNDARY - 2 * HOUR, '0.10000000', 3, '0E-8'),
            (BOUNDARY - HOUR, '1312.50000000', 7, '630.25000000')))

    def test_numbers_are_kept_as_their_text(self):
        raw, native = panel_hours(1)
        raw[0] = raw_row(BOUNDARY - HOUR, close='100', quote=12.5, count=2.0, taker=3)
        self.assertEqual(closed_panel_rows(raw, native, BOUNDARY), ((BOUNDARY - HOUR, '12.5', 2, '3'),))
        self.assertIs(type(closed_panel_rows(raw, native, BOUNDARY)[0][2]), int)

    def test_eleven_raw_fields_and_a_flat_hour_are_accepted(self):
        raw, native = panel_hours(2)
        raw[1] = raw_row(raw[1][0], o='100', high='100', low='100', close='100')
        native[1] = native_row(raw[1])
        self.assertEqual(closed_panel_rows([row[:11] for row in raw], native, BOUNDARY), (
            (raw[0][0], '1312.50000000', 7, '630.25000000'), (raw[1][0], '1312.50000000', 7, '630.25000000')))

    def test_the_open_hour_and_later_rows_are_left_out_of_both_lists(self):
        raw, native = panel_hours()
        current, later = raw_row(BOUNDARY), raw_row(BOUNDARY + HOUR)
        rows = closed_panel_rows([*raw, current, later], [*native, native_row(current)], BOUNDARY)
        self.assertEqual([row[0] for row in rows], [BOUNDARY - 3 * HOUR, BOUNDARY - 2 * HOUR, BOUNDARY - HOUR])

    def test_rows_that_are_not_lists_with_an_integer_hour_are_not_counted(self):
        raw, native = panel_hours()
        noise = [tuple(raw_row(BOUNDARY - 9 * HOUR)), [], [str(BOUNDARY - 9 * HOUR)], [True], 'x', None]
        self.assertEqual(len(closed_panel_rows(noise + raw, noise + native, BOUNDARY)), 3)

    def test_the_parse_must_be_a_list_and_both_sides_must_match_in_count(self):
        raw, native = panel_hours()
        for name, rows, parsed in (('tuple parse', raw, tuple(native)), ('no parse', raw, None),
                                   ('nothing closed', [], []), ('parse short', raw, native[1:]),
                                   ('raw short', raw[1:], native),
                                   ('parse repeats the last hour', raw, native + [list(native[-1])])):
            with self.subTest(name):
                self.assertIsNone(closed_panel_rows(rows, parsed, BOUNDARY))

    def test_at_most_1500_closed_hours(self):
        for count, accepted in ((1500, True), (1501, False)):
            with self.subTest(count=count):
                raw, native = panel_hours(count)
                self.assertEqual(closed_panel_rows(raw, native, BOUNDARY) is not None, accepted)

    def test_the_hours_must_run_without_a_gap_up_to_the_boundary(self):
        raw, native = panel_hours(4)
        late = [raw_row(BOUNDARY - (5 - index) * HOUR) for index in range(4)]
        for name, rows, parsed in (('gap', raw[:1] + raw[2:], native[:1] + native[2:]),
                                   ('swapped', [raw[1], raw[0]] + raw[2:], [native[1], native[0]] + native[2:]),
                                   ('ends an hour early', late, [native_row(row) for row in late]),
                                   ('parse hour off', raw, native[:3] + [[native[3][0] - 1] + native[3][1:]]),
                                   ('raw hour off', raw[:3] + [raw_row(raw[3][0] - 1, close=raw[3][4], close_time=raw[3][6])],
                                    native)):
            with self.subTest(name):
                self.assertIsNone(closed_panel_rows(rows, parsed, BOUNDARY))

    def test_row_shapes_and_close_time(self):
        raw, native = panel_hours(2)
        for name, rows, parsed in (('raw ten fields', [raw[0][:10], raw[1]], native),
                                   ('parse five fields', raw, [native[0][:5], native[1]]),
                                   ('parse seven fields', raw, [native[0] + [1.0], native[1]]),
                                   ('close time late', [raw_row(raw[0][0], close=raw[0][4], close_time=raw[0][0] + HOUR), raw[1]], native),
                                   ('close time text', [raw_row(raw[0][0], close=raw[0][4], close_time=str(raw[0][6])), raw[1]], native),
                                   ('close time float', [raw_row(raw[0][0], close=raw[0][4], close_time=float(raw[0][6])), raw[1]], native)):
            with self.subTest(name):
                self.assertIsNone(closed_panel_rows(rows, parsed, BOUNDARY))

    def test_prices_must_match_the_parse_and_be_ordered(self):
        for name, kw in (('different close', dict(close='105.5')), ('different volume', dict(close='100', volume='13')),
                         ('zero open', dict(o='0')), ('zero close', dict(close='0')),
                         ('zero high', dict(high='0', o='0', low='0', close='0')), ('negative low', dict(low='-1')),
                         ('low above high', dict(low='111')), ('negative volume', dict(volume='-0.1')),
                         ('nan close', dict(close='nan')), ('infinite high', dict(high='inf')),
                         ('unreadable', dict(close='abc'))):
            with self.subTest(name):
                raw, native = panel_hours(1)
                native_copy = [list(native[0])]
                raw[0] = raw_row(BOUNDARY - HOUR, **kw)
                if not name.startswith('different'):
                    try:
                        native_copy = [native_row(raw[0])]
                    except ValueError:
                        pass
                self.assertIsNone(closed_panel_rows(raw, native_copy, BOUNDARY))

    def test_zero_volume_with_no_trades_is_accepted(self):
        raw, native = panel_hours(1)
        raw[0] = raw_row(BOUNDARY - HOUR, volume='0', quote='0', count=0, taker='0')
        native = [native_row(raw[0])]
        self.assertEqual(closed_panel_rows(raw, native, BOUNDARY), ((BOUNDARY - HOUR, '0', 0, '0'),))

    def test_extra_fields_must_be_finite_bounded_and_consistent(self):
        for name, kw in (('quote nan', dict(quote='NaN')), ('count inf', dict(count='Infinity')),
                         ('negative quote', dict(quote='-1', taker='-2')), ('negative count', dict(count=-1)),
                         ('negative taker', dict(taker='-0.5')), ('quote at 10**24', dict(quote=str(10 ** 24))),
                         ('count at 10**24', dict(count=10 ** 24)),
                         ('taker at 10**24', dict(quote=str(10 ** 24 + 1), taker=str(10 ** 24))),
                         ('fractional count', dict(count='2.5')), ('taker above quote', dict(quote='10', taker='10.01')),
                         ('quote without trades', dict(count=0, quote='0.01', taker='0')),
                         ('unreadable quote', dict(quote='abc')), ('unreadable count', dict(count=None))):
            with self.subTest(name):
                raw, native = panel_hours(1)
                raw[0] = raw_row(BOUNDARY - HOUR, **kw)
                native = [native_row(raw[0])]
                self.assertIsNone(closed_panel_rows(raw, native, BOUNDARY))
                raw[0] = raw_row(BOUNDARY - HOUR)
                self.assertIsNotNone(closed_panel_rows(raw, native, BOUNDARY))

    def test_values_just_under_the_bound_are_accepted(self):
        top = str(10 ** 24 - 1)
        raw, native = panel_hours(1)
        raw[0] = raw_row(BOUNDARY - HOUR, close='100', quote=top, count=top, taker=top)
        self.assertEqual(closed_panel_rows(raw, native, BOUNDARY), ((BOUNDARY - HOUR, top, 10 ** 24 - 1, top),))

    def test_taker_equal_to_quote_and_trades_without_quote_are_accepted(self):
        raw, native = panel_hours(2)
        raw[0] = raw_row(raw[0][0], close=raw[0][4], quote='5', taker='5', count=1)
        raw[1] = raw_row(raw[1][0], close=raw[1][4], quote='0', taker='0', count=4)
        self.assertEqual(closed_panel_rows(raw, native, BOUNDARY), ((raw[0][0], '5', 1, '5'), (raw[1][0], '0', 4, '0')))


class Witness(unittest.TestCase):
    def setUp(self):
        self.witness = ClosedPanelWitness()
        self.raw, self.native = panel_hours(3)

    def capture(self, pair='A/USDT:USDT', count=3, boundary=BOUNDARY, raw=None, native=None):
        if raw is None:
            raw, native = panel_hours(count) if boundary == BOUNDARY else self.later(count, boundary)
        self.witness.capture(pair, boundary, raw, native)

    @staticmethod
    def later(count, boundary):
        raw = [raw_row(boundary - (count - index) * HOUR, close=str(100 + index)) for index in range(count)]
        return raw, [native_row(row) for row in raw]

    def test_a_first_good_reading_is_kept_for_its_hour(self):
        self.capture()
        self.assertEqual(self.witness.hour, BOUNDARY)
        self.assertEqual(self.witness.rows, {'A/USDT:USDT': closed_panel_rows(self.raw, self.native, BOUNDARY)})
        self.assertEqual(self.witness.conflicts, set())

    def test_a_bad_first_reading_keeps_nothing_and_is_not_a_conflict(self):
        self.capture(raw=self.raw, native=None)
        self.assertEqual((self.witness.hour, self.witness.rows, self.witness.conflicts), (BOUNDARY, {}, set()))

    def test_a_longer_agreeing_reading_replaces_a_shorter_one(self):
        self.capture(count=2)
        self.capture(count=3)
        self.assertEqual(len(self.witness.rows['A/USDT:USDT']), 3)

    def test_a_shorter_or_equal_agreeing_reading_keeps_the_longer_one(self):
        raw, native = panel_hours(4)
        self.capture(raw=raw, native=native)
        kept = self.witness.rows['A/USDT:USDT']
        for count in (4, 2):
            with self.subTest(count=count):
                self.capture(raw=raw[-count:], native=native[-count:])
                self.assertIs(self.witness.rows['A/USDT:USDT'], kept)
                self.assertEqual(self.witness.conflicts, set())

    def test_a_changed_overlapping_hour_quarantines_the_pair_for_the_hour(self):
        self.capture(count=3)
        raw, native = panel_hours(2)
        raw[0] = raw_row(raw[0][0], close=raw[0][4], quote='999')
        self.capture(raw=raw, native=native)
        self.assertNotIn('A/USDT:USDT', self.witness.rows)
        self.assertEqual(self.witness.conflicts, {'A/USDT:USDT'})
        self.capture(count=3)
        self.assertNotIn('A/USDT:USDT', self.witness.rows)

    def test_a_changed_last_hour_with_the_same_first_hour_is_a_conflict(self):
        raw, native = panel_hours(3)
        self.capture(raw=raw, native=native)
        again = [list(row) for row in raw[-2:]]
        again[-1] = raw_row(again[-1][0], close=again[-1][4], quote='999')
        self.assertEqual(again[0], list(raw[-2]))
        self.capture(raw=again, native=[native_row(row) for row in again])
        self.assertNotIn('A/USDT:USDT', self.witness.rows)
        self.assertEqual(self.witness.conflicts, {'A/USDT:USDT'})
        self.capture(raw=raw, native=native)
        self.assertNotIn('A/USDT:USDT', self.witness.rows)

    def test_a_change_in_an_older_hour_beyond_the_overlap_is_not_compared(self):
        self.capture(count=2)
        raw, native = panel_hours(3)
        raw[0] = raw_row(raw[0][0], close=raw[0][4], quote='999')
        self.capture(raw=raw, native=native)
        self.assertEqual(self.witness.rows['A/USDT:USDT'][0][1], '999')
        self.assertEqual(self.witness.conflicts, set())

    def test_a_bad_reading_after_a_good_one_quarantines_the_pair(self):
        self.capture()
        self.capture(raw=self.raw, native=None)
        self.assertEqual((self.witness.rows, self.witness.conflicts), ({}, {'A/USDT:USDT'}))

    def test_pairs_are_kept_apart(self):
        self.capture('A/USDT:USDT')
        self.capture('B/USDT:USDT', count=2)
        self.capture('A/USDT:USDT', raw=self.raw, native=None)
        self.assertEqual(set(self.witness.rows), {'B/USDT:USDT'})
        self.assertEqual(self.witness.conflicts, {'A/USDT:USDT'})

    def test_a_new_hour_starts_clean(self):
        self.capture('A/USDT:USDT')
        self.capture('B/USDT:USDT')
        self.capture('A/USDT:USDT', raw=self.raw, native=None)
        nxt = BOUNDARY + HOUR
        self.capture('A/USDT:USDT', boundary=nxt)
        self.assertEqual(self.witness.hour, nxt)
        self.assertEqual(set(self.witness.rows), {'A/USDT:USDT'})
        self.assertEqual(self.witness.rows['A/USDT:USDT'][-1][0], nxt - HOUR)
        self.assertEqual(self.witness.conflicts, set())

    def test_the_same_hour_again_keeps_what_was_found(self):
        self.capture('A/USDT:USDT')
        self.capture('B/USDT:USDT', raw=self.raw, native=None)
        self.capture('A/USDT:USDT', raw=self.raw[:0], native=[])
        self.assertEqual(self.witness.hour, BOUNDARY)
        self.assertEqual((self.witness.rows, self.witness.conflicts), ({}, {'A/USDT:USDT'}))


if __name__ == '__main__':
    unittest.main()
