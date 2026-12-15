"""Development pool realized drawdown: one pinned backtest report read into settled-close drawdown, natural exit net
and count, and the forward comparison of candidate against frozen baseline.  Reports are built here as JSON text;
no engine, venue, account, order or credential is touched."""
from decimal import Decimal
import json
import math
import re
import unittest

from executor import live_first_entry_v1 as L
from producer.contract_v1 import ContractError, sha256

START = 1_800_000_000
END = START + 86_400
PAIRS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']
FEE = Decimal('0.001')
CAPITAL = Decimal('1000')
S = 'Candidate'
BASE = 'Baseline'
BASIS = 'SIMULTANEOUS_CLOSE_MS_V1'


def at(offset):
    return (START + offset) * 1000


def trade(profit, close, *, opened=0, pair=PAIRS[0], reason='roi', **changes):
    row = {'pair': pair, 'open_timestamp': at(opened), 'close_timestamp': at(close), 'is_open': False,
           'exit_reason': reason, 'fee_open': 'D:0.001', 'fee_close': 'D:0.001', 'profit_abs': 'D:' + str(profit)}
    row.update(changes)
    return row


def encode(value):
    return re.sub(r'"D:([^"]+)"', r'\1', json.dumps(value))


def report(rows, strategy=S, total=None, **changes):
    if total is None:
        total = sum((Decimal(t['profit_abs'][2:]) for t in rows if str(t.get('profit_abs', '')).startswith('D:')),
                    Decimal(0))
    body = {'strategy_name': strategy, 'timeframe': '1h', 'timerange': f'{START - 3600}-{END}',
            'backtest_start_ts': START * 1000 - 3_600_000, 'backtest_end_ts': END * 1000 - 3_600_000,
            'pairlist': list(PAIRS), 'starting_balance': 1000, 'trades': rows, 'total_trades': len(rows),
            'profit_total_abs': 'D:' + str(total)}
    body.update(changes)
    return {'strategy': {strategy: body}}


def pinned(document):
    text = encode(document)
    return text, sha256(text.encode())


def read(document, strategy=S, *, strict=False, fee=FEE, capital=CAPITAL, pairs=PAIRS):
    text, pin = pinned(document)
    return L._realized_drawdown_report(text, pin, strategy, pairs, START, END, fee, capital, strict_exits=strict)


class Report(unittest.TestCase):
    def refused(self, reason, document, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            read(document, **kwargs)

    def test_drawdown_follows_settled_closes_in_time_order(self):
        trades = [trade(10, 400), trade(-4, 300), trade(5, 100), trade(-3, 200)]
        maximum, net, count = read(report(trades))
        self.assertEqual((maximum, net, count), (Decimal(7), Decimal(8), 4))
        for value in (maximum, net):
            self.assertIs(type(value), Decimal)

    def test_closes_at_one_instant_settle_together(self):
        trades = [trade(1, 100), trade(-5, 200), trade(5, 200, pair=PAIRS[1])]
        self.assertEqual(read(report(trades))[0], Decimal(0))
        trades = [trade(1, 100), trade(5, 200, pair=PAIRS[1]), trade(-5, 200)]
        self.assertEqual(read(report(trades))[0], Decimal(0))

    def test_settlement_instants_are_milliseconds(self):
        loss = trade(-5, 100, close_timestamp=at(100) + 7)
        together = [loss, trade(5, 100, pair=PAIRS[1], close_timestamp=at(100) + 7)]
        self.assertEqual(read(report(together))[0], Decimal(0))
        apart = [loss, trade(5, 100, pair=PAIRS[1], close_timestamp=at(100) + 8)]
        self.assertEqual(read(report(apart))[0], Decimal(5))
        apart.reverse()
        self.assertEqual(read(report(apart))[0], Decimal(5))

    def test_drawdown_counts_from_the_starting_level(self):
        self.assertEqual(read(report([trade(-2, 100), trade(1, 200)]))[0], Decimal(2))
        self.assertEqual(read(report([trade(3, 100)]))[0], Decimal(0))

    def test_window_exits_settle_but_are_not_natural(self):
        trades = [trade(4, 100), trade(-6, 200, reason='force_exit'), trade('1.5', 300, reason='force_sell'),
                  trade(-1, 400, reason='stop_loss')]
        maximum, net, count = read(report(trades))
        self.assertEqual((maximum, net, count), (Decimal(6), Decimal(3), 2))

    def test_the_report_must_carry_the_pinned_bytes(self):
        text, pin = pinned(report([trade(1, 100)]))
        with self.assertRaisesRegex(ContractError, '^live_development_pool_original_sha256$'):
            L._realized_drawdown_report(text + ' ', pin, S, PAIRS, START, END, FEE, CAPITAL)

    def test_numbers_are_read_as_exact_decimals(self):
        trades = [trade('0.1', 100), trade('0.2', 200), trade('-0.3', 300)]
        maximum, net, count = read(report(trades, total='0.0'))
        self.assertEqual((maximum, net), (Decimal('0.3'), Decimal('0.0')))

    def test_exactly_one_report_for_the_strategy(self):
        good = report([trade(1, 100)])
        self.refused('live_development_realized_drawdown_strategy', [good])
        self.refused('live_development_realized_drawdown_strategy', {'other': good['strategy']})
        self.refused('live_development_realized_drawdown_strategy', {'strategy': []})
        self.refused('live_development_realized_drawdown_strategy', {'strategy': {}})
        self.refused('live_development_realized_drawdown_strategy',
                     {'strategy': dict(good['strategy'], Other=good['strategy'][S])})
        self.refused('live_development_realized_drawdown_strategy', good, strategy='Other')

    def test_report_window_and_terms(self):
        changes = {'strategy_name': 'Other', 'timeframe': '5m', 'timerange': f'{START}-{END}',
                   'backtest_start_ts': START * 1000, 'backtest_end_ts': END * 1000,
                   'pairlist': PAIRS[:1], 'starting_balance': 999}
        for key, value in changes.items():
            with self.subTest(key=key):
                self.refused('live_development_realized_drawdown_window', report([trade(1, 100)], **{key: value}))
        for pairlist in ({'a': 1, 'b': 2}, PAIRS + [PAIRS[0]], [PAIRS[0], 'SOL/USDT:USDT'], 'BTC/USDT:USDT,ETH',
                         [PAIRS[0], PAIRS[0]]):
            with self.subTest(pairlist=pairlist):
                self.refused('live_development_realized_drawdown_window', report([trade(1, 100)], pairlist=pairlist))
        for key in changes:
            with self.subTest(missing=key):
                document = report([trade(1, 100)])
                del document['strategy'][S][key]
                self.refused('live_development_realized_drawdown_window', document)
        self.refused('live_development_realized_drawdown_window', {'strategy': {S: []}})

    def test_pair_order_and_numeric_balance_spelling_do_not_matter(self):
        self.assertEqual(read(report([trade(1, 100)], pairlist=list(reversed(PAIRS))))[2], 1)
        self.assertEqual(read(report([trade(1, 100)], starting_balance='D:1000.00'))[2], 1)

    def test_trade_list_and_its_count(self):
        for changes in ({'trades': []}, {'trades': {'0': trade(1, 100)}}, {'total_trades': 2},
                        {'total_trades': True}, {'total_trades': 'D:1.0'}, {'total_trades': None}):
            with self.subTest(changes=changes):
                self.refused('live_development_realized_drawdown_trades', report([trade(1, 100)], **changes))
        self.refused('live_development_realized_drawdown_trades', report([], total=0))
        document = report([trade(1, 100)])
        del document['strategy'][S]['trades']
        self.refused('live_development_realized_drawdown_trades', document)

    def test_each_trade_stays_closed_inside_the_window_with_the_frozen_fee(self):
        bad = [[1], trade(1, 100, open_timestamp='D:' + str(at(0)) + '.0'), trade(1, 100, open_timestamp=None),
               trade(1, 100, close_timestamp=str(at(100))), trade(1, 100, open_timestamp=at(0) - 1),
               trade(1, 86_400), trade(1, 100, opened=101), trade(1, 100, is_open=True),
               trade(1, 100, is_open=0), trade(1, 100, pair='SOL/USDT:USDT'), trade(1, 100, exit_reason=''),
               trade(1, 100, exit_reason=None), trade(1, 100, fee_open='D:0.002'),
               trade(1, 100, fee_close='D:0.0005'), trade(1, 100, fee_open=None, fee_close=None)]
        for row in bad:
            with self.subTest(row=row):
                self.refused('live_development_realized_drawdown_trade', report([trade(2, 50), row], total=3))
        for key in ('open_timestamp', 'close_timestamp', 'is_open', 'pair', 'exit_reason', 'fee_open'):
            with self.subTest(missing=key):
                row = trade(1, 100)
                del row[key]
                self.refused('live_development_realized_drawdown_trade', report([row]))

    def test_window_edges(self):
        edge = trade(1, 86_399, opened=0, close_timestamp=END * 1000 - 1)
        self.assertEqual(read(report([edge]))[2], 1)
        same = trade(1, 0, opened=0)
        self.assertEqual(read(report([same]))[2], 1)

    def test_profit_must_be_an_exact_bounded_number(self):
        for profit in ('1', None, True, 'D:1e400', 'D:1E+18', 'D:0.0000000000000000001'):
            with self.subTest(profit=profit):
                row = trade(0, 100)
                row['profit_abs'] = profit
                self.refused('live_development_realized_drawdown_profit', report([row], total=0))
        row = trade(0, 100)
        del row['profit_abs']
        self.refused('live_development_realized_drawdown_profit', report([row], total=0))

    def test_report_total_within_one_sdk_unit_per_trade(self):
        trades = [trade(1, 100), trade(2, 200)]
        self.assertEqual(read(report(trades, total='3.00000002'))[1], Decimal(3))
        self.assertEqual(read(report(trades, total='2.99999998'))[1], Decimal(3))
        for total in ('3.00000003', '2.99999997'):
            with self.subTest(total=total):
                self.refused('live_development_realized_drawdown_report_total', report(trades, total=total))
        for total in ('3', None, 'D:3.0e18'):
            with self.subTest(total=total):
                self.refused('live_development_realized_drawdown_profit',
                             report(trades, profit_total_abs=total))
        document = report(trades)
        del document['strategy'][S]['profit_total_abs']
        self.refused('live_development_realized_drawdown_profit', document)

    def test_strict_exits_only_take_known_reasons(self):
        for reason in L._RULE_EXIT_REASONS + L._WINDOW_EXIT_REASONS:
            with self.subTest(reason=reason):
                self.assertEqual(read(report([trade(1, 100, reason=reason)]), strict=True)[0], Decimal(0))
        odd = report([trade(1, 100, reason='liquidation')])
        self.assertEqual(read(odd)[2], 1)
        self.refused('live_development_rule_exit_unclassified', odd, strict=True)

    def test_strict_exits_count_one_position_once(self):
        twice = report([trade(1, 100, opened=10), trade(1, 200, opened=10)])
        self.assertEqual(read(twice)[2], 2)
        self.refused('live_development_rule_exit_duplicate', twice, strict=True)
        apart = report([trade(1, 100, opened=10), trade(1, 200, opened=10, pair=PAIRS[1]), trade(1, 300, opened=11)])
        self.assertEqual(read(apart, strict=True)[2], 3)


def forward_inputs(candidate, baseline, **frozen):
    raw_c, pin_c = pinned(candidate)
    raw_b, pin_b = pinned(baseline)
    freeze = {L._REALIZED_DRAWDOWN_FIELD: dict({'basis': BASIS, 'baseline_strategy': BASE,
                                                'baseline_report_sha256': pin_b,
                                                'candidate_report_sha256': pin_c}, **frozen)}
    diagnostics = {'strategy': S, 'realized_drawdown_originals': {'baseline_report': raw_b,
                                                                  'candidate_report': raw_c}}
    packet = {'source_fee_per_side': 0.0005, 'capital': 1000}
    return freeze, diagnostics, packet


class Forward(unittest.TestCase):
    def setUp(self):
        self.candidate = report([trade(5, 100, opened=1), trade(-2, 200, opened=2),
                                 trade(1, 300, opened=3, reason='force_exit')])
        self.baseline = report([trade(1, 100), trade(-3, 200)], strategy=BASE)

    def run_forward(self, freeze=None, diagnostics=None, packet=None):
        f, d, p = forward_inputs(self.candidate, self.baseline)
        return L._forward_realized_drawdown(f if freeze is None else freeze, d if diagnostics is None else diagnostics,
                                            p if packet is None else packet, PAIRS, START, END)

    def refused(self, reason, **kwargs):
        with self.assertRaisesRegex(ContractError, '^' + reason + '$'):
            self.run_forward(**kwargs)

    def test_candidate_drawdown_is_reported_beside_the_baseline(self):
        result, net, count = self.run_forward()
        self.assertEqual(result, {'basis': BASIS, 'baseline_usdt': '3', 'candidate_usdt': '2'})
        self.assertEqual((net, count), (Decimal(3), 2))

    def test_basis_is_the_frozen_formal_value_and_is_passed_through(self):
        self.assertEqual(L._REALIZED_DRAWDOWN_BASIS, BASIS)
        self.assertEqual(self.run_forward()[0]['basis'], BASIS)
        f, d, p = forward_inputs(self.candidate, self.baseline, basis='OTHER_FROZEN_BASIS')
        self.assertEqual(L._forward_realized_drawdown(f, d, p, PAIRS, START, END)[0]['basis'], 'OTHER_FROZEN_BASIS')

    def test_equal_drawdown_is_not_a_regression(self):
        self.candidate = report([trade(1, 100), trade(-3, 200)])
        self.assertEqual(self.run_forward()[0]['candidate_usdt'], '3')

    def test_larger_candidate_drawdown_is_a_regression(self):
        self.candidate = report([trade(1, 100), trade('-3.00000001', 200)])
        self.refused('live_development_realized_drawdown_regression')

    def test_candidate_needs_a_natural_exit(self):
        self.candidate = report([trade(1, 100, reason='force_exit')])
        self.refused('live_development_realized_drawdown_natural_exits')

    def test_decimal_results_are_written_plainly(self):
        self.candidate = report([trade('0.5', 100), trade('-0.00000001', 200)])
        self.baseline = report([trade('-1E-7', 100)], strategy=BASE)
        self.assertEqual(self.run_forward()[0], {'basis': BASIS, 'baseline_usdt': '0.0000001',
                                                 'candidate_usdt': '0.00000001'})

    def test_each_report_is_read_against_its_own_pin_and_strategy(self):
        f, d, p = forward_inputs(self.candidate, self.baseline)
        swapped = dict(d, realized_drawdown_originals={
            'baseline_report': d['realized_drawdown_originals']['candidate_report'],
            'candidate_report': d['realized_drawdown_originals']['baseline_report']})
        self.refused('live_development_pool_original_sha256', freeze=f, diagnostics=swapped)
        f2, d2, p2 = forward_inputs(self.candidate, report(self.baseline['strategy'][BASE]['trades'], strategy=S))
        self.refused('live_development_realized_drawdown_strategy', freeze=f2, diagnostics=d2)

    def test_both_originals_and_a_distinct_baseline_are_needed(self):
        f, d, p = forward_inputs(self.candidate, self.baseline)
        originals = d['realized_drawdown_originals']
        for value in ([], {'baseline_report': originals['baseline_report']},
                      dict(originals, extra=originals['baseline_report'])):
            with self.subTest(originals=value):
                self.refused('live_development_realized_drawdown_originals',
                             freeze=f, diagnostics=dict(d, realized_drawdown_originals=value))
        same = {L._REALIZED_DRAWDOWN_FIELD: dict(f[L._REALIZED_DRAWDOWN_FIELD], baseline_strategy=S)}
        self.refused('live_development_realized_drawdown_originals', freeze=same, diagnostics=d)

    def test_fee_and_capital_terms(self):
        f, d, p = forward_inputs(self.candidate, self.baseline)
        bad = [{'source_fee_per_side': True}, {'source_fee_per_side': '0.0005'}, {'source_fee_per_side': -0.0001},
               {'source_fee_per_side': math.inf}, {'source_fee_per_side': math.nan}, {'capital': 0},
               {'capital': -1}, {'capital': math.inf}, {'capital': math.nan}, {'capital': '1000'},
               {'capital': False}, {'capital': None}]
        for changes in bad:
            with self.subTest(changes=changes):
                self.refused('live_development_realized_drawdown_terms', freeze=f, diagnostics=d,
                             packet=dict(p, **changes))
        for packet in ({}, {'capital': 1000}, {'source_fee_per_side': 0.0005}):
            with self.subTest(packet=packet):
                self.refused('live_development_realized_drawdown_terms', freeze=f, diagnostics=d, packet=packet)

    def test_fee_is_both_sides_of_the_shortest_decimal_spelling(self):
        fee = 0.1 + 0.2
        rows = lambda strategy: report([trade(1, 100, fee_open='D:0.60000000000000008',
                                              fee_close='D:0.60000000000000008')], strategy=strategy)
        self.candidate, self.baseline = rows(S), rows(BASE)
        f, d, p = forward_inputs(self.candidate, self.baseline)
        result = L._forward_realized_drawdown(f, d, dict(p, source_fee_per_side=fee, capital=1000.0),
                                              PAIRS, START, END)
        self.assertEqual(result[0]['candidate_usdt'], '0')
        rows2 = lambda strategy: report([trade(1, 100, fee_open='D:0', fee_close='D:0')], strategy=strategy)
        f, d, p = forward_inputs(rows2(S), rows2(BASE))
        self.assertEqual(L._forward_realized_drawdown(f, d, dict(p, source_fee_per_side=0), PAIRS, START, END)[2], 1)

    def test_capital_keeps_its_fraction(self):
        rows = lambda strategy: report([trade(1, 100)], strategy=strategy, starting_balance='D:1000.5')
        f, d, p = forward_inputs(rows(S), rows(BASE))
        self.assertEqual(L._forward_realized_drawdown(f, d, dict(p, capital=1000.5), PAIRS, START, END)[2], 1)
        with self.assertRaisesRegex(ContractError, '^live_development_realized_drawdown_window$'):
            L._forward_realized_drawdown(f, d, dict(p, capital=1000), PAIRS, START, END)

    def test_rule_exit_floor_makes_candidate_exits_strict(self):
        self.candidate = report([trade(1, 100, reason='liquidation'), trade(1, 200)])
        self.baseline = report([trade(1, 100, reason='liquidation')], strategy=BASE)
        self.assertEqual(self.run_forward()[2], 2)
        f, d, p = forward_inputs(self.candidate, self.baseline)
        f[L._RULE_EXIT_FLOOR_FIELD] = 1
        with self.assertRaisesRegex(ContractError, '^live_development_rule_exit_unclassified$'):
            L._forward_realized_drawdown(f, d, p, PAIRS, START, END)

    def test_baseline_is_never_strict(self):
        self.baseline = report([trade(1, 100, reason='liquidation', opened=5), trade(-5, 200, opened=5)],
                               strategy=BASE)
        f, d, p = forward_inputs(self.candidate, self.baseline)
        f[L._RULE_EXIT_FLOOR_FIELD] = 2
        self.assertEqual(L._forward_realized_drawdown(f, d, p, PAIRS, START, END)[2], 2)

    def test_rule_exit_floor_counts_natural_exits(self):
        f, d, p = forward_inputs(self.candidate, self.baseline)
        f[L._RULE_EXIT_FLOOR_FIELD] = 2
        self.assertEqual(L._forward_realized_drawdown(f, d, p, PAIRS, START, END)[2], 2)
        f[L._RULE_EXIT_FLOOR_FIELD] = 3
        with self.assertRaisesRegex(ContractError, '^live_development_rule_exits_below_floor$'):
            L._forward_realized_drawdown(f, d, p, PAIRS, START, END)


if __name__ == '__main__':
    unittest.main()
