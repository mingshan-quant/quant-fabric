"""Unavailable-rule evidence and the stock it may keep follow exact inputs.

A rule whose candle history is unavailable keeps no entry signal and must
show row evidence inside its own startup window; unavailable_rule_stocks
then finds which of its pairs keep a long limit and which need isolation.
Each case changes one input.
"""
import unittest

import executor.live_net_targets as N
from producer.contract_v1 import ContractError

PAIR, OTHER = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
A, B = 'a' * 64, 'b' * 64


def unavailable(rows=5, startup=10, **changes):
    rule = dict(data_unavailable=N.UNAVAILABLE_CANDLES,
                unavailable_evidence=dict(rows=rows, startup_candle_count=startup, market_sha256='e' * 64),
                signals={PAIR: dict(entry=None, exit_long=False, exit_short=False)})
    rule.update(changes)
    return rule


class UnavailableEvidence(unittest.TestCase):
    def test_rows_inside_the_startup_window_are_accepted(self):
        for rows in (1, 10):
            with self.subTest(rows=rows):
                self.assertIsNone(N._check_unavailable_rule(unavailable(rows=rows)))

    def test_rows_outside_the_startup_window_are_refused(self):
        for rows in (0, 11):
            with self.subTest(rows=rows):
                with self.assertRaisesRegex(ContractError, 'live_net_unavailable_signal_changed'):
                    N._check_unavailable_rule(unavailable(rows=rows))

    def test_a_signal_that_is_not_silent_is_refused(self):
        for signal in (dict(entry='long', exit_long=False, exit_short=False),
                       dict(entry=None, exit_long=True, exit_short=False),
                       dict(entry=None, exit_long=False, exit_short=True),
                       dict(entry=None, exit_long=False, exit_short=False, extra=None)):
            with self.subTest(**{k: str(v) for k, v in signal.items()}):
                rule = unavailable(signals={OTHER: dict(entry=None, exit_long=False, exit_short=False), PAIR: signal})
                with self.assertRaisesRegex(ContractError, 'live_net_unavailable_signal_changed'):
                    N._check_unavailable_rule(rule)

    def test_each_evidence_change_is_refused(self):
        evidence = dict(rows=5, startup_candle_count=10, market_sha256='e' * 64)
        cases = {
            'other reason': dict(data_unavailable='SOMETHING_ELSE'),
            'no evidence': dict(unavailable_evidence=None),
            'extra field': dict(unavailable_evidence=dict(evidence, note='x')),
            'rows as a boolean': dict(unavailable_evidence=dict(evidence, rows=True)),
            'rows as text': dict(unavailable_evidence=dict(evidence, rows='5')),
            'startup as text': dict(unavailable_evidence=dict(evidence, startup_candle_count='10')),
            'short market digest': dict(unavailable_evidence=dict(evidence, market_sha256='e' * 63)),
        }
        for name, change in cases.items():
            with self.subTest(name):
                with self.assertRaisesRegex(ContractError, 'live_net_unavailable_signal_changed'):
                    N._check_unavailable_rule(unavailable(**change))


class UnavailableRuleStocks(unittest.TestCase):
    def stocks(self, contributions, unavailable):
        return N.unavailable_rule_stocks(dict(contributions=contributions, unavailable_rules=unavailable))

    def test_held_long_keeps_a_limit(self):
        self.assertEqual(self.stocks({A: {PAIR: '1'}}, {A: [PAIR]}), ({PAIR: {A}}, set(), {PAIR}))

    def test_short_or_offset_needs_isolation(self):
        self.assertEqual(self.stocks({A: {PAIR: '-1'}}, {A: [PAIR]}), ({}, {PAIR}, {PAIR}))
        self.assertEqual(self.stocks({A: {PAIR: '1'}, B: {PAIR: '-1'}}, {A: [PAIR]}), ({}, {PAIR}, {PAIR}))

    def test_nothing_held_is_only_affected(self):
        for cells in ({PAIR: '0'}, {}):
            with self.subTest(cells=cells):
                self.assertEqual(self.stocks({A: cells}, {A: [PAIR]}), ({}, set(), {PAIR}))

    def test_symbols_are_a_sorted_list_without_repeats(self):
        for symbols in ([PAIR, OTHER], [PAIR, PAIR], (OTHER, PAIR)):
            with self.subTest(symbols=symbols):
                with self.assertRaisesRegex(ContractError, 'live_net_unavailable_scope_changed'):
                    self.stocks({A: {PAIR: '1', OTHER: '1'}}, {A: symbols})
        self.assertEqual(self.stocks({A: {PAIR: '1', OTHER: '1'}}, {A: [OTHER, PAIR]})[0],
                         {PAIR: {A}, OTHER: {A}})


if __name__ == '__main__':
    unittest.main()
