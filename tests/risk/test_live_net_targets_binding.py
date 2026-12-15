"""Binding tests for edges in executor/live_net_targets.py.

Each case pins one comparison the existing suite leaves open: the
unavailable-candle evidence bounds, the unavailable-rule scope list and the
split between capped longs and unsupported shorts, the protective-close
reset selection, and the frozen validation weights.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / 'executor').is_dir())
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from executor import live_net_targets as N  # noqa: E402
from executor.account_gate_v1 import stamp  # noqa: E402
from producer.contract_v1 import ContractError  # noqa: E402

T0 = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
A, B = 'a' * 64, 'b' * 64
ETH, BTC = 'ETH/USDT:USDT', 'BTC/USDT:USDT'


def code(call):
    try:
        call()
    except ContractError as error:
        return str(error)
    return None


def unavailable(rows=10, startup=20, **over):
    rule = {'data_unavailable': N.UNAVAILABLE_CANDLES,
            'unavailable_evidence': {'rows': rows, 'startup_candle_count': startup, 'market_sha256': 'c' * 64},
            'signals': {ETH: {'entry': None, 'exit_long': False, 'exit_short': False}}}
    rule.update(over)
    return rule


class UnavailableEvidence(unittest.TestCase):
    def test_rows_must_be_positive_and_at_most_the_startup_count(self):
        changed = 'live_net_unavailable_signal_changed'
        for rows, startup, expected in ((1, 20, None), (20, 20, None), (0, 20, changed), (21, 20, changed), (-1, 20, changed)):
            with self.subTest(rows=rows, startup=startup):
                self.assertEqual(code(lambda: N._check_unavailable_rule(unavailable(rows, startup))), expected)

    def test_other_evidence_conditions(self):
        changed = 'live_net_unavailable_signal_changed'
        cases = {
            'other reason': unavailable(data_unavailable='OTHER'),
            'extra field': unavailable(unavailable_evidence={'rows': 1, 'startup_candle_count': 2, 'market_sha256': 'c' * 64, 'x': 1}),
            'rows as text': unavailable(unavailable_evidence={'rows': '1', 'startup_candle_count': 2, 'market_sha256': 'c' * 64}),
            'bad digest': unavailable(unavailable_evidence={'rows': 1, 'startup_candle_count': 2, 'market_sha256': 'C' * 64}),
            'a signal moved': unavailable(signals={ETH: {'entry': 'long', 'exit_long': False, 'exit_short': False}}),
        }
        for name, rule in cases.items():
            with self.subTest(name):
                self.assertEqual(code(lambda: N._check_unavailable_rule(rule)), changed)


class UnavailableStocks(unittest.TestCase):
    def test_retained_long_is_capped_short_or_offset_is_unsupported_flat_is_neither(self):
        targets = {'contributions': {A: {ETH: '2', BTC: '-1', 'SOL/USDT:USDT': '0'},
                                     B: {'XRP/USDT:USDT': '-3', 'ADA/USDT:USDT': '1'}},
                   'unavailable_rules': {A: sorted([ETH, BTC, 'SOL/USDT:USDT', 'XRP/USDT:USDT']), B: ['ADA/USDT:USDT']}}
        limits, unsupported, affected = N.unavailable_rule_stocks(targets)
        self.assertEqual(limits, {ETH: {A}, 'ADA/USDT:USDT': {B}})
        self.assertEqual(unsupported, {BTC, 'XRP/USDT:USDT'})
        self.assertEqual(affected, {ETH, BTC, 'SOL/USDT:USDT', 'XRP/USDT:USDT', 'ADA/USDT:USDT'})

    def test_scope_list_must_be_sorted_unique_and_owned(self):
        changed = 'live_net_unavailable_scope_changed'
        base = {A: {ETH: '1', BTC: '1'}}
        for name, scope in (('unsorted', {A: [ETH, BTC]}), ('duplicate', {A: [BTC, BTC]}),
                            ('not a list', {A: (BTC,)}), ('unknown package', {B: [ETH]})):
            with self.subTest(name):
                self.assertEqual(code(lambda: N.unavailable_rule_stocks({'contributions': base, 'unavailable_rules': scope})), changed)
        self.assertEqual(code(lambda: N.unavailable_rule_stocks({'contributions': base, 'unavailable_rules': []})), changed)
        self.assertIsNone(code(lambda: N.unavailable_rule_stocks({'contributions': base, 'unavailable_rules': {A: [BTC, ETH]}})))


def closed(id_, *, reason='stop_loss', close=T0 + timedelta(hours=1), is_open=False, pair=ETH):
    return {'id': id_, 'pair': pair, 'is_open': is_open, 'exit_reason': reason, 'close_date': close.isoformat()}


class ProtectionResets(unittest.TestCase):
    previous = {'contributions': {A: {ETH: '1'}}, 'entry_boundaries': {A: {ETH: stamp(T0)}}}
    boundary = T0 + timedelta(hours=2)

    def resets(self, trades, previous=None):
        return N.validation_resets_after_protection(previous or self.previous, {'trades': trades}, {ETH}, self.boundary)

    def test_protective_close_after_every_entry_resets(self):
        self.assertEqual(self.resets([closed(7)]), {ETH: {'trade_id': 7, 'closed_at': stamp(T0 + timedelta(hours=1))}})

    def test_open_rule_closed_or_unexplained_latest_trade_does_not_reset(self):
        for name, trade in (('open with a stop reason', closed(7, is_open=True)),
                            ('rule exit', closed(7, reason='exit_signal')),
                            ('signed retirement', closed(7, reason='qf_signed_retirement')),
                            ('no reason', closed(7, reason=None))):
            with self.subTest(name):
                self.assertEqual(self.resets([trade]), {})

    def test_latest_trade_decides(self):
        self.assertEqual(self.resets([closed(8, reason='exit_signal'), closed(7)]), {})
        self.assertEqual(list(self.resets([closed(7, reason='exit_signal'), closed(8)])[ETH].values())[0], 8)

    def test_symbol_without_contributions_does_not_reset(self):
        previous = {'contributions': {A: {BTC: '1'}}, 'entry_boundaries': {A: {BTC: stamp(T0)}}}
        self.assertEqual(self.resets([closed(7)], previous), {})

    def test_close_must_precede_the_boundary_and_follow_the_entries(self):
        self.assertEqual(self.resets([closed(7, close=self.boundary)]), {})
        late_entry = {'contributions': {A: {ETH: '1'}}, 'entry_boundaries': {A: {ETH: stamp(T0 + timedelta(hours=1, seconds=1))}}}
        self.assertEqual(self.resets([closed(7)], late_entry), {})
        same_time = {'contributions': {A: {ETH: '1'}}, 'entry_boundaries': {A: {ETH: stamp(T0 + timedelta(hours=1))}}}
        self.assertEqual(set(self.resets([closed(7)], same_time)), {ETH})


class ValidationWeights(unittest.TestCase):
    members = [{'package_sha256': A, 'pairs': [ETH], 'minimum_validation_authority': {}},
               {'package_sha256': B, 'pairs': [ETH], 'minimum_validation_authority': {}}]

    def test_frozen_shares_must_match_the_members(self):
        shares = N.validation_weights(self.members)
        self.assertEqual(shares, {ETH: {A: [1, 2], B: [1, 2]}})
        decision = {'rules': []}
        good = {'rules': self.members, 'validation_weights': {'method': N.EQUAL_VALIDATION_ENVELOPE, 'shares': shares}}
        self.assertEqual(N._validation_sizes(good, decision, {}, set()), {})
        for name, weights in (('other shares', {'method': N.EQUAL_VALIDATION_ENVELOPE, 'shares': {ETH: {A: [1, 1]}}}),
                              ('unknown method', {'method': 'OTHER', 'shares': shares}),
                              ('extra key', {'method': N.EQUAL_VALIDATION_ENVELOPE, 'shares': shares, 'x': 1})):
            with self.subTest(name):
                revision = {'rules': self.members, 'validation_weights': weights}
                self.assertEqual(code(lambda: N._validation_sizes(revision, decision, {}, set())),
                                 'live_net_validation_weights_changed')


    def test_only_entry_members_that_are_not_exit_only_carries_get_a_share(self):
        members = [{'package_sha256': A, 'pairs': [ETH], 'minimum_validation_authority': {}, 'exit_only_carry': False},
                   {'package_sha256': B, 'pairs': [ETH], 'minimum_validation_authority': {}, 'exit_only_carry': True},
                   {'package_sha256': 'c' * 64, 'pairs': [ETH], 'minimum_validation_authority': None}]
        self.assertEqual(N.validation_weights(members), {ETH: {A: [1, 1]}})

    def revision(self, method=N.EQUAL_VALIDATION_ENVELOPE):
        return {'rules': self.members,
                'validation_weights': {'method': method, 'shares': N.validation_weights(self.members)}}

    @staticmethod
    def decision(a, b):
        return {'rules': [{'package_sha256': A, 'signals': {ETH: {'entry': a}}},
                          {'package_sha256': B, 'signals': {ETH: {'entry': b}}}]}

    def test_vote_sides_count_longs_against_shorts(self):
        for a, b, sides in (('long', 'long', {ETH: 'buy'}), ('short', 'short', {ETH: 'sell'}),
                            ('long', None, {ETH: 'buy'}), (None, 'short', {ETH: 'sell'}),
                            ('long', 'short', {}), (None, None, {})):
            with self.subTest(a=a, b=b):
                self.assertEqual(N.validation_vote_sides(self.revision(), self.decision(a, b)), sides)
        stranger = {'rules': [{'package_sha256': 'c' * 64, 'signals': {ETH: {'entry': 'long'}}}]}
        self.assertEqual(N.validation_vote_sides(self.revision(), stranger), {})

    def test_envelopes_must_be_a_dict_keyed_by_exactly_the_voting_pairs(self):
        decision = self.decision('long', None)
        for name, envelopes in (('missing pair', {}), ('extra pair', {ETH: '1', BTC: '1'}),
                                ('not a dict', [(ETH, '1')])):
            with self.subTest(name):
                self.assertEqual(code(lambda: N._validation_sizes(self.revision(), decision, envelopes, set())),
                                 'live_net_validation_envelopes_required')
        self.assertEqual(N._validation_sizes(self.revision(), decision, {ETH: '1'}, set()),
                         {A: {ETH: '0.5'}})

    def test_equal_split_versus_net_split_for_an_idle_pair(self):
        both = self.decision('long', 'long')
        self.assertEqual(N._validation_sizes(self.revision(), both, {ETH: '3'}, set()),
                         {A: {ETH: '1.5'}, B: {ETH: '1.5'}})
        one = self.decision('long', None)
        net = self.revision(N.NET_VALIDATION_ENVELOPE)
        self.assertEqual(N._validation_sizes(net, one, {ETH: '3'}, {ETH}), {A: {ETH: '3'}})
        self.assertEqual(N._validation_sizes(net, one, {ETH: '3'}, set()), {A: {ETH: '1.5'}})
        self.assertEqual(N._validation_sizes(self.revision(), one, {ETH: '3'}, {ETH}), {A: {ETH: '1.5'}})


    def test_envelope_quantity_bounds(self):
        net, one = self.revision(N.NET_VALIDATION_ENVELOPE), self.decision('long', None)
        for envelope, size in (('1E-18', '0.000000000000000001'), ('1E+12', '1000000000000'),
                               ('123456789012345678', '123456789012345678')):
            with self.subTest(envelope):
                self.assertEqual(N._validation_sizes(net, one, {ETH: envelope}, {ETH}), {A: {ETH: size}})
        for envelope in ('0', '-1', '1E-19', '1E+13', '1234567890123456789'):
            with self.subTest(envelope):
                self.assertEqual(code(lambda: N._validation_sizes(net, one, {ETH: envelope}, {ETH})),
                                 'live_net_validation_envelope_quantity')


    def test_a_repeating_share_keeps_at_most_twelve_extra_decimals_and_27_digits_remainder_first(self):
        C = 'c' * 64
        members = self.members + [{'package_sha256': C, 'pairs': [ETH], 'minimum_validation_authority': {}}]
        revision = {'rules': members, 'validation_weights': {'method': N.EQUAL_VALIDATION_ENVELOPE,
                                                             'shares': N.validation_weights(members)}}
        decision = {'rules': [{'package_sha256': p, 'signals': {ETH: {'entry': 'long'}}} for p in (A, B, C)]}
        self.assertEqual(N._validation_sizes(revision, decision, {ETH: '1'}, set()),
                         {A: {ETH: '0.333333333334'}, B: {ETH: '0.333333333333'}, C: {ETH: '0.333333333333'}})
        self.assertEqual(N._validation_sizes(revision, decision, {ETH: '100000000000000000'}, set()),
                         {A: {ETH: '33333333333333333.333333334'}, B: {ETH: '33333333333333333.333333333'},
                          C: {ETH: '33333333333333333.333333333'}})


if __name__ == '__main__':
    unittest.main()
