"""Validation envelope sizes and protection resets follow their exact inputs.

_validation_sizes splits each selected symbol's validation envelope among the
revision's weighted packages; it refuses changed weights, a changed envelope
set and an envelope quantity outside its exact decimal range.
validation_resets_after_protection keeps a symbol's latest protective close
only when every held entry came before it.  Each case changes one input.
"""
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import executor.live_net_targets as N
from executor.account_gate_v1 import stamp
from producer.contract_v1 import ContractError

PAIR, OTHER = 'ETH/USDT:USDT', 'BTC/USDT:USDT'
A, B, C = 'a' * 64, 'b' * 64, 'c' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)


def at(minutes):
    return stamp(NOW + timedelta(minutes=minutes))


def member(package, **changes):
    body = dict(package_sha256=package, pairs=[PAIR], minimum_validation_authority='1')
    body.update(changes)
    return body


def revision(members, method=N.EQUAL_VALIDATION_ENVELOPE, shares=None):
    return dict(rules=members, validation_weights=dict(
        method=method, shares=N.validation_weights(members) if shares is None else shares))


def decision(entries):
    return dict(rules=[dict(package_sha256=package, signals={PAIR: dict(entry=entry)})
                       for package, entry in entries])


class ValidationSizes(unittest.TestCase):
    def sizes(self, envelope, packages=(A,), entries=None, *, method=N.EQUAL_VALIDATION_ENVELOPE, idle=()):
        members = [member(package) for package in packages]
        entries = [(package, 'long') for package in packages] if entries is None else entries
        return N._validation_sizes(revision(members, method), decision(entries), {PAIR: envelope}, set(idle))

    def test_one_package_takes_the_whole_envelope(self):
        self.assertEqual(self.sizes('0.5'), {A: {PAIR: '0.5'}})

    def test_three_packages_split_one_unit_exactly(self):
        sizes = self.sizes('1', (A, B, C))
        self.assertEqual(sizes, {A: {PAIR: '0.333333333334'}, B: {PAIR: '0.333333333333'},
                                 C: {PAIR: '0.333333333333'}})
        self.assertEqual(sum(Decimal(cells[PAIR]) for cells in sizes.values()), 1)

    def test_netted_idle_symbol_gives_the_excess_side_the_remainder(self):
        sizes = self.sizes('3', (A, B, C), [(A, 'long'), (B, 'long'), (C, 'short')],
                           method=N.NET_VALIDATION_ENVELOPE, idle=(PAIR,))
        self.assertEqual(sizes, {A: {PAIR: '2'}, B: {PAIR: '2'}, C: {PAIR: '1'}})

    def test_netted_remainder_keeps_the_net_size_exact(self):
        # Two longs against one short net to one unit; the long side's odd
        # subunit goes to its first package so the net stays exactly 1.
        sizes = self.sizes('1', (A, B, C), [(A, 'long'), (B, 'long'), (C, 'short')],
                           method=N.NET_VALIDATION_ENVELOPE, idle=(PAIR,))
        self.assertEqual(sizes, {A: {PAIR: '0.666666666667'}, B: {PAIR: '0.666666666666'},
                                 C: {PAIR: '0.333333333333'}})
        net = Decimal(sizes[A][PAIR]) + Decimal(sizes[B][PAIR]) - Decimal(sizes[C][PAIR])
        self.assertEqual(net, 1)

    def test_envelope_quantity_must_be_positive(self):
        for quantity in ('0', '-1'):
            with self.subTest(quantity=quantity):
                with self.assertRaisesRegex(ContractError, 'live_net_validation_envelope_quantity'):
                    self.sizes(quantity)

    def test_envelope_quantity_decimal_range(self):
        accepted = {'1E-18': '0.' + '0' * 17 + '1', '1E+12': '1000000000000', '1' * 18: '1' * 18}
        for quantity, size in accepted.items():
            with self.subTest(accepted=quantity):
                self.assertEqual(self.sizes(quantity), {A: {PAIR: size}})
        for quantity in ('1E-19', '1E+13', '1' * 19):
            with self.subTest(refused=quantity):
                with self.assertRaisesRegex(ContractError, 'live_net_validation_envelope_quantity'):
                    self.sizes(quantity)

    def test_changed_weights_or_unknown_method_are_refused(self):
        members = [member(A), member(B)]
        changes = {
            'shares': revision(members, shares={PAIR: {A: [1, 1]}}),
            'method': revision(members, method='OTHER_ENVELOPE'),
        }
        for name, body in changes.items():
            with self.subTest(change=name):
                with self.assertRaisesRegex(ContractError, 'live_net_validation_weights_changed'):
                    N._validation_sizes(body, decision([(A, 'long')]), {PAIR: '1'}, set())

    def test_envelopes_name_exactly_the_selected_symbols(self):
        body, signals = revision([member(A)]), decision([(A, 'long')])
        for envelopes in ({}, {PAIR: '1', OTHER: '1'}, [PAIR]):
            with self.subTest(envelopes=envelopes):
                with self.assertRaisesRegex(ContractError, 'live_net_validation_envelopes_required'):
                    N._validation_sizes(body, signals, envelopes, set())


class ProtectionResets(unittest.TestCase):
    def setUp(self):
        self.previous = dict(contributions={A: {PAIR: '1'}}, entry_boundaries={A: {PAIR: at(-120)}})

    def resets(self, *trades, boundary=NOW):
        return N.validation_resets_after_protection(self.previous, dict(trades=list(trades)), {PAIR}, boundary)

    def trade(self, **changes):
        body = dict(id=5, pair=PAIR, is_open=False, exit_reason='stop_loss', close_date=at(-30))
        body.update(changes)
        return body

    def test_protective_close_after_every_entry_is_kept(self):
        self.assertEqual(self.resets(self.trade()), {PAIR: dict(trade_id=5, closed_at=at(-30))})

    def test_close_exactly_at_the_last_entry_counts_as_after_it(self):
        self.assertEqual(self.resets(self.trade(close_date=at(-120)))[PAIR]['closed_at'], at(-120))
        self.assertEqual(self.resets(self.trade(close_date=at(-121))), {})

    def test_open_rule_closed_or_unexplained_trades_are_not_protective(self):
        for change in (dict(is_open=True), dict(exit_reason='exit_signal'),
                       dict(exit_reason='qf_signed_retirement'), dict(exit_reason=None), dict(exit_reason='')):
            with self.subTest(change=change):
                self.assertEqual(self.resets(self.trade(**change)), {})

    def test_only_the_latest_trade_on_the_pair_counts(self):
        older = self.trade(id=4, close_date=at(-40))
        self.assertEqual(self.resets(older, self.trade(id=6, is_open=True)), {})
        self.assertEqual(self.resets(self.trade(id=6), older)[PAIR]['trade_id'], 6)

    def test_symbol_without_held_entries_or_with_an_unknown_entry_time_is_not_reset(self):
        self.previous['entry_boundaries'] = {A: {}}
        self.assertEqual(self.resets(self.trade()), {})
        self.previous = dict(contributions={}, entry_boundaries={})
        self.assertEqual(self.resets(self.trade()), {})

    def test_close_on_or_after_the_boundary_is_not_reset(self):
        self.assertEqual(self.resets(self.trade(close_date=at(-30)), boundary=NOW - timedelta(minutes=30)), {})


if __name__ == '__main__':
    unittest.main()
