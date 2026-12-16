"""Small rotation rules: a signed retirement cuts over only inside its own window and only for the writer, successor
and admission it names; timestamps are read as UTC; the ranking key prefers doubled-cost profit, then positive
walk-forward folds; a pair is market-eligible only when exactly one venue symbol of that name is TRADING; the runtime
proof binds the run, package, plan and worker uid.  The flat-run clock counts only real fills.  Plain dicts and a stand-in
market list only; no file, process, network, account or order is touched."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock
import os
import time
import unittest

from executor import native_test_rotation as R
from producer.contract_v1 import ContractError

NOW = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)
NOW_TEXT = '2026-12-16T03:00:00Z'
OLD, NEXT, ADMISSION = 'a' * 64, 'b' * 64, 'c' * 64


def event(**retirement):
    signed = dict(execute_at='2026-12-16T02:00:00Z', expires_at='2026-12-16T04:00:00Z',
                  writer_package_sha256=OLD, successor_package_sha256=NEXT, successor_admission_sha256=ADMISSION)
    signed.update(retirement)
    return {'old': OLD, 'next': NEXT, 'signed_retirement': signed}


class Cutover(unittest.TestCase):
    def refused(self, value, admission=ADMISSION, now=NOW_TEXT, reason='native_rotation_retirement_cutover_authority_expired'):
        with self.assertRaises(ContractError) as caught:
            R.check_retirement_cutover(value, admission, now)
        self.assertEqual(str(caught.exception), reason)

    def test_inside_the_window_for_the_named_packages_is_allowed(self):
        self.assertIsNone(R.check_retirement_cutover(event(), ADMISSION, NOW_TEXT))

    def test_the_window_includes_its_start_and_excludes_its_end(self):
        self.assertIsNone(R.check_retirement_cutover(event(), ADMISSION, '2026-12-16T02:00:00Z'))
        self.assertIsNone(R.check_retirement_cutover(event(), ADMISSION, '2026-12-16T03:59:59.999999Z'))
        for now in ('2026-12-16T01:59:59.999999Z', '2026-12-16T04:00:00Z', '2026-12-16T05:00:00Z'):
            with self.subTest(now=now):
                self.refused(event(), now=now)

    def test_every_clock_must_be_utc_z_text(self):
        for now in ('2026-12-16T12:00:00+09:00', NOW, '2026-12-16 03:00:00Z'):
            with self.subTest(now=now):
                self.refused(event(), now=now, reason='utc_z_required')
        for field in ('execute_at', 'expires_at'):
            with self.subTest(field=field):
                self.refused(event(**{field: '2026-12-16T04:00:00+00:00'}), reason='utc_z_required')

    def test_the_writer_successor_and_admission_must_all_match(self):
        for name, value, admission in (
                ('old writer', dict(event(), old='d' * 64), ADMISSION),
                ('next package', dict(event(), next='d' * 64), ADMISSION),
                ('signed writer', event(writer_package_sha256='d' * 64), ADMISSION),
                ('signed successor', event(successor_package_sha256='d' * 64), ADMISSION),
                ('admission', event(), 'd' * 64),
                ('signed admission', event(successor_admission_sha256='d' * 64), ADMISSION),
                ('swapped', dict(event(), old=NEXT, next=OLD), ADMISSION)):
            with self.subTest(name):
                self.refused(value, admission)

    def test_an_empty_or_reversed_window_allows_nothing(self):
        for start, end in (('2026-12-16T03:00:00Z', '2026-12-16T03:00:00Z'),
                           ('2026-12-16T04:00:00Z', '2026-12-16T02:00:00Z')):
            with self.subTest(start=start, end=end):
                self.refused(event(execute_at=start, expires_at=end))


class Timestamp(unittest.TestCase):
    def test_z_offsets_and_naive_values_all_come_back_in_utc(self):
        expected = datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)
        for value in ('2026-12-16T03:00:00Z', '2026-12-16T03:00:00+00:00', '2026-12-16T12:00:00+09:00',
                      '2026-12-16 03:00:00', datetime(2026, 12, 16, 3, 0), expected,
                      datetime(2026, 12, 15, 22, 0, tzinfo=timezone(timedelta(hours=-5)))):
            with self.subTest(value=value):
                result = R.timestamp(value)
                self.assertEqual(result, expected)
                self.assertEqual(result.utcoffset(), timedelta(0))
                self.assertEqual(result.tzinfo, timezone.utc)
                self.assertEqual(result.hour, 3)

    def test_naive_values_stay_utc_when_the_host_clock_is_elsewhere(self):
        def restore():
            time.tzset()
        self.addCleanup(restore)
        with mock.patch.dict(os.environ, {'TZ': 'Asia/Tokyo'}):
            time.tzset()
            for value in ('2026-12-16 03:00:00', datetime(2026, 12, 16, 3, 0)):
                with self.subTest(value=value):
                    self.assertEqual(R.timestamp(value), datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc))

    def test_unreadable_text_is_refused(self):
        for value in ('yesterday', '', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                R.timestamp(value)


def snapshot(rounds=0, trades=(), orders=()):
    return {'completed_rounds': rounds, 'trades': list(trades), 'orders': list(orders)}


def order(filled='1', **dates):
    return dict({'ft_is_open': False, 'filled': filled}, **dates)


class FlatClock(unittest.TestCase):
    start = NOW - timedelta(hours=100)

    def test_an_open_trade_or_order_stops_every_reason(self):
        for value in (snapshot(5, trades=[{'is_open': True}]), snapshot(5, orders=[{'ft_is_open': True, 'filled': 0}]),
                      snapshot(5, trades=[{'is_open': False}, {'is_open': 1}])):
            with self.subTest(value=value):
                self.assertIsNone(R.due(value, self.start, NOW, NOW - timedelta(days=1)))

    def test_the_package_expiry_comes_before_the_trade_count(self):
        self.assertEqual(R.due(snapshot(3), NOW, NOW, NOW), 'EXPIRED_PACKAGE_FLAT')
        self.assertEqual(R.due(snapshot(3), NOW, NOW, '2026-12-16T12:00:00+09:00'), 'EXPIRED_PACKAGE_FLAT')
        self.assertEqual(R.due(snapshot(3), NOW, NOW, NOW + timedelta(microseconds=1)), 'THREE_CLOSED_TRADES')

    def test_three_closed_rounds_are_enough_and_two_are_not(self):
        self.assertEqual(R.due(snapshot(3), NOW, NOW), 'THREE_CLOSED_TRADES')
        self.assertEqual(R.due(snapshot(4), NOW, NOW), 'THREE_CLOSED_TRADES')
        self.assertIsNone(R.due(snapshot(2), NOW, NOW))

    def test_72_hours_without_a_fill_counts_from_the_later_of_start_and_last_fill(self):
        start = NOW - timedelta(hours=72)
        self.assertEqual(R.due(snapshot(), start, NOW), 'NO_FILL_72_HOURS')
        self.assertIsNone(R.due(snapshot(), start + timedelta(microseconds=1), NOW))
        fill = order(order_filled_date=(NOW - timedelta(hours=71)).isoformat())
        self.assertIsNone(R.due(snapshot(orders=[fill]), start, NOW))
        old_fill = order(order_filled_date=(NOW - timedelta(hours=90)).isoformat())
        self.assertEqual(R.due(snapshot(orders=[old_fill]), NOW - timedelta(hours=95), NOW), 'NO_FILL_72_HOURS')

    def test_a_fill_before_the_start_does_not_move_the_clock_back(self):
        old = (NOW - timedelta(hours=90)).isoformat()
        self.assertIsNone(R.due(snapshot(orders=[order(order_filled_date=old)]), NOW - timedelta(hours=1), NOW))

    def test_the_latest_of_several_fills_counts_whatever_their_order(self):
        recent, old = (NOW - timedelta(hours=2)).isoformat(), (NOW - timedelta(hours=90)).isoformat()
        for dates in ((recent, old), (old, recent)):
            with self.subTest(dates=dates):
                value = snapshot(orders=[order(order_filled_date=date) for date in dates])
                self.assertIsNone(R.due(value, self.start, NOW))

    def test_unfilled_orders_do_not_reset_the_clock(self):
        for filled in (0, '0', None, '0.0', '-1'):
            with self.subTest(filled=filled):
                value = snapshot(orders=[order(filled, order_filled_date=NOW.isoformat())])
                self.assertEqual(R.due(value, self.start, NOW), 'NO_FILL_72_HOURS')

    def test_the_fill_date_falls_back_to_update_then_order_date(self):
        recent, old = (NOW - timedelta(hours=1)).isoformat(), (NOW - timedelta(hours=99)).isoformat()
        for dates in (dict(order_filled_date=recent, order_update_date=old, order_date=old),
                      dict(order_filled_date=None, order_update_date=recent, order_date=old),
                      dict(order_update_date=None, order_date=recent),
                      dict(order_date=recent.replace('+00:00', ''))):
            with self.subTest(dates=dates):
                self.assertIsNone(R.due(snapshot(orders=[order(**dates)]), self.start, NOW))
        stale = dict(order_filled_date=old, order_update_date=recent, order_date=recent)
        self.assertEqual(R.due(snapshot(orders=[order(**stale)]), self.start, NOW), 'NO_FILL_72_HOURS')

    def test_a_filled_order_without_any_date_is_refused(self):
        with self.assertRaises(ContractError) as caught:
            R.due(snapshot(orders=[order()]), self.start, NOW)
        self.assertEqual(str(caught.exception), 'native_rotation_filled_order_time_missing')


class Rank(unittest.TestCase):
    def test_positive_doubled_cost_then_positive_folds_then_profit(self):
        evidence = {'double_cost': {'Absolute profit': '12.5 USDT'},
                    'walk_forward': [{'metrics': {'profit_total_abs': 3}}, {'metrics': {'Absolute profit': '-1'}},
                                     {'metrics': {'Absolute profit': '0'}}, {'metrics': {'Absolute profit': '+0.01'}}]}
        self.assertEqual(R.rank_evidence(evidence), (True, 2, Decimal('12.5')))

    def test_the_absolute_profit_label_wins_over_the_total_field(self):
        self.assertEqual(R.rank_evidence({'double_cost': {'Absolute profit': '-2', 'profit_total_abs': 9}}),
                         (False, 0, Decimal('-2')))
        self.assertEqual(R.rank_evidence({'double_cost': {'profit_total_abs': 9.25}}), (True, 0, Decimal('9.25')))

    def test_zero_profit_is_not_positive(self):
        self.assertEqual(R.rank_evidence({'double_cost': {'Absolute profit': '0.00 USDT'}}), (False, 0, Decimal('0')))

    def test_unreadable_profit_ranks_lowest(self):
        low = Decimal('-Infinity')
        for metrics in (None, [], 'x', {}, {'Absolute profit': None}, {'Absolute profit': True},
                        {'Absolute profit': '1e3'}, {'Absolute profit': '1.'}, {'Absolute profit': '.5'},
                        {'Absolute profit': '12 BTC'}, {'Absolute profit': 'nan'}, {'Absolute profit': [1]},
                        {'Absolute profit': '1,000'}, {'Absolute profit': '7USDT'},
                        {'Absolute profit': 'USDT 7'}, {'Absolute profit': '7 usdt'}):
            with self.subTest(metrics=metrics):
                self.assertEqual(R.rank_evidence({'double_cost': metrics}), (False, 0, low))
        self.assertEqual(R.rank_evidence({}), (False, 0, low))

    def test_spaces_and_the_usdt_suffix_are_allowed(self):
        for text, value in ((' 7 ', Decimal('7')), ('7 USDT', Decimal('7')), ('-7.25 USDT', Decimal('-7.25')),
                            (5, Decimal('5')), (1.5, Decimal('1.5'))):
            with self.subTest(text=text):
                self.assertEqual(R.rank_evidence({'double_cost': {'Absolute profit': text}})[2], value)

    def test_odd_fold_lists_count_nothing(self):
        double = {'Absolute profit': '1'}
        for folds in ('x', None, {'metrics': {'Absolute profit': '1'}}, ['x', None, {'metrics': None}, {}]):
            with self.subTest(folds=folds):
                self.assertEqual(R.rank_evidence({'double_cost': double, 'walk_forward': folds})[1], 0)

    def test_keys_sort_as_the_rotation_expects(self):
        best = {'double_cost': {'Absolute profit': '1'}, 'walk_forward': []}
        folds = {'double_cost': {'Absolute profit': '-5'},
                 'walk_forward': [{'metrics': {'Absolute profit': '1'}}] * 3}
        richer = {'double_cost': {'Absolute profit': '2'}, 'walk_forward': []}
        self.assertEqual(sorted([folds, best, richer], key=R.rank_evidence, reverse=True), [richer, best, folds])


class Market(unittest.TestCase):
    def market(self, *rows):
        calls = []

        def info():
            calls.append(1)
            return [dict(symbol=symbol, status=status) for symbol, status in rows]
        return info, calls

    def test_each_pair_needs_exactly_one_trading_symbol(self):
        info, calls = self.market(('BTCUSDT', 'TRADING'), ('ETHUSDT', 'TRADING'), ('XRPUSDT', 'BREAK'))
        self.assertIsNone(R._market_possible(['BTC/USDT:USDT', 'ETH/USDT:USDT'], info))
        self.assertEqual(len(calls), 1)

    def test_a_missing_halted_or_doubled_symbol_is_refused(self):
        for pairs, rows in ((['XRP/USDT:USDT'], [('XRPUSDT', 'BREAK')]), (['SOL/USDT:USDT'], [('BTCUSDT', 'TRADING')]),
                            (['BTC/USDT:USDT'], [('BTCUSDT', 'TRADING'), ('BTCUSDT', 'TRADING')]),
                            (['BTC/USDT:USDT', 'XRP/USDT:USDT'], [('BTCUSDT', 'TRADING'), ('XRPUSDT', 'SETTLING')]),
                            (['BTC/USDT:USDT'], [('BTCUSDT', 'trading')]),
                            (['BTC/USDT:USDT'], [('btcusdt', 'TRADING')])):
            with self.subTest(pairs=pairs, rows=rows):
                info, _ = self.market(*rows)
                with self.assertRaises(ContractError) as caught:
                    R._market_possible(pairs, info)
                self.assertEqual(str(caught.exception), R.MARKET_NOT_TRADING.split(':', 1)[1])

    def test_the_settle_currency_is_not_part_of_the_symbol(self):
        info, _ = self.market(('BTCUSDC', 'TRADING'), ('BTCUSDT', 'BREAK'))
        self.assertIsNone(R._market_possible(['BTC/USDC:USDC'], info))
        self.assertIsNone(R._market_possible(['BTC/USDC'], info))

    def test_no_pairs_needs_no_market_entry(self):
        info, calls = self.market()
        self.assertIsNone(R._market_possible([], info))
        self.assertEqual(len(calls), 1)


class Runtime(unittest.TestCase):
    def test_test_and_live_proofs_bind_run_package_plan_and_uid(self):
        record = {'run_id': 'run-1', 'package_sha256': OLD}
        plan = {'plan_sha256': NEXT}
        limits = SimpleNamespace(uid=65532)
        self.assertEqual(R.runtime_configuration(record, plan, limits), {
            'schema': 'native_current_TEST_runtime_v1', 'run_id': 'run-1', 'package_sha256': OLD,
            'plan_sha256': NEXT, 'uid': 65532, 'live': False})
        self.assertEqual(R.runtime_configuration(dict(record, mode='LIVE'), dict(plan, live_net_worker_sha256=ADMISSION),
                                                 limits), {
            'schema': 'native_current_LIVE_runtime_v1', 'run_id': 'run-1', 'package_sha256': OLD,
            'plan_sha256': NEXT, 'uid': 65532, 'live': True, 'live_net_worker_sha256': ADMISSION})

    def test_only_the_exact_live_mode_is_live(self):
        for mode in ('live', 'TEST', 'DRYRUN', None):
            with self.subTest(mode=mode):
                value = R.runtime_configuration({'run_id': 'r', 'package_sha256': OLD, 'mode': mode},
                                                {'plan_sha256': NEXT}, SimpleNamespace(uid=1))
                self.assertEqual((value['schema'], value['live']), ('native_current_TEST_runtime_v1', False))


if __name__ == '__main__':
    unittest.main()
