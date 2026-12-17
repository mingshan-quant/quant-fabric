"""A rule decision clears a symbol's validation history only on a bound basis.

apply_rule_decision accepts protection resets (a protective close after the
last entry) and expired-quote resets (an initial order quote that ran out)
only when each one is backed by the previous targets, refuses idle-symbol
inputs for a revision without the net validation envelope, and binds the
decision's rule order, validity and sizes to the revision's active members.
Each case breaks one of those inputs while every other input stays valid.
"""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import executor.live_net_targets as N
from executor.account_gate_v1 import digest, stamp
from producer.contract_v1 import ContractError

PAIR = 'ETH/USDT:USDT'
A, B = 'a' * 64, 'b' * 64
RUN, WRITER = 'live-' + '0' * 32, 'c' * 64
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
BOUNDARY = NOW - timedelta(minutes=5)


def at(minutes):
    return stamp(NOW + timedelta(minutes=minutes))


def member(package):
    return dict(package_sha256=package, strategy_sha256='1' * 64, params_sha256='2' * 64,
                config_fragment_sha256='3' * 64, pairs=[PAIR], source_at=at(-1440), expires_at=at(1440))


def rule(package):
    return dict(package_sha256=package, source_sha256='1' * 64, params_sha256='2' * 64, config_sha256='3' * 64,
                signals={PAIR: dict(entry=None, exit_long=False, exit_short=False)})


class RuleDecisionCase(unittest.TestCase):
    envelope = True

    def setUp(self):
        self.revision = dict(schema_version=1, writer_run_id=RUN, writer_package_sha256=WRITER, revision=2,
                             staged_at=at(-60), rules=[member(A), member(B)])
        if self.envelope:
            self.revision['validation_weights'] = dict(method=N.NET_VALIDATION_ENVELOPE)
        self.rules = [rule(A), rule(B)]
        self.valid_until = at(55)
        self.boundary = stamp(BOUNDARY)
        previous = dict(schema_version=1, run_id=RUN, writer_package_sha256=WRITER, revision=1,
                        revision_sha256='4' * 64, boundary=at(-60), decision_sha256='5' * 64,
                        contributions={A: {PAIR: '1'}}, entry_boundaries={A: {PAIR: at(-120)}},
                        targets={PAIR: '1'}, initial_order_quotes={PAIR: dict(valid_until=at(-10))})
        self.previous = dict(previous, targets_sha256=digest(previous))

    def decision(self):
        body = dict(schema_version=1, run_id=RUN, writer_package_sha256=WRITER, revision=self.revision['revision'],
                    revision_sha256=digest(self.revision), boundary=stamp(BOUNDARY),
                    valid_until=self.valid_until, rules=self.rules)
        body['boundary'] = self.boundary
        return dict(body, decision_sha256=digest(body))

    def apply(self, sizes=None, **kwargs):
        with patch.object(N, '_validation_sizes', return_value={}):
            return self.apply_unpatched(sizes, **kwargs)

    def apply_unpatched(self, sizes=None, **kwargs):
        return N.apply_rule_decision(self.revision, self.decision(), sizes, kwargs.pop('previous', self.previous),
                                     now=NOW, **kwargs)

    def envelope_inputs(self, **changes):
        inputs = dict(validation_envelopes={PAIR: {}}, validation_basis_sha256='e' * 64,
                      idle_validation_pairs=[PAIR], initial_order_quotes={})
        inputs.update(changes)
        return inputs

    def assertRefused(self, code, *args, **kwargs):
        with self.assertRaisesRegex(ContractError, code):
            self.apply(*args, **kwargs)


class ProtectionResetBasis(RuleDecisionCase):
    def reset(self, **changes):
        item = dict(trade_id=5, closed_at=at(-30))
        item.update(changes)
        return self.envelope_inputs(protection_resets={PAIR: item})

    def test_reset_after_the_last_entry_clears_the_symbol(self):
        body = self.apply(**self.reset())
        self.assertEqual(body['protection_resets'], {PAIR: dict(trade_id=5, closed_at=at(-30))})
        self.assertEqual(body['contributions'], {A: {}, B: {}})
        self.assertEqual(self.apply(**self.reset(trade_id=1))['protection_resets'][PAIR]['trade_id'], 1)
        self.assertIn(PAIR, self.apply(**self.reset(closed_at=stamp(BOUNDARY - timedelta(seconds=1))))
                      ['protection_resets'])

    def test_reset_is_still_sized_against_the_revision_weights(self):
        # The fixture's revision names the net method but freezes no shares,
        # so the real sizing step must refuse the reset this case otherwise accepts.
        with self.assertRaisesRegex(ContractError, 'live_net_validation_weights_changed'):
            self.apply_unpatched(**self.reset())

    def test_reset_needs_previous_targets(self):
        self.assertRefused('live_net_validation_protection_basis', previous=None, **self.reset())

    def test_reset_item_has_exactly_its_two_fields(self):
        item = dict(trade_id=5, closed_at=at(-30), note='x')
        self.assertRefused('live_net_validation_protection_basis',
                           **self.envelope_inputs(protection_resets={PAIR: item}))

    def test_reset_trade_id_is_a_positive_int(self):
        for trade_id in (0, -1, '5', True):
            with self.subTest(trade_id=trade_id):
                self.assertRefused('live_net_validation_protection_basis', **self.reset(trade_id=trade_id))

    def test_reset_close_is_before_the_boundary(self):
        for closed in (stamp(BOUNDARY), at(-1)):
            with self.subTest(closed=closed):
                self.assertRefused('live_net_validation_protection_basis', **self.reset(closed_at=closed))

    def test_reset_close_is_after_every_held_entry(self):
        self.assertRefused('live_net_validation_protection_basis', **self.reset(closed_at=at(-121)))


class ExpiredQuoteResetBasis(RuleDecisionCase):
    def quote_reset(self, **kwargs):
        return self.apply(**self.envelope_inputs(expired_quote_resets=[PAIR]), **kwargs)

    def test_quote_that_ran_out_by_the_boundary_is_cleared(self):
        self.assertEqual(self.quote_reset()['expired_quote_resets'], [PAIR])

    def test_quote_reset_is_still_sized_against_the_revision_weights(self):
        with self.assertRaisesRegex(ContractError, 'live_net_validation_weights_changed'):
            self.apply_unpatched(**self.envelope_inputs(expired_quote_resets=[PAIR]))

    def test_quote_ending_exactly_at_the_boundary_has_run_out(self):
        self.previous = self.rebound(valid_until=stamp(BOUNDARY))
        self.assertEqual(self.quote_reset()['expired_quote_resets'], [PAIR])

    def test_quote_still_valid_at_the_boundary_is_refused(self):
        self.previous = self.rebound(valid_until=stamp(BOUNDARY + timedelta(seconds=1)))
        with self.assertRaisesRegex(ContractError, 'live_net_validation_quote_reset_basis'):
            self.quote_reset()

    def test_symbol_without_a_previous_quote_is_refused(self):
        previous = {k: v for k, v in self.previous.items() if k != 'targets_sha256'}
        previous['initial_order_quotes'] = {}
        self.previous = dict(previous, targets_sha256=digest(previous))
        with self.assertRaisesRegex(ContractError, 'live_net_validation_quote_reset_basis'):
            self.quote_reset()
        with self.assertRaisesRegex(ContractError, 'live_net_validation_quote_reset_basis'):
            self.quote_reset(previous=None)

    def test_same_decision_again_returns_its_targets_without_a_new_quote_basis(self):
        # The earlier result holds no initial quotes of its own; replaying it must not ask for one.
        first = self.quote_reset()
        self.assertEqual(self.quote_reset(previous=first), first)

    def rebound(self, **quote):
        previous = {k: v for k, v in self.previous.items() if k != 'targets_sha256'}
        previous['initial_order_quotes'] = {PAIR: quote}
        return dict(previous, targets_sha256=digest(previous))


class IdleInputsNeedTheEnvelope(RuleDecisionCase):
    envelope = False

    def test_plain_revision_without_idle_inputs_applies(self):
        self.assertNotIn('idle_validation_pairs', self.apply(sizes={}))

    def test_each_idle_input_alone_is_refused(self):
        changes = {
            'idle pairs': dict(idle_validation_pairs=[]),
            'protection reset': dict(protection_resets={PAIR: dict(trade_id=5, closed_at=at(-30))}),
            'quote reset': dict(expired_quote_resets=[PAIR]),
            'initial quotes': dict(initial_order_quotes={}),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                self.assertRefused('live_net_validation_idle_basis', sizes={}, **change)


class DecisionMembers(RuleDecisionCase):
    envelope = False

    def test_rules_follow_the_revision_order(self):
        self.rules = [rule(B), rule(A)]
        self.assertRefused('live_net_rule_members_changed', sizes={})

    def test_decision_ends_no_later_than_every_active_member(self):
        self.revision['rules'][1]['expires_at'] = at(50)
        self.assertRefused('live_net_rule_members_changed', sizes={})
        self.revision['rules'][1]['expires_at'] = self.valid_until
        self.assertEqual(self.apply(sizes={})['contributions'], {A: {PAIR: '1'}, B: {}})

    def test_sizes_name_only_active_packages(self):
        self.assertRefused('live_net_rule_members_changed', sizes={'9' * 64: {}})
        self.assertEqual(self.apply(sizes={A: {}, B: {}})['sizes'], {A: {}, B: {}})


class DecisionBindingEdges(RuleDecisionCase):
    envelope = False

    def test_revision_number_starts_at_one(self):
        self.revision['revision'] = 0
        self.assertRefused('live_net_rule_decision_unbound', sizes={}, previous=None)
        self.revision['revision'] = 1
        self.assertEqual(self.apply(sizes={}, previous=None)['revision'], 1)

    def test_decision_binds_from_its_boundary_and_staging_time_until_it_ends(self):
        self.revision['staged_at'] = self.boundary = stamp(NOW)
        self.assertEqual(self.apply(sizes={})['boundary'], stamp(NOW))
        self.valid_until = stamp(NOW)
        self.assertRefused('live_net_rule_decision_unbound', sizes={})

    def test_member_is_active_from_its_source_time(self):
        self.revision['rules'][1]['source_at'] = stamp(NOW)
        self.assertEqual(self.apply(sizes={B: {}})['sizes'], {B: {}})
        self.revision['rules'][1]['source_at'] = at(1)
        self.rules = [rule(A)]
        self.assertNotIn(B, self.apply(sizes={})['contributions'])

    def test_member_expiring_now_is_expired(self):
        previous = {k: v for k, v in self.previous.items() if k != 'targets_sha256'}
        previous['contributions'] = {A: {PAIR: '1'}, B: {PAIR: '2'}}
        previous['entry_boundaries'] = {A: {PAIR: at(-120)}, B: {PAIR: at(-120)}}
        self.previous = dict(previous, targets_sha256=digest(previous))
        self.revision['rules'][1]['expires_at'] = stamp(NOW)
        self.rules = [rule(A)]
        body = self.apply(sizes={})
        self.assertEqual(body['contributions'][B], {PAIR: '2'})
        self.assertEqual(body['entry_expired_targets'], {PAIR: '2'})
        self.assertEqual(body['expiry_inputs'][PAIR]['expired_packages'], [B])

if __name__ == '__main__':
    unittest.main()
